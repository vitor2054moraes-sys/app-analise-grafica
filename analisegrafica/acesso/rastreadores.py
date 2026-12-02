"""Rastreadores salvos e os avisos deles (sessão 23).

O "alerta do radar" do Cripto Control, na nossa versão: a pessoa salva uma fórmula do Rastreador (universo, tempo
gráfico e, se quiser, uma carteira dela) e liga "avisar". O avaliador (o mesmo dos alertas de média, a cada 5 min com
o app aberto) roda a fórmula e grava UM aviso por ativo e barra em que a condição COMEÇOU — nada de repetir o mesmo
ativo a cada volta, nem de avisar de quem já estava na lista quando o rastreador foi salvo.

Dado pessoal (LGPD): fórmulas e avisos são da pessoa; entram na exportação; avisos ficam RETER_DIAS; saem com a conta
(e o rastreador de uma carteira sai com a carteira). TODA operação confere o dono.
"""
from __future__ import annotations

import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from . import banco
from .carteira import CarteiraNaoEncontrada

MAX_POR_PESSOA = 20
RETER_DIAS = 90
NOME_MAX = 60
UNIVERSOS = ("acoes", "criptos", "etfs", "renda_fixa", "carteira")
INTERVALOS = ("1h", "4h", "1d", "1sem")


class RastreadorNaoEncontrado(LookupError):
    pass


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _linha(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "nome": r["nome"], "formula": r["formula"], "universo": r["universo"],
            "carteira_id": r["carteira_id"], "intervalo": r["intervalo"], "avisar": bool(r["avisar"]),
            "avaliado_em": r["avaliado_em"], "criado_em": r["criado_em"]}


def _validar(nome: str, formula: str, universo: str, intervalo: str) -> tuple[str, str]:
    from ..analise import formula as fm   # a fórmula salva precisa compilar (mensagem de erro igual à da tela)

    nome = " ".join((nome or "").split())
    if not 1 <= len(nome) <= NOME_MAX:
        raise ValueError(f"dê um nome de 1 a {NOME_MAX} caracteres")
    if universo not in UNIVERSOS:
        raise ValueError(f"universo deve ser um de {', '.join(UNIVERSOS)}")
    if intervalo not in INTERVALOS:
        raise ValueError(f"tempo gráfico deve ser um de {', '.join(INTERVALOS)}")
    return nome, fm.compilar(formula).texto


def criar(uid: str, nome: str, formula: str, universo: str, intervalo: str, carteira_id: str | None = None,
          avisar: bool = True) -> dict:
    nome, formula = _validar(nome, formula, universo, intervalo)
    with banco.transacao() as c:
        if universo == "carteira":
            if not carteira_id or not c.execute("SELECT 1 FROM carteiras WHERE id = ? AND usuario_id = ?",
                                                (carteira_id, uid)).fetchone():
                raise CarteiraNaoEncontrada("carteira não encontrada")
        else:
            carteira_id = None
        if c.execute("SELECT COUNT(*) FROM rastreadores WHERE usuario_id = ?", (uid,)).fetchone()[0] >= MAX_POR_PESSOA:
            raise ValueError(f"limite de {MAX_POR_PESSOA} rastreadores salvos por pessoa")
        rid = secrets.token_hex(8)
        c.execute("INSERT INTO rastreadores (id, usuario_id, nome, formula, universo, carteira_id, intervalo, avisar, criado_em) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (rid, uid, nome, formula, universo, carteira_id, intervalo,
                                                        1 if avisar else 0, _agora()))
        return _linha(c.execute("SELECT * FROM rastreadores WHERE id = ?", (rid,)).fetchone())


def listar(uid: str) -> list[dict]:
    with banco.conexao() as c:
        return [_linha(r) for r in c.execute("SELECT * FROM rastreadores WHERE usuario_id = ? ORDER BY criado_em, rowid", (uid,))]


def _meu(c: sqlite3.Connection, uid: str, rid: str) -> sqlite3.Row:
    r = c.execute("SELECT * FROM rastreadores WHERE id = ? AND usuario_id = ?", (rid, uid)).fetchone()
    if not r:
        raise RastreadorNaoEncontrado("rastreador não encontrado")
    return r


def alterar(uid: str, rid: str, avisar: bool | None = None, nome: str | None = None) -> dict:
    with banco.transacao() as c:
        r = _meu(c, uid, rid)
        if nome is not None:
            nome, _ = _validar(nome, r["formula"], r["universo"], r["intervalo"])
            c.execute("UPDATE rastreadores SET nome = ? WHERE id = ?", (nome, rid))
        if avisar is not None:
            c.execute("UPDATE rastreadores SET avisar = ? WHERE id = ?", (1 if avisar else 0, rid))
        return _linha(c.execute("SELECT * FROM rastreadores WHERE id = ?", (rid,)).fetchone())


def apagar(uid: str, rid: str) -> None:
    with banco.transacao() as c:
        _meu(c, uid, rid)
        c.execute("DELETE FROM rastreadores WHERE id = ?", (rid,))


# ------------------------------------------------------------------ avaliador
def para_avaliar() -> list[dict]:
    """Os rastreadores com "avisar" ligado, de todo mundo (o avaliador roda sem sessão)."""
    with banco.conexao() as c:
        return [{**_linha(r), "usuario_id": r["usuario_id"]} for r in c.execute("SELECT * FROM rastreadores WHERE avisar = 1")]


def marcar_avaliado(rid: str) -> None:
    with banco.transacao() as c:
        c.execute("UPDATE rastreadores SET avaliado_em = ? WHERE id = ?", (_agora(), rid))


def registrar_avisos(r: dict, itens: list[dict]) -> int:
    """Um aviso por (rastreador, ativo, barra); repetir a mesma barra não grava de novo. Devolve quantos são novos."""
    if not itens:
        return 0
    agora = int(time.time())
    n = 0
    with banco.transacao() as c:
        if not c.execute("SELECT 1 FROM rastreadores WHERE id = ?", (r["id"],)).fetchone():
            return 0   # apagado no meio da avaliação
        for x in itens:
            n += c.execute("INSERT OR IGNORE INTO rastreador_avisos (usuario_id, rastreador_id, nome, ticker, barra, ts, preco) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (r["usuario_id"], r["id"], r["nome"], x["ticker"], x["barra"], agora, x.get("preco"))).rowcount
    return n


def limpar_antigos(dias: int = RETER_DIAS) -> int:
    corte = int((datetime.now(timezone.utc) - timedelta(days=dias)).timestamp())
    with banco.transacao() as c:
        return c.execute("DELETE FROM rastreador_avisos WHERE ts < ?", (corte,)).rowcount


# ------------------------------------------------------------------ avisos da pessoa
def avisos(uid: str, limite: int = 100) -> dict:
    with banco.conexao() as c:
        lista = [{"id": r["id"], "rastreador_id": r["rastreador_id"], "nome": r["nome"], "ticker": r["ticker"],
                  "barra": r["barra"], "ts": r["ts"], "preco": r["preco"], "visto": bool(r["visto"])}
                 for r in c.execute("SELECT * FROM rastreador_avisos WHERE usuario_id = ? ORDER BY id DESC LIMIT ?", (uid, limite))]
        nao = c.execute("SELECT COUNT(*) FROM rastreador_avisos WHERE usuario_id = ? AND visto = 0", (uid,)).fetchone()[0]
    return {"avisos": lista, "nao_vistos": nao, "reter_dias": RETER_DIAS}


def marcar_vistos(uid: str) -> int:
    with banco.transacao() as c:
        return c.execute("UPDATE rastreador_avisos SET visto = 1 WHERE usuario_id = ? AND visto = 0", (uid,)).rowcount


def exportar(c: sqlite3.Connection, uid: str) -> dict:
    return {
        "rastreadores": [{k: v for k, v in _linha(r).items() if k != "id"}
                         for r in c.execute("SELECT * FROM rastreadores WHERE usuario_id = ? ORDER BY criado_em", (uid,))],
        "avisos": [{"rastreador": r["nome"], "ativo": r["ticker"], "barra": r["barra"], "preco": r["preco"],
                    "quando": datetime.fromtimestamp(r["ts"], timezone.utc).isoformat(timespec="seconds")}
                   for r in c.execute("SELECT * FROM rastreador_avisos WHERE usuario_id = ? ORDER BY id", (uid,))],
    }
