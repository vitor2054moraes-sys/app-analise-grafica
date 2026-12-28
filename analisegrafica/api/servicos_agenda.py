"""Agenda da análise gráfica (sessão 57).

Arquivo próprio (e não mais linhas em `servicos.py`, que a revisão do ECC apontou como grande demais — achado 4.4), como
`servicos_setups`, `servicos_liquidez` e `servicos_medo`.

- `RELOGIO`: roda os agendamentos enquanto o app está aberto (o `app.py` liga e desliga);
- `agenda_*`: listar, criar, mudar, apagar e "Executar agora" (em segundo plano, revisão ECC 4.10);
- `agenda_criar_carteira`/`carteira_esquecida`: o relatório de condições de uma carteira do próprio admin, e o que some com ela.

A análise (`padroes`, `contexto`) e o relatório de carteira ficam no `servicos` e são chamados por `servicos.X` de propósito, para o
monkeypatch dos testes continuar valendo aqui.
"""
from __future__ import annotations

import threading

import pandas as pd

from .. import agenda, agenda_windows
from ..acesso import carteira as ac_carteira
from ..analise import relatorio_carteira as an_rel
from ..relatorio import relatorio_carteira as rel_md
from . import servicos
from .servicos import limpo


def _analisar_para_agenda(ticker: str, periodo: str) -> dict:
    # a agenda quer a leitura do momento, não a de 5 min atrás — esquece SÓ este ativo e período (revisão ECC 4.10:
    # antes limpava o cache da análise de todos os ativos de todo mundo)
    servicos.padroes.esquecer(ticker, periodo)
    servicos.contexto.esquecer(ticker, periodo, None)
    res = dict(servicos.padroes(ticker, periodo))                  # cópia: o dict do cache não é mexido
    if res.get("disponivel"):
        try:
            res["contexto"] = servicos.contexto(ticker, periodo, None)   # sessão 35: o bilhete traz também o contexto do período
        except Exception:  # noqa: BLE001 — sem contexto, o bilhete sai com a leitura de agora
            pass
    return res


def _relatar_para_agenda(ag: dict) -> tuple[str, str]:
    """Agendamento de carteira (só do admin, para a carteira DELE): o relatório de condições em Markdown."""
    comparar = agenda.COMPARAR_DA_FREQUENCIA[ag["frequencia"]]
    r = servicos.relatorio_carteira(ag["usuario_id"], ag["carteira_id"], comparar, ag.get("condicoes"), ag.get("regras") or [])
    n = len(r["mudancas"])
    return rel_md.markdown(r), f"Carteira {r['carteira']['nome']}: {n} condição(ões) mudaram ({len(r['ativos'])} ativos)"


RELOGIO = agenda.Relogio(_analisar_para_agenda, relatar=_relatar_para_agenda)


def _agendamento_publico(ag: dict) -> dict:
    x = {k: v for k, v in ag.items() if k != "memoria"}
    x["descricao"] = agenda.descrever(ag)
    return x


# revisão ECC 4.10 (sessão 24): "Executar agora" roda em segundo plano e responde na hora (a análise de vários ativos
# levava minutos com o pedido HTTP aberto). A tela acompanha por `executando` na lista da agenda.
_EXECUTANDO: dict[str, dict] = {}
_FALHAS_EXECUCAO: dict[str, str] = {}
_TRAVA_EXECUTANDO = threading.Lock()


def agenda_listar() -> dict:
    with _TRAVA_EXECUTANDO:
        executando, falhas = dict(_EXECUTANDO), dict(_FALHAS_EXECUCAO)
    return limpo({"agendamentos": [_agendamento_publico(a) for a in agenda.listar()],
                  "relogio": {"rodando": RELOGIO.rodando, "ultima_volta": RELOGIO.ultima_volta, "ultimo_erro": RELOGIO.ultimo_erro},
                  "windows": agenda_windows.estado(), "fuso": "America/Sao_Paulo (Brasília)",
                  "executando": executando, "falhas_execucao": falhas})


def agenda_criar(dados: dict) -> dict:
    return limpo(_agendamento_publico(agenda.criar(dados)))


def agenda_atualizar(id_: str, dados: dict) -> dict:
    return limpo(_agendamento_publico(agenda.atualizar(id_, dados)))


def agenda_remover(id_: str) -> dict:
    agenda.remover(id_)
    return {"ok": True}


def agenda_executar(id_: str, esperar: bool = False) -> dict:
    """Começa a análise em segundo plano e devolve na hora. `esperar` (testes, linha de comando): só volta no fim."""
    if not any(a["id"] == id_ for a in agenda.listar()):
        raise LookupError("agendamento não encontrado")
    with _TRAVA_EXECUTANDO:
        if id_ in _EXECUTANDO:
            raise agenda.AgendaOcupada("esta análise já está rodando")
        _EXECUTANDO[id_] = {"desde": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")}
        _FALHAS_EXECUCAO.pop(id_, None)

    def rodar():
        try:
            agenda.executar_agora(id_, _analisar_para_agenda, relatar=_relatar_para_agenda)
        except Exception as e:  # noqa: BLE001 — vira aviso no cartão do agendamento
            _FALHAS_EXECUCAO[id_] = str(e)
        finally:
            with _TRAVA_EXECUTANDO:
                _EXECUTANDO.pop(id_, None)

    fio = threading.Thread(target=rodar, daemon=True, name=f"agenda-agora-{id_[:8]}")
    fio.start()
    if esperar:
        fio.join()
    return {"iniciado": True, "id": id_}


def agenda_criar_carteira(uid: str, dados: dict) -> dict:
    """Agenda o relatório de condições de uma carteira do PRÓPRIO admin (a de outra pessoa dá "não encontrada")."""
    cart = ac_carteira.ver(uid, dados["carteira_id"])
    conds = dados.get("condicoes")
    an_rel.condicoes(conds, dados.get("regras"))  # valida antes de agendar (422 com a explicação)
    return agenda_criar({**dados, "tipo": "carteira", "usuario_id": uid, "carteira_nome": cart["nome"],
                         "condicoes": list(an_rel.PADRAO) if conds is None else conds})


def carteira_esquecida(cid: str) -> None:
    """Carteira apagada: o agendamento dela e os relatórios guardados vão junto (LGPD: nada sobra)."""
    agenda.esquecer_carteira(cid)


def agenda_windows_definir(instalar: bool) -> dict:
    return limpo(agenda_windows.instalar() if instalar else agenda_windows.remover())
