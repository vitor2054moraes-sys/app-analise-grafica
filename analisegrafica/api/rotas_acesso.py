"""Rotas de autenticação, da própria conta (LGPD) e da administração.

A AUTORIZAÇÃO não mora aqui: o middleware de `app.py` aplica `acesso.politica` antes de
qualquer rota (negado por padrão). Estas rotas só leem `request.state.usuario`.
"""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .. import agenda, alertas_email, varredura
from ..acesso import auditoria, aviso, carteira as ac_carteira, contas, uso
from ..acesso import preferencias_email as pref_email
from ..acesso.contas import ABSOLUTA
from .papeis import papel

COOKIE = "analise_sessao"

auth = APIRouter(prefix="/api/auth", tags=["acesso"])
conta = APIRouter(prefix="/api/conta", tags=["minha conta (LGPD)"], dependencies=[papel("usuario")])
admin = APIRouter(prefix="/api/admin", tags=["administração"], dependencies=[papel("admin")])
publico = APIRouter(tags=["acesso"], dependencies=[papel("publico")])


def ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _definir_cookie(request: Request, resp: Response, token: str) -> None:
    resp.set_cookie(COOKIE, token, max_age=ABSOLUTA, httponly=True, samesite="strict", path="/",
                    secure=request.url.scheme == "https")


def _usuario(request: Request) -> dict:
    return request.state.usuario


# ------------------------------------------------------------------ públicas
class PedidoLogin(BaseModel):
    email: str = Field(max_length=254)
    senha: str = Field(max_length=256)
    codigo: str = Field("", max_length=40)   # 6 dígitos ou um código de recuperação (29 com hífens)


class PedidoPrimeiroAcesso(BaseModel):
    codigo: str = Field(max_length=100)
    nome: str = Field(max_length=80)
    email: str = Field(max_length=254)
    senha: str = Field(max_length=256)


@publico.get("/api/privacidade", summary="Aviso de privacidade (LGPD)")
async def privacidade():
    return aviso.obter()


@auth.get("/estado", dependencies=[papel("publico")], summary="Há sessão? É o primeiro acesso?")
async def estado(request: Request):
    u = await run_in_threadpool(contas.validar, request.cookies.get(COOKIE))
    return {"usuario": u, "primeiro_acesso": await run_in_threadpool(contas.precisa_primeiro_acesso)}


@auth.post("/login", dependencies=[papel("publico")], summary="Entrar (e-mail, senha e, se ativo, o código do autenticador)")
async def login(pedido: PedidoLogin, request: Request, response: Response):
    token, u = await run_in_threadpool(contas.login, pedido.email, pedido.senha, pedido.codigo, ip(request))
    _definir_cookie(request, response, token)
    return {"usuario": u}


@auth.post("/primeiro-acesso", dependencies=[papel("publico")], summary="Cria a conta do administrador (só com o código local de uso único)")
async def primeiro_acesso(pedido: PedidoPrimeiroAcesso, request: Request, response: Response):
    token, u = await run_in_threadpool(contas.primeiro_acesso, pedido.codigo, pedido.nome, pedido.email,
                                       pedido.senha, ip(request))
    _definir_cookie(request, response, token)
    return {"usuario": u}


# ------------------------------------------------------------------ sessão
@auth.get("/eu", dependencies=[papel("usuario")], summary="A conta desta sessão")
async def eu(request: Request):
    return {"usuario": _usuario(request)}


@auth.post("/sair", dependencies=[papel("usuario")], summary="Sair (encerra a sessão no servidor)")
async def sair(request: Request, response: Response):
    await run_in_threadpool(contas.logout, request.cookies.get(COOKIE), ip(request))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


# ------------------------------------------------------------------ minha conta (LGPD)
class PedidoSenha(BaseModel):
    atual: str = Field(max_length=256)
    nova: str = Field(max_length=256)


class PedidoPerfil(BaseModel):
    nome: str = Field(max_length=80)


class PedidoSoSenha(BaseModel):
    senha: str = Field(max_length=256)


class PedidoCodigo(BaseModel):
    codigo: str = Field(max_length=12)


@conta.put("/senha", summary="Trocar a senha (obrigatório com senha provisória)")
async def trocar_senha(pedido: PedidoSenha, request: Request):
    u = await run_in_threadpool(contas.trocar_senha, _usuario(request)["id"], pedido.atual, pedido.nova,
                                request.cookies.get(COOKIE), ip(request))
    return {"usuario": u}


@conta.post("/aviso", summary="Registrar ciência do aviso de privacidade")
async def aceitar_aviso(request: Request):
    return {"usuario": await run_in_threadpool(contas.aceitar_aviso, _usuario(request)["id"], ip(request))}


@conta.get("/dados", summary="LGPD: todos os dados que o app guarda sobre você")
async def meus_dados(request: Request):
    return await run_in_threadpool(contas.meus_dados, _usuario(request)["id"])


@conta.get("/dados/exportar", summary="LGPD: baixar os seus dados (portabilidade)")
async def exportar(request: Request):
    d = await run_in_threadpool(contas.meus_dados, _usuario(request)["id"], ip(request), True)
    return Response(json.dumps(d, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="meus-dados-analisegrafica.json"'})


@conta.put("", summary="LGPD: corrigir o nome")
async def perfil(pedido: PedidoPerfil, request: Request):
    return {"usuario": await run_in_threadpool(contas.atualizar_perfil, _usuario(request)["id"], pedido.nome, ip(request))}


class PedidoUsoConfig(BaseModel):
    ligado: bool
    limite_dia_min: int | None = Field(None, ge=0, le=1440)
    limite_sessao_min: int | None = Field(None, ge=0, le=1440)


class PulsoUso(BaseModel):
    area: str = Field(max_length=12)
    segundos: int = Field(ge=1, le=120)


@conta.get("/uso", summary="Tempo de uso: últimos 30 dias, por área, e os limites de alerta (só seu)")
async def uso_resumo(request: Request):
    return await run_in_threadpool(uso.resumo, _usuario(request)["id"])


@conta.put("/uso", summary="Liga/desliga o registro do tempo de uso e define os limites de alerta")
async def uso_config(pedido: PedidoUsoConfig, request: Request):
    return await run_in_threadpool(uso.definir, _usuario(request)["id"], pedido.ligado, pedido.limite_dia_min,
                                   pedido.limite_sessao_min)


@conta.post("/uso/pulso", status_code=204, summary="Um minuto de uso ativo (a tela manda; só conta se o registro está ligado)")
async def uso_pulso(pedido: PulsoUso, request: Request):
    await run_in_threadpool(uso.registrar, _usuario(request)["id"], pedido.area, pedido.segundos)
    return Response(status_code=204)


@conta.delete("/uso", summary="Apaga o seu histórico de tempo de uso")
async def uso_apagar(request: Request):
    return {"apagados": await run_in_threadpool(uso.apagar_historico, _usuario(request)["id"])}


# ------------------------------------------------------------------ alertas por e-mail: a escolha de cada pessoa (sessão 27)
class PedidoAlertasEmail(BaseModel):
    ligado: bool | None = None
    tipos: list[Literal["preco", "media", "regiao", "sr", "medo", "rastreador"]] | None = Field(None, max_length=6)


@conta.get("/alertas-email", summary="Alertas por e-mail: se você recebe, o que recebe e se o endereço está confirmado")
async def alertas_email_ver(request: Request):
    return await run_in_threadpool(alertas_email.estado, _usuario(request)["id"])


@conta.put("/alertas-email", summary="Liga/desliga o envio dos SEUS alertas ao e-mail da sua conta e escolhe os tipos")
async def alertas_email_definir(pedido: PedidoAlertasEmail, request: Request):
    uid = _usuario(request)["id"]
    antes = await run_in_threadpool(alertas_email.estado, uid)
    if pedido.ligado and not antes["admin"] and not antes["liberado"]:
        raise ValueError("o envio de alertas por e-mail está desligado pelo administrador deste app")
    p = await run_in_threadpool(pref_email.definir, uid, pedido.ligado, pedido.tipos, ip(request))
    if pedido.ligado and not p["admin"] and not p["confirmado"] and not p["aguardando_codigo"]:
        return await run_in_threadpool(alertas_email.enviar_codigo, uid)   # confirmação dupla: o código vai já
    return await run_in_threadpool(alertas_email.estado, uid)


@conta.post("/alertas-email/codigo", summary="Manda (de novo) o código de confirmação para o e-mail da sua conta")
async def alertas_email_codigo(request: Request):
    return await run_in_threadpool(alertas_email.enviar_codigo, _usuario(request)["id"])


@conta.post("/alertas-email/confirmar", summary="Confirma o e-mail da sua conta com o código recebido")
async def alertas_email_confirmar(pedido: PedidoCodigo, request: Request):
    uid = _usuario(request)["id"]
    await run_in_threadpool(pref_email.confirmar, uid, pedido.codigo, ip(request))
    return await run_in_threadpool(alertas_email.estado, uid)


@conta.post("/excluir", summary="LGPD: excluir a própria conta (pede a senha)")
async def excluir(pedido: PedidoSoSenha, request: Request, response: Response):
    uid = _usuario(request)["id"]
    carteiras = [c["id"] for c in await run_in_threadpool(ac_carteira.listar, uid)]
    await run_in_threadpool(contas.excluir_conta, uid, pedido.senha, ip(request))
    for cid in carteiras:  # relatórios agendados e guardados das carteiras vão junto com a conta
        await run_in_threadpool(agenda.esquecer_carteira, cid)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class PedidoSenhaOpcional(BaseModel):
    senha: str = Field("", max_length=256)


class PedidoNovosCodigos(BaseModel):
    senha: str = Field(max_length=256)
    codigo: str = Field(max_length=12)


@conta.post("/totp/iniciar", summary="Segundo fator: gera a chave para o aplicativo autenticador (trocar de celular pede a senha)")
async def totp_iniciar(request: Request, pedido: PedidoSenhaOpcional | None = None):
    return await run_in_threadpool(contas.totp_iniciar, _usuario(request)["id"], pedido.senha if pedido else "",
                                   ip(request))


@conta.post("/totp/confirmar", summary="Segundo fator: confirma com o primeiro código (devolve os códigos de recuperação UMA vez)")
async def totp_confirmar(pedido: PedidoCodigo, request: Request):
    u, codigos = await run_in_threadpool(contas.totp_confirmar, _usuario(request)["id"], pedido.codigo, ip(request))
    return {"usuario": u, "codigos_recuperacao": codigos}


@conta.get("/segundo-fator", summary="Segundo fator: ativo, obrigatório e quantos códigos de recuperação restam")
async def segundo_fator(request: Request):
    return await run_in_threadpool(contas.situacao_segundo_fator, _usuario(request)["id"])


@conta.post("/segundo-fator/codigos", summary="Gera novos códigos de recuperação (pede a senha e um código do aplicativo)")
async def novos_codigos(pedido: PedidoNovosCodigos, request: Request):
    return {"codigos_recuperacao": await run_in_threadpool(contas.novos_codigos_recuperacao, _usuario(request)["id"],
                                                           pedido.senha, pedido.codigo, ip(request))}


@conta.post("/guia", summary="Guia de primeiro acesso visto (não abre mais sozinho nesta conta)")
async def guia_visto(request: Request):
    return {"usuario": await run_in_threadpool(contas.marcar_guia_visto, _usuario(request)["id"])}


@conta.post("/totp/desativar", summary="Segundo fator: desativa (pede a senha)")
async def totp_desativar(pedido: PedidoSoSenha, request: Request):
    return {"usuario": await run_in_threadpool(contas.totp_desativar, _usuario(request)["id"], pedido.senha, ip(request))}


# ------------------------------------------------------------------ administração
class PedidoNovoUsuario(BaseModel):
    nome: str = Field(max_length=80)
    email: str = Field(max_length=254)
    papel: str = Field("cliente", pattern="^(admin|cliente)$")


class PedidoAlterarUsuario(BaseModel):
    ativo: bool | None = None
    papel: str | None = Field(None, pattern="^(admin|cliente)$")


@admin.get("/usuarios", summary="Contas (admin)")
async def usuarios():
    return {"usuarios": await run_in_threadpool(contas.listar_usuarios)}


@admin.post("/usuarios", status_code=201, summary="Criar conta (senha provisória mostrada uma vez)")
async def criar_usuario(pedido: PedidoNovoUsuario, request: Request):
    return await run_in_threadpool(contas.criar_usuario, _usuario(request)["id"], pedido.nome, pedido.email,
                                   pedido.papel, ip(request))


@admin.put("/usuarios/{uid}", summary="Ativar/desativar, mudar papel")
async def alterar_usuario(uid: str, pedido: PedidoAlterarUsuario, request: Request):
    return {"usuario": await run_in_threadpool(contas.alterar_usuario, _usuario(request)["id"], uid, pedido.ativo,
                                               pedido.papel, ip(request))}


@admin.post("/usuarios/{uid}/senha", summary="Redefinir senha (provisória, troca obrigatória)")
async def redefinir_senha(uid: str, request: Request):
    return await run_in_threadpool(contas.redefinir_senha, _usuario(request)["id"], uid, ip(request))


@admin.post("/usuarios/{uid}/segundo-fator/zerar", summary="Zerar o segundo fator (depois de conferir a identidade fora do app)")
async def zerar_segundo_fator(uid: str, request: Request):
    return {"havia": await run_in_threadpool(contas.zerar_segundo_fator, uid, admin_id=_usuario(request)["id"],
                                             ip=ip(request))}


@admin.delete("/usuarios/{uid}/sessoes", summary="Encerrar todas as sessões da conta")
async def encerrar_sessoes(uid: str, request: Request):
    return {"encerradas": await run_in_threadpool(contas.encerrar_sessoes, _usuario(request)["id"], uid, ip(request))}


@admin.delete("/usuarios/{uid}", summary="Excluir conta")
async def excluir_usuario(uid: str, request: Request):
    carteiras = [c["id"] for c in await run_in_threadpool(ac_carteira.listar, uid)]
    await run_in_threadpool(contas.excluir_usuario, _usuario(request)["id"], uid, ip(request))
    for cid in carteiras:
        await run_in_threadpool(agenda.esquecer_carteira, cid)
    return {"ok": True}


@admin.get("/auditoria", summary="Registro de auditoria + integridade da cadeia")
async def ver_auditoria(limite: int = 300, usuario: str | None = None, evento: str | None = None):
    linhas = await run_in_threadpool(auditoria.listar, limite, usuario, evento)
    return {"linhas": linhas, "integridade": await run_in_threadpool(auditoria.verificar_cadeia),
            "retencao_dias": auditoria.RETENCAO_DIAS, "eventos": auditoria.EVENTOS}


@admin.get("/backups", summary="Cópias de segurança do banco de contas")
async def backups():
    from ..acesso import banco

    return {"backups": await run_in_threadpool(banco.listar_backups), "pasta": str(banco.pasta_backups()),
            "manter": banco.MANTER_BACKUPS}


@admin.post("/backups", summary="Faz uma cópia de segurança agora")
async def fazer_backup(request: Request):
    return await run_in_threadpool(contas.backup_se_preciso, 0, _usuario(request)["id"], ip(request))


@admin.get("/varredura", summary="Última varredura do código (gitleaks, Semgrep, Trivy)")
async def ver_varredura():
    return {"ultimo": await run_in_threadpool(varredura.ultimo), "estado": varredura.TAREFA.estado,
            "ferramentas": await run_in_threadpool(varredura.disponivel)}


@admin.post("/varredura", summary="Roda a varredura do código em segundo plano")
async def rodar_varredura(request: Request):
    auditoria.registrar("varredura_codigo", _usuario(request)["id"], ip=ip(request))
    return {"estado": varredura.TAREFA.iniciar()}
