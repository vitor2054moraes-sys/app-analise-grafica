"""Aplicação FastAPI do Análise Gráfica.

    python -m analisegrafica app            # sobe em http://127.0.0.1:8765 e abre o navegador

- `/api/...`  — JSON (especificação OpenAPI em /openapi.json, só para o administrador)
- `/`         — o frontend compilado (web/dist). Em desenvolvimento, rode o
                Vite (`npm run dev` em web/) que faz proxy de /api para cá.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import config, email_envio
from ..acesso import auditoria, contas, politica
from ..agenda import AgendaIlegivel, AgendaOcupada
from ..dados.sec13f import SemIdentificacaoSEC
from ..dados.valor_mercado import FonteIndisponivel
from . import rotas, rotas_acesso, servicos, servicos_agenda, servicos_alertas, servicos_cripto
from .papeis import papel
from .protecao import CABECALHOS, CSP, SEM_CSP

WEB = config.RAIZ / "web" / "dist"
log = logging.getLogger("analisegrafica")
METODOS_LEITURA = ("GET", "HEAD", "OPTIONS")


def caminho_estatico_seguro(caminho: str):
    """Arquivo do frontend ou None. Valida ANTES de tocar no disco: no Windows, um caminho UNC
    (\\\\servidor\\pasta) faria o sistema abrir conexão SMB e vazar o hash NTLM do usuário."""
    if not caminho or any(ch in caminho for ch in ("\\", ":", "\x00")) or caminho.startswith("/"):
        return None
    partes = caminho.split("/")
    if any(p in ("", ".", "..") for p in partes):
        return None
    alvo = WEB.joinpath(*partes)
    if WEB.resolve() not in alvo.resolve().parents:
        return None
    return alvo if alvo.is_file() else None


def criar_app(aquecer: bool = True) -> FastAPI:
    @asynccontextmanager
    async def ciclo(_app: FastAPI):
        try:  # sessões vencidas e auditoria além da retenção; código do primeiro acesso, se faltar admin
            contas.manutencao()
            contas.garantir_codigo_primeiro_acesso()
        except Exception:  # noqa: BLE001
            log.exception("manutenção do controle de acesso falhou")
        parar_backup = threading.Event()
        if aquecer:
            try:
                from .. import agenda as _agenda
                if _agenda.migrar_pasta_antiga():
                    log.info("agenda movida da pasta do projeto para a pasta local")
            except Exception:  # noqa: BLE001
                log.exception("migração da agenda falhou (a antiga continua onde estava)")
            threading.Thread(target=servicos.aquecer, daemon=True, name="aquecimento").start()
            servicos_agenda.RELOGIO.iniciar()  # agenda da análise gráfica enquanto o app está aberto
            servicos_cripto.COLETOR.iniciar()  # cripto ao vivo: só lê moedas abertas nos últimos 30 min
            servicos.AQUECEDOR.iniciar()  # sessão 14: telas pesadas prontas antes de alguém abrir
            servicos_alertas.AVALIADOR.iniciar()  # sessão 16: alertas de média da carteira (só com regra ligada)

            def rotina_backup():  # confere de hora em hora; faz backup quando o último passa de 24 h
                while not parar_backup.wait(3600):
                    try:
                        contas.backup_se_preciso()
                    except Exception:  # noqa: BLE001
                        log.exception("backup automático falhou")

            threading.Thread(target=rotina_backup, daemon=True, name="backup").start()
        yield
        parar_backup.set()
        servicos_agenda.RELOGIO.parar.set()
        servicos_cripto.COLETOR.parar.set()
        servicos.AQUECEDOR.parar.set()
        servicos_alertas.AVALIADOR.parar.set()

    # docs_url/redoc_url=None: as páginas do Swagger/ReDoc carregam scripts de uma CDN de terceiros
    app = FastAPI(title="Análise Gráfica", version="0.4.0", lifespan=ciclo, docs_url=None, redoc_url=None,
                  description="Rastreador de capital: fluxo institucional, risco/retorno, medo e análise gráfica. "
                              "Não é recomendação de investimento.")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "X-Analise-App", "X-Analise-Fundo"])
    # só aceita ser chamado como 127.0.0.1/localhost (bloqueia DNS rebinding)
    # "testserver" (o host do TestClient) só quando os testes estão rodando: um nome de um rótulo só é resolvido no Windows
    # por LLMNR/NetBIOS, e alguém na mesma rede poderia responder por ele (revisão ECC, sessão 22)
    hosts = ["127.0.0.1", "localhost"] + (["testserver"] if "pytest" in sys.modules else [])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def _marca_uso(request: Request, chamar):
        """Hora do último pedido à API: o pré-aquecimento só trabalha se alguém usou o app nas últimas horas.
        Sessão 24 (revisão ECC, 4.2): `X-Analise-Dados-De` = hora (UTC) do dado MAIS ANTIGO usado na resposta, quando
        ela veio de cache em memória — mostra quando a tela está vendo um valor guardado enquanto atualiza por trás."""
        if not request.url.path.startswith("/api/"):
            return await chamar(request)
        if request.url.path != "/api/auth/estado":
            servicos.ULTIMO_USO = time.time()
        idade: dict = {}
        marca = servicos.DADOS_DA_RESPOSTA.set(idade)
        try:
            resp = await chamar(request)
        finally:
            servicos.DADOS_DA_RESPOSTA.reset(marca)
        if "min" in idade:
            resp.headers["X-Analise-Dados-De"] = datetime.fromtimestamp(idade["min"], timezone.utc).isoformat(timespec="seconds")
        return resp

    @app.middleware("http")
    async def _controle_acesso(request: Request, chamar):
        """NEGADO POR PADRÃO (ISO 27001 A.5.15/A.8.3): aplica `acesso.politica` antes de qualquer rota."""
        caminho, metodo = request.url.path, request.method
        classe = politica.classificar(metodo, caminho)
        if classe == "estatico":
            return await chamar(request)
        if metodo not in METODOS_LEITURA and request.headers.get("x-analise-app") != "1":
            return JSONResponse({"erro": "pedido sem o cabeçalho do app (X-Analise-App)"}, status_code=403)
        if classe == "publica":
            return await chamar(request)
        u = await run_in_threadpool(contas.validar, request.cookies.get(rotas_acesso.COOKIE),
                                    request.headers.get("x-analise-fundo") != "1")
        if u is None:
            return JSONResponse({"erro": "faça login para continuar", "codigo": "sem_sessao"}, status_code=401)
        if (u["trocar_senha"] or not u["aviso_ok"]) and not politica.liberado_com_pendencia(caminho):
            return JSONResponse({"erro": "troque a senha provisória e leia o aviso de privacidade primeiro",
                                 "codigo": "pendencia"}, status_code=403)
        if u["precisa_2fa"] and not politica.liberado_com_pendencia(caminho):
            return JSONResponse({"erro": "ative o segundo fator primeiro: ele é obrigatório para o administrador",
                                 "codigo": "pendencia_2fa"}, status_code=403)
        if classe == "admin" and u["papel"] != "admin":
            await run_in_threadpool(auditoria.registrar, "acesso_negado", u["id"], None,
                                    request.client.host if request.client else "", f"{metodo} {caminho}"[:200])
            return JSONResponse({"erro": "área do administrador", "codigo": "admin"}, status_code=403)
        request.state.usuario = u
        return await chamar(request)

    @app.middleware("http")
    async def _cabecalhos_seguranca(request: Request, chamar):
        resp = await chamar(request)
        for k, v in CABECALHOS.items():
            resp.headers.setdefault(k, v)
        if not (SEM_CSP and request.url.path.startswith(SEM_CSP)):
            resp.headers.setdefault("Content-Security-Policy", CSP)
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        elif request.url.path.startswith("/assets/") and resp.status_code == 200:
            # os arquivos do build têm o hash no nome: podem ficar no navegador (revisão ECC, sessão 22)
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return resp

    @app.exception_handler(contas.ErroAcesso)
    async def _acesso(_r: Request, e: contas.ErroAcesso):
        return JSONResponse({"erro": e.mensagem, **e.extra}, status_code=e.status)

    @app.exception_handler(AgendaOcupada)
    async def _conflito(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=409)

    @app.exception_handler(servicos.MuitosPedidos)
    async def _muitos(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=429)

    @app.exception_handler(AgendaIlegivel)
    async def _agenda_ilegivel(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=503)

    @app.exception_handler(email_envio.ErroEmail)
    async def _email(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=502)

    @app.exception_handler(servicos.AtivoNaoEncontrado)
    async def _nao_encontrado(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=404)

    @app.exception_handler(LookupError)
    async def _lookup(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=404)

    @app.exception_handler(ValueError)
    async def _valor(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=422)

    @app.exception_handler(FonteIndisponivel)
    async def _fonte(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=503)

    @app.exception_handler(SemIdentificacaoSEC)
    async def _sec(_r: Request, e: Exception):
        return JSONResponse({"erro": str(e)}, status_code=503)

    @app.exception_handler(Exception)
    async def _geral(r: Request, e: Exception):
        # ISO 27002 8.28: o detalhe interno vai para o log do servidor, não para a tela
        log.exception("erro interno em %s %s", r.method, r.url.path)
        return JSONResponse({"erro": "erro interno — o detalhe ficou registrado no log do servidor"}, status_code=500)

    for r in (rotas.ativos, rotas.mercado, rotas.carteira, rotas.alertas, rotas.bilhetes, rotas.agenda, rotas.seguranca, rotas.setups_cat,
              rotas.config_local, rotas.cripto_admin, rotas.rastreadores, rotas_acesso.publico, rotas_acesso.auth, rotas_acesso.conta, rotas_acesso.admin):
        app.include_router(r)

    @app.get("/api/saude", tags=["infra"], dependencies=[papel("publico")])
    async def saude():
        return {"ok": True, "versao": app.version, "frontend": WEB.exists()}

    if WEB.exists():
        # check_dir=False: o build do Vite esvazia web/dist enquanto compila; sem isso o app NÃO subia se fosse
        # criado nesse meio-tempo (era o "teste intermitente" da sessão 13). Sem a pasta, /assets responde erro até o build terminar.
        app.mount("/assets", StaticFiles(directory=WEB / "assets", check_dir=False), name="assets")

        @app.get("/{caminho:path}", include_in_schema=False)
        async def spa(caminho: str):
            if caminho == "api" or caminho.startswith("api/"):  # API desconhecida não vira página
                return JSONResponse({"erro": "rota da API não encontrada"}, status_code=404)
            alvo = caminho_estatico_seguro(caminho)
            return FileResponse(alvo if alvo else WEB / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        async def sem_frontend():
            return {"aviso": "Frontend não compilado. Rode `npm install` e `npm run build` em web/ (ou `npm run dev`).",
                    "api": "/openapi.json (administrador)"}

    # sessão 14: respostas comprimidas (a lista "Outros" das ações tinha 836 KB; o JavaScript da tela, 690 KB).
    # Adicionado por último = camada mais de fora: comprime depois dos cabeçalhos de segurança.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    return app
