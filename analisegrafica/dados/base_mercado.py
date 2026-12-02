"""Base LOCAL de dados de mercado da área "Cripto ao vivo" (sessão 13): fotos das faixas do livro, eventos
(parede retirada…), liquidações reais e, desde a sessão 18, o livro no tempo (blocos de 5 min). Não é dado pessoal; fica em %LOCALAPPDATA%\\AnaliseGrafica\\mercado (fora do
OneDrive: o OneDrive trava SQLite que muda a cada 12 s) e é apagada por idade (config_cripto.RETER_*)."""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .. import config_cripto as cfg
from ..locais import PASTA

CAMINHO: Path = PASTA / "mercado" / "cripto_vivo.db"
_TRAVA = threading.Lock()
ESQUEMA = """
CREATE TABLE IF NOT EXISTS fotos (
    moeda TEXT NOT NULL, ts INTEGER NOT NULL, lado TEXT NOT NULL, faixa REAL NOT NULL, usd REAL NOT NULL,
    PRIMARY KEY (moeda, ts, lado, faixa)
);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, moeda TEXT NOT NULL, ts INTEGER NOT NULL, tipo TEXT NOT NULL,
    lado TEXT NOT NULL, faixa_min REAL NOT NULL, faixa_max REAL NOT NULL, usd_antes REAL NOT NULL, usd_depois REAL NOT NULL,
    detalhe TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS eventos_moeda_ts ON eventos(moeda, ts);
CREATE TABLE IF NOT EXISTS liquidacoes (
    fonte TEXT NOT NULL, moeda TEXT NOT NULL, ts INTEGER NOT NULL, lado TEXT NOT NULL, preco REAL NOT NULL,
    moedas REAL NOT NULL, usd REAL NOT NULL,
    PRIMARY KEY (fonte, moeda, ts, lado, preco, moedas)
);
-- sessão 18: livro no tempo — média de cada faixa LIDA em blocos de 5 min (ts = início do bloco)
CREATE TABLE IF NOT EXISTS livro_tempo (
    moeda TEXT NOT NULL, ts INTEGER NOT NULL, lado TEXT NOT NULL, faixa REAL NOT NULL, passo REAL NOT NULL, usd REAL NOT NULL,
    PRIMARY KEY (moeda, ts, lado, faixa)
);
CREATE TABLE IF NOT EXISTS livro_tempo_meio (
    moeda TEXT NOT NULL, ts INTEGER NOT NULL, preco REAL NOT NULL, fotos INTEGER NOT NULL,
    PRIMARY KEY (moeda, ts)
);
-- moedas cujo livro o admin mandou guardar mesmo com a tela fechada (enquanto o app estiver aberto)
CREATE TABLE IF NOT EXISTS livro_guardar (moeda TEXT PRIMARY KEY, desde INTEGER NOT NULL);
"""


@contextmanager
def conexao():
    CAMINHO.parent.mkdir(parents=True, exist_ok=True)
    with _TRAVA:
        con = sqlite3.connect(CAMINHO, timeout=15)
        try:
            con.executescript(ESQUEMA)
            con.row_factory = sqlite3.Row
            yield con
            con.commit()
        finally:
            con.close()


def gravar_foto(moeda: str, ts: int, faixas: list[tuple[str, float, float]]) -> None:
    """faixas: (lado, início da faixa, US$)."""
    with conexao() as c:
        c.executemany("INSERT OR REPLACE INTO fotos VALUES (?, ?, ?, ?, ?)", [(moeda, ts, l, f, u) for l, f, u in faixas])


def fotos(moeda: str, desde_ms: int) -> list[sqlite3.Row]:
    with conexao() as c:
        return c.execute("SELECT ts, lado, faixa, usd FROM fotos WHERE moeda = ? AND ts >= ? ORDER BY ts",
                         (moeda, desde_ms)).fetchall()


def gravar_evento(e: dict) -> None:
    with conexao() as c:
        c.execute("INSERT INTO eventos (moeda, ts, tipo, lado, faixa_min, faixa_max, usd_antes, usd_depois, detalhe) "
                  "VALUES (:moeda, :ts, :tipo, :lado, :faixa_min, :faixa_max, :usd_antes, :usd_depois, :detalhe)", e)


def eventos(moedas: tuple[str, ...] | list[str], desde_ms: int) -> list[dict]:
    if not moedas:
        return []
    marcas = ",".join("?" * len(moedas))
    with conexao() as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM eventos WHERE moeda IN ({marcas}) AND ts >= ? ORDER BY ts DESC",
                                           (*moedas, desde_ms))]


def gravar_liquidacoes(fonte: str, moeda: str, itens: list[dict]) -> int:
    with conexao() as c:
        antes = c.total_changes
        c.executemany("INSERT OR IGNORE INTO liquidacoes VALUES (?, ?, ?, ?, ?, ?, ?)",
                      [(fonte, moeda, x["ts"], x["lado"], x["preco"], x["moedas"], x["usd"]) for x in itens])
        return c.total_changes - antes


def liquidacoes(moeda: str, desde_ms: int) -> list[dict]:
    with conexao() as c:
        return [dict(r) for r in c.execute("SELECT fonte, ts, lado, preco, moedas, usd FROM liquidacoes "
                                           "WHERE moeda = ? AND ts >= ? ORDER BY ts", (moeda, desde_ms))]


def gravar_livro_tempo(moeda: str, ts: int, preco: float, fotos: int, faixas: list[tuple[str, float, float, float]]) -> None:
    """Um bloco de 5 min: o preço médio e cada faixa lida (lado, início, passo, US$ médio)."""
    with conexao() as c:
        c.execute("INSERT OR REPLACE INTO livro_tempo_meio VALUES (?, ?, ?, ?)", (moeda, ts, preco, fotos))
        c.executemany("INSERT OR REPLACE INTO livro_tempo VALUES (?, ?, ?, ?, ?, ?)",
                      [(moeda, ts, l, f, p, u) for l, f, p, u in faixas])


def livro_tempo(moeda: str, desde_ms: int) -> tuple[list[tuple], list[tuple]]:
    """(blocos [(ts, preço, fotos)], faixas [(ts, lado, início, passo, US$)]) desde `desde_ms`."""
    with conexao() as c:
        blocos = [tuple(r) for r in c.execute("SELECT ts, preco, fotos FROM livro_tempo_meio WHERE moeda = ? AND ts >= ? "
                                              "ORDER BY ts", (moeda, desde_ms))]
        faixas = [tuple(r) for r in c.execute("SELECT ts, lado, faixa, passo, usd FROM livro_tempo WHERE moeda = ? AND ts >= ?",
                                              (moeda, desde_ms))]
    return blocos, faixas


def guardar_sempre() -> set[str]:
    with conexao() as c:
        return {r[0] for r in c.execute("SELECT moeda FROM livro_guardar")}


def definir_guardar(moeda: str, ligado: bool, agora_ms: int | None = None) -> None:
    with conexao() as c:
        if ligado:
            c.execute("INSERT OR IGNORE INTO livro_guardar VALUES (?, ?)", (moeda, agora_ms or int(time.time() * 1000)))
        else:
            c.execute("DELETE FROM livro_guardar WHERE moeda = ?", (moeda,))


def limpar(agora_ms: int | None = None) -> None:
    agora_ms = agora_ms or int(time.time() * 1000)
    with conexao() as c:
        c.execute("DELETE FROM fotos WHERE ts < ?", (agora_ms - cfg.RETER_FOTOS_H * 3_600_000,))
        c.execute("DELETE FROM livro_tempo WHERE ts < ?", (agora_ms - cfg.RETER_LIVRO_DIAS * 86_400_000,))
        c.execute("DELETE FROM livro_tempo_meio WHERE ts < ?", (agora_ms - cfg.RETER_LIVRO_DIAS * 86_400_000,))
        c.execute("DELETE FROM eventos WHERE ts < ?", (agora_ms - cfg.RETER_EVENTOS_DIAS * 86_400_000,))
        c.execute("DELETE FROM liquidacoes WHERE ts < ?", (agora_ms - cfg.RETER_EVENTOS_DIAS * 86_400_000,))
