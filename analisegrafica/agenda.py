"""Agenda da ANÁLISE GRÁFICA: diária, semanal ou mensal, como o usuário quiser.

Cada agendamento diz QUAIS ativos, em QUAIS períodos do gráfico e QUANDO
(horário de Brasília). Na hora marcada o app roda a análise gráfica
(analise/padroes.py) e grava um bilhete em `bilhetes/analise_grafica/` com
Situação / O que mudou / O que observar — visível na aba "Bilhetes" do app.

Quem dispara
------------
- o próprio app, enquanto está aberto (thread que confere a cada minuto);
- opcionalmente o Agendador de Tarefas do Windows (agenda_windows.py), para
  rodar mesmo com o app fechado — só se o USUÁRIO ligar no app.
Os dois chamam `executar_pendentes()`, que usa uma trava em arquivo para a
mesma análise nunca rodar duas vezes.

Regra de recuperação: se o computador ficou desligado e várias execuções
passaram, roda UMA vez (a mais recente) e agenda a próxima a partir de agora.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from calendar import monthrange
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .ativos import PERIODOS, normalizar, validar_periodo
from .config import RAIZ
from .locais import PASTA as PASTA_LOCAL

FUSO = ZoneInfo("America/Sao_Paulo")
log = logging.getLogger("analisegrafica.agenda")
# sessão 22 (revisão ECC): a agenda leva nome de carteira e id de conta → pasta LOCAL, fora do OneDrive (que também trava o
# arquivo durante a sincronização); a pasta antiga do projeto é migrada uma vez (`migrar_pasta_antiga`)
PASTA = PASTA_LOCAL / "agenda"
ARQUIVO = PASTA / "agendamentos.json"
TRAVA = PASTA / ".executando"
PASTA_ANTIGA = RAIZ / "agenda"
PASTA_BILHETES = RAIZ / "bilhetes" / "analise_grafica"
# relatório de CARTEIRA (sessão 12): a carteira é dado pessoal → pasta local, fora do OneDrive e do git
PASTA_RELATORIOS = PASTA_LOCAL / "relatorios_carteira"
MANTER_RELATORIOS = 12   # por carteira; os mais antigos são apagados
COMPARAR_DA_FREQUENCIA = {"diaria": "dia", "semanal": "semana", "mensal": "mes"}
_ID_CARTEIRA = re.compile(r"^[0-9a-f]{8,32}$")
FREQUENCIAS = ("diaria", "semanal", "mensal")
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
ULTIMO_DIA = -1  # dia_mes = -1 -> último dia do mês

_trava_memoria = threading.Lock()


class AgendaOcupada(RuntimeError):
    """Outra execução da agenda está em andamento (app ou Agendador do Windows)."""


class AgendaIlegivel(RuntimeError):
    """O arquivo da agenda existe, mas não deu para ler (preso ou corrompido). Nada é apagado."""


_EXECUTADOS: dict[str, str] = {}   # id → proxima_execucao já rodada neste processo (não repete se a gravação falhar)


# ------------------------------------------------------------------ regras de calendário (puras)
def _hora(ag: dict) -> tuple[int, int]:
    h, m = ag["hora"].split(":")
    return int(h), int(m)


def _dia_do_mes(ano: int, mes: int, dia: int) -> int:
    ultimo = monthrange(ano, mes)[1]
    return ultimo if dia == ULTIMO_DIA else min(dia, ultimo)


def proxima_execucao(ag: dict, depois_de: datetime) -> datetime:
    """Primeiro horário AGENDADO estritamente depois de `depois_de` (fuso de Brasília)."""
    base = depois_de.astimezone(FUSO)
    h, m = _hora(ag)
    freq = ag["frequencia"]
    if freq == "diaria":
        c = base.replace(hour=h, minute=m, second=0, microsecond=0)
        if c <= base:
            c += timedelta(days=1)
        while ag.get("so_dias_uteis", True) and c.weekday() >= 5:
            c += timedelta(days=1)
        return c
    if freq == "semanal":
        alvo = int(ag["dia_semana"])
        c = base.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=(alvo - base.weekday()) % 7)
        if c <= base:
            c += timedelta(days=7)
        return c
    if freq == "mensal":
        ano, mes = base.year, base.month
        for _ in range(3):
            c = datetime(ano, mes, _dia_do_mes(ano, mes, int(ag["dia_mes"])), h, m, tzinfo=FUSO)
            if c > base:
                return c
            ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    raise ValueError(f"frequência inválida: {freq!r}")


def descrever(ag: dict) -> str:
    """'Todo dia útil às 18:30', 'Toda segunda às 18:30', 'Todo mês no dia 1 às 18:30'."""
    if ag["frequencia"] == "diaria":
        return f"Todo dia{' útil' if ag.get('so_dias_uteis', True) else ''} às {ag['hora']}"
    if ag["frequencia"] == "semanal":
        d = int(ag["dia_semana"])
        return f"{'Todo' if d >= 5 else 'Toda'} {DIAS[d]} às {ag['hora']}"
    dia = "no último dia" if int(ag["dia_mes"]) == ULTIMO_DIA else f"no dia {int(ag['dia_mes'])}"
    return f"Todo mês {dia} às {ag['hora']}"


def validar(dados: dict) -> dict:
    """Normaliza e valida a entrada do usuário. Levanta ValueError com mensagem clara."""
    freq = dados.get("frequencia")
    if freq not in FREQUENCIAS:
        raise ValueError("frequência deve ser diaria, semanal ou mensal")
    carteira = dados.get("tipo") == "carteira"
    if carteira:  # relatório de condições de UMA carteira: os ativos vêm dela na hora de rodar
        ativos, periodos = [], []
    else:
        ativos = [normalizar(a) for a in dados.get("ativos") or [] if str(a).strip()]
        if not ativos or len(ativos) > 20:
            raise ValueError("informe de 1 a 20 ativos")
        periodos = [validar_periodo(p) for p in dados.get("periodos") or ["6m"]]
    hora = str(dados.get("hora") or "18:30")
    try:
        h, m = (int(x) for x in hora.split(":"))
        if not (0 <= h < 24 and 0 <= m < 60):
            raise ValueError
    except ValueError:
        raise ValueError("hora no formato HH:MM") from None
    ag = {"nome": str(dados.get("nome") or "").strip()[:60], "ativos": list(dict.fromkeys(ativos)),
          "periodos": [p for p in PERIODOS if p in periodos], "frequencia": freq, "hora": f"{h:02d}:{m:02d}",
          "so_dias_uteis": bool(dados.get("so_dias_uteis", True)), "ativo": bool(dados.get("ativo", True)),
          "email": bool(dados.get("email", False))}   # sessão 20: também manda por e-mail (conta configurada no .env)
    if carteira:
        ag.update(_dados_carteira(dados))
    if freq == "semanal":
        d = int(dados.get("dia_semana", 0))
        if not 0 <= d <= 6:
            raise ValueError("dia da semana de 0 (segunda) a 6 (domingo)")
        ag["dia_semana"] = d
    if freq == "mensal":
        d = int(dados.get("dia_mes", 1))
        if d != ULTIMO_DIA and not 1 <= d <= 31:
            raise ValueError("dia do mês de 1 a 31, ou -1 para o último dia")
        ag["dia_mes"] = d
    if not ag["nome"]:
        ag["nome"] = (f"Relatório da carteira {ag['carteira_nome']} — {descrever(ag)}" if carteira else
                      f"{', '.join(ag['ativos'][:3])}{'…' if len(ag['ativos']) > 3 else ''} — {descrever(ag)}")
    return ag


def _dados_carteira(dados: dict) -> dict:
    cid, uid = str(dados.get("carteira_id") or ""), str(dados.get("usuario_id") or "")
    if not _ID_CARTEIRA.match(cid) or not uid:
        raise ValueError("relatório de carteira: informe a carteira")
    return {"tipo": "carteira", "carteira_id": cid, "usuario_id": uid,
            "carteira_nome": str(dados.get("carteira_nome") or "")[:40],
            "condicoes": [str(x)[:40] for x in (dados.get("condicoes") or [])][:10],
            "regras": [str(x)[:80] for x in (dados.get("regras") or [])][:3]}


# ------------------------------------------------------------------ persistência
def migrar_pasta_antiga(antiga: Path | None = None) -> bool:
    """Leva `agendamentos.json` da pasta do projeto (OneDrive) para a pasta local, se lá ainda não houver."""
    velho = (antiga or PASTA_ANTIGA) / "agendamentos.json"
    if not velho.exists() or ARQUIVO.exists():
        return False
    PASTA.mkdir(parents=True, exist_ok=True)
    shutil.copy2(velho, ARQUIVO)
    velho.unlink()
    return True


def _ler() -> list[dict]:
    """Sem arquivo = agenda vazia. Arquivo preso ou corrompido = ERRO (antes virava lista vazia, e a gravação seguinte
    apagava todos os agendamentos — achado da revisão ECC)."""
    if not ARQUIVO.exists():
        return []
    erro: OSError | None = None
    for _ in range(3):                       # o OneDrive/antivírus pode segurar o arquivo por um instante
        try:
            texto = ARQUIVO.read_text(encoding="utf-8")
            break
        except OSError as e:
            erro = e
            time.sleep(0.3)
    else:
        raise AgendaIlegivel(f"não deu para ler a agenda agora ({type(erro).__name__}); nada foi apagado — tente de novo")
    try:
        lista = json.loads(texto)
        if not isinstance(lista, list):
            raise ValueError("não é uma lista")
        return lista
    except ValueError:
        try:
            shutil.copy2(ARQUIVO, ARQUIVO.with_name(f"agendamentos.ilegivel-{int(time.time())}.json"))
        except OSError:
            pass
        raise AgendaIlegivel("o arquivo da agenda está ilegível; guardei uma cópia e nada foi apagado") from None


def _gravar(lista: list[dict]) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    tmp = ARQUIVO.with_suffix(".tmp")
    tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ARQUIVO)  # troca atômica: nunca deixa o arquivo pela metade


def listar() -> list[dict]:
    with _trava_memoria:
        return _ler()


def criar(dados: dict, agora: datetime | None = None) -> dict:
    ag = validar(dados)
    agora = agora or datetime.now(FUSO)
    ag.update(id=uuid.uuid4().hex[:8], criado_em=agora.isoformat(timespec="seconds"), ultima_execucao=None,
              ultimo_resultado=None, memoria={}, proxima_execucao=proxima_execucao(ag, agora).isoformat())
    with _trava_memoria:
        lista = _ler()
        lista.append(ag)
        _gravar(lista)
    return ag


def atualizar(id_: str, dados: dict, agora: datetime | None = None) -> dict:
    agora = agora or datetime.now(FUSO)
    with _trava_memoria:
        lista = _ler()
        for i, ag in enumerate(lista):
            if ag["id"] == id_:
                novo = validar({**ag, **dados})
                lista[i] = {**ag, **novo, "proxima_execucao": proxima_execucao({**ag, **novo}, agora).isoformat()}
                _gravar(lista)
                return lista[i]
    raise LookupError("agendamento não encontrado")


def remover(id_: str) -> None:
    with _trava_memoria:
        lista = _ler()
        resto = [a for a in lista if a["id"] != id_]
        if len(resto) == len(lista):
            raise LookupError("agendamento não encontrado")
        _gravar(resto)


# ------------------------------------------------------------------ execução
class _TravaArquivo:
    """Impede duas execuções simultâneas (app aberto + Agendador do Windows)."""

    def __init__(self, validade_s: int = 1800):
        self.validade = validade_s
        self.ok = False

    def __enter__(self):
        PASTA.mkdir(parents=True, exist_ok=True)
        if TRAVA.exists() and time.time() - TRAVA.stat().st_mtime > self.validade:
            TRAVA.unlink(missing_ok=True)  # trava abandonada (processo morreu)
        try:
            fd = os.open(TRAVA, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            self.ok = True
        except FileExistsError:
            self.ok = False
        return self

    def __exit__(self, *_):
        if self.ok:
            TRAVA.unlink(missing_ok=True)


def executar(ag: dict, analisar, agora: datetime | None = None, relatar=None) -> dict:
    """Roda a análise gráfica do agendamento. `analisar(ticker, periodo) -> dict`
    (injetado: na produção é api.servicos.padroes; nos testes, um falso). Agendamento de CARTEIRA usa
    `relatar(ag) -> (markdown, linha de resumo)` (na produção, api.servicos_agenda._relatar_para_agenda)."""
    from .relatorio import bilhete_grafico

    agora = agora or datetime.now(FUSO)
    if ag.get("tipo") == "carteira":
        return _executar_carteira(ag, relatar, agora)
    PASTA_BILHETES.mkdir(parents=True, exist_ok=True)
    arquivos, erros, resumo, textos = [], [], [], []
    memoria = dict(ag.get("memoria") or {})
    for t in ag["ativos"]:
        for p in ag["periodos"]:
            chave = f"{t}|{p}"
            try:
                res = analisar(t, p)
                texto, assinatura, linha = bilhete_grafico.gerar(t, p, res, memoria.get(chave), agora, descrever(ag))
                nome = f"{agora:%Y-%m-%d_%H%M}_{t.replace('-', '')}_{p}.md"
                (PASTA_BILHETES / nome).write_text(texto, encoding="utf-8")
                arquivos.append(nome)
                textos.append((nome, texto))
                memoria[chave] = assinatura
                resumo.append(linha)
            except Exception as e:  # noqa: BLE001 — um ativo com problema não para os outros
                erros.append(f"{t} {p}: {type(e).__name__}: {e}")
    res = {"quando": agora.isoformat(timespec="seconds"), "ok": not erros, "arquivos": arquivos,
           "resumo": resumo, "erros": erros, "memoria": memoria}
    if ag.get("email"):
        res["email"] = _enviar_por_email(ag, textos, resumo, agora)
    return res


def _enviar_por_email(ag: dict, textos: list[tuple[str, str]], resumo: list[str], agora: datetime) -> dict:
    """Sessão 20: manda o que a execução gerou (corpo + anexos .md). Falha vira registro, nunca derruba a agenda."""
    from . import email_envio
    from .acesso import auditoria

    if not textos:
        return {"enviado": False, "erro": "nada para enviar: a execução não gerou relatório"}
    assunto = f"Análise Gráfica — {ag.get('nome') or descrever(ag)} — {agora:%d/%m/%Y %H:%M}"
    corpo = ("\n".join(f"- {x}" for x in resumo) + "\n\n" if resumo else "") + "\n\n---\n\n".join(t for _, t in textos)
    try:
        email_envio.enviar(assunto, corpo, textos)
        evento, detalhe, out = "email_enviado", f"agendamento {ag.get('id')}: {len(textos)} relatório(s)", {
            "enviado": True, "quando": agora.isoformat(timespec="seconds"), "relatorios": len(textos)}
    except Exception as e:  # noqa: BLE001 — ErroEmail ou qualquer outra: registra e segue
        evento, detalhe, out = "email_falhou", f"agendamento {ag.get('id')}: {str(e)[:150]}", {"enviado": False, "erro": str(e)[:200]}
    try:
        auditoria.registrar(evento, None, ag.get("id"), None, detalhe)
    except Exception:  # noqa: BLE001 — sem o banco de contas (ex.: linha de comando), o envio vale mesmo assim
        pass
    return out


def _executar_carteira(ag: dict, relatar, agora: datetime) -> dict:
    arquivos, erros, resumo, textos = [], [], [], []
    try:
        if relatar is None:
            raise RuntimeError("relatório de carteira indisponível nesta execução")
        texto, linha = relatar(ag)
        PASTA_RELATORIOS.mkdir(parents=True, exist_ok=True)
        nome = f"{agora:%Y-%m-%d_%H%M}_carteira_{ag['carteira_id']}.md"
        (PASTA_RELATORIOS / nome).write_text(texto, encoding="utf-8")
        arquivos.append(nome)
        textos.append((nome, texto))
        resumo.append(linha)
        for velho in sorted(PASTA_RELATORIOS.glob(f"*_carteira_{ag['carteira_id']}.md"))[:-MANTER_RELATORIOS]:
            velho.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001 — vira erro registrado no agendamento, não derruba o relógio
        erros.append(f"carteira: {type(e).__name__}: {e}")
    res = {"quando": agora.isoformat(timespec="seconds"), "ok": not erros, "arquivos": arquivos,
           "resumo": resumo, "erros": erros, "memoria": dict(ag.get("memoria") or {})}
    if ag.get("email"):
        res["email"] = _enviar_por_email(ag, textos, resumo, agora)
    return res


def esquecer_carteira(cid: str) -> int:
    """Carteira apagada (ou conta excluída): some o agendamento dela e os relatórios guardados. Devolve quantos
    agendamentos saíram."""
    if not _ID_CARTEIRA.match(cid or ""):
        return 0
    with _trava_memoria:
        lista = _ler()
        resto = [a for a in lista if a.get("carteira_id") != cid]
        if len(resto) != len(lista):
            _gravar(resto)
    if PASTA_RELATORIOS.exists():
        for arq in PASTA_RELATORIOS.glob(f"*_carteira_{cid}.md"):
            arq.unlink(missing_ok=True)
    return len(lista) - len(resto)


def executar_agora(id_: str, analisar, agora: datetime | None = None, relatar=None) -> dict:
    agora = agora or datetime.now(FUSO)
    ag = next((a for a in listar() if a["id"] == id_), None)
    if ag is None:
        raise LookupError("agendamento não encontrado")
    with _TravaArquivo() as trava:
        if not trava.ok:
            raise AgendaOcupada("outra análise agendada está rodando agora; tente em instantes")
        res = executar(ag, analisar, agora, relatar)
        _registrar(id_, res, agora, reagendar=False)
    return res


def _registrar(id_: str, res: dict, agora: datetime, reagendar: bool) -> None:
    with _trava_memoria:
        lista = _ler()
        achou = False
        for ag in lista:
            if ag["id"] == id_:
                achou = True
                ag["memoria"] = res.pop("memoria", ag.get("memoria", {}))
                ag["ultima_execucao"] = res["quando"]
                ag["ultimo_resultado"] = res
                if reagendar:
                    ag["proxima_execucao"] = proxima_execucao(ag, agora).isoformat()
        if achou:                      # excluído durante a execução: não regrava a lista por causa dele
            _gravar(lista)


def executar_pendentes(analisar, agora: datetime | None = None, relatar=None) -> list[str]:
    """Roda o que venceu. Devolve os ids executados. Seguro para chamar a cada minuto."""
    agora = agora or datetime.now(FUSO)
    feitos = []
    with _TravaArquivo() as trava:
        if not trava.ok:
            return feitos
        for ag in listar():
            if not ag.get("ativo", True):
                continue
            if datetime.fromisoformat(ag["proxima_execucao"]) > agora:
                continue
            if _EXECUTADOS.get(ag["id"]) == ag["proxima_execucao"]:
                continue               # já rodou; a gravação falhou — não repete (nem reenvia o e-mail) a cada minuto
            _EXECUTADOS[ag["id"]] = ag["proxima_execucao"]
            res = executar(ag, analisar, agora, relatar)
            _registrar(ag["id"], res, agora, reagendar=True)
            feitos.append(ag["id"])
    return feitos


class Relogio:
    """Thread do app: confere a agenda a cada `intervalo` segundos."""

    def __init__(self, analisar, intervalo: int = 60, relatar=None):
        self.analisar, self.intervalo, self.relatar = analisar, intervalo, relatar
        self.parar = threading.Event()
        self.ultima_volta: str | None = None
        self.ultimo_erro: str | None = None
        self.thread: threading.Thread | None = None

    def iniciar(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._laco, daemon=True, name="agenda")
        self.thread.start()

    def _laco(self):
        while not self.parar.is_set():
            agora = datetime.now(FUSO).isoformat(timespec="seconds")
            try:
                executar_pendentes(self.analisar, relatar=self.relatar)
                self.ultimo_erro = None
            except Exception as e:  # noqa: BLE001 — o relógio nunca morre por causa de uma volta ruim, mas registra
                log.exception("volta da agenda falhou")
                self.ultimo_erro = f"{agora}: {type(e).__name__}: {str(e)[:160]}"
            self.ultima_volta = agora
            self.parar.wait(self.intervalo)

    @property
    def rodando(self) -> bool:
        return bool(self.thread and self.thread.is_alive())
