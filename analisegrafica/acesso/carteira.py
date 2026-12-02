"""Carteiras de cada usuário: várias listas com nome (ex.: "Dividendos", "Cripto", "Para estudar"),
cada uma com os ativos que ele quer acompanhar — põe e tira quando quiser.

É dado pessoal (LGPD): entra na exportação de "meus dados" e sai junto com a conta (ON DELETE CASCADE).
Guarda só o nome da carteira, o código do ativo e quando entrou — nada de quantidade, preço pago ou valor.
TODA operação confere o dono: a carteira de outra pessoa responde "não encontrada" (nem confirma que existe).
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timezone

from ..ativos import normalizar
from . import banco

MAX_CARTEIRAS = 20
MAXIMO = 60  # ativos por carteira


class CarteiraNaoEncontrada(LookupError):
    pass


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _nome(nome: str) -> str:
    n = " ".join((nome or "").split())
    if not 1 <= len(n) <= 40 or any(ord(ch) < 32 for ch in n):
        raise ValueError("o nome da carteira deve ter de 1 a 40 caracteres")
    return n


def _dona(c: sqlite3.Connection, uid: str, cid: str) -> sqlite3.Row:
    r = c.execute("SELECT id, nome, criado_em FROM carteiras WHERE id = ? AND usuario_id = ?", (cid, uid)).fetchone()
    if r is None:
        raise CarteiraNaoEncontrada("carteira não encontrada")
    return r


def _tickers(c: sqlite3.Connection, cid: str) -> list[dict]:
    return [{"ticker": r["ticker"], "criado_em": r["criado_em"]}
            for r in c.execute("SELECT ticker, criado_em FROM carteira_itens WHERE carteira_id = ? ORDER BY criado_em, rowid", (cid,))]


def todos_os_tickers() -> list[str]:
    """Os códigos de TODAS as carteiras (sem dono): só para o pré-aquecimento das cotações, nunca sai do servidor."""
    with banco.conexao() as c:
        return [r["ticker"] for r in c.execute("SELECT DISTINCT ticker FROM carteira_itens ORDER BY ticker")]


def listar(uid: str) -> list[dict]:
    """As carteiras do usuário, na ordem em que foram criadas, com os códigos de cada uma."""
    with banco.conexao() as c:
        return [{"id": r["id"], "nome": r["nome"], "criado_em": r["criado_em"], "tickers": [x["ticker"] for x in _tickers(c, r["id"])]}
                for r in c.execute("SELECT id, nome, criado_em FROM carteiras WHERE usuario_id = ? ORDER BY criado_em, rowid", (uid,))]


def ver(uid: str, cid: str) -> dict:
    with banco.conexao() as c:
        r = _dona(c, uid, cid)
        return {"id": r["id"], "nome": r["nome"], "criado_em": r["criado_em"], "itens": _tickers(c, cid)}


def criar(uid: str, nome: str) -> dict:
    n = _nome(nome)
    cid = secrets.token_hex(8)
    with banco.transacao() as c:
        if c.execute("SELECT COUNT(*) FROM carteiras WHERE usuario_id = ?", (uid,)).fetchone()[0] >= MAX_CARTEIRAS:
            raise ValueError(f"cada conta pode ter até {MAX_CARTEIRAS} carteiras")
        try:
            c.execute("INSERT INTO carteiras (id, usuario_id, nome, criado_em) VALUES (?, ?, ?, ?)", (cid, uid, n, _agora()))
        except sqlite3.IntegrityError:
            raise ValueError(f"você já tem uma carteira chamada \"{n}\"") from None
    return ver(uid, cid)


def renomear(uid: str, cid: str, nome: str) -> dict:
    n = _nome(nome)
    with banco.transacao() as c:
        _dona(c, uid, cid)
        try:
            c.execute("UPDATE carteiras SET nome = ? WHERE id = ?", (n, cid))
        except sqlite3.IntegrityError:
            raise ValueError(f"você já tem uma carteira chamada \"{n}\"") from None
    return ver(uid, cid)


def apagar(uid: str, cid: str) -> None:
    with banco.transacao() as c:
        _dona(c, uid, cid)
        c.execute("DELETE FROM carteiras WHERE id = ?", (cid,))  # os itens saem junto (CASCADE)


def adicionar(uid: str, cid: str, ticker: str) -> dict:
    t = normalizar(ticker)  # ValueError para lixo
    with banco.transacao() as c:
        _dona(c, uid, cid)
        ja = c.execute("SELECT 1 FROM carteira_itens WHERE carteira_id = ? AND ticker = ?", (cid, t)).fetchone()
        if not ja and c.execute("SELECT COUNT(*) FROM carteira_itens WHERE carteira_id = ?", (cid,)).fetchone()[0] >= MAXIMO:
            raise ValueError(f"cada carteira aceita até {MAXIMO} ativos")
        c.execute("INSERT OR IGNORE INTO carteira_itens (carteira_id, ticker, criado_em) VALUES (?, ?, ?)", (cid, t, _agora()))
    return ver(uid, cid)


def remover(uid: str, cid: str, ticker: str) -> dict:
    t = normalizar(ticker)
    with banco.transacao() as c:
        _dona(c, uid, cid)
        c.execute("DELETE FROM carteira_itens WHERE carteira_id = ? AND ticker = ?", (cid, t))
    return ver(uid, cid)
