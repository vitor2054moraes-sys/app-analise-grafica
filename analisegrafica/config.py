"""Carrega o config.toml e expõe caminhos do projeto."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CACHE = RAIZ / "dados_cache"

PADRAO = {
    "geral": {
        "anos_historico": 5,
        "horizonte_dias": 10,
        "atr_reversao": 1.5,
        "atr_movimento": 3.0,
        "pasta_saida": "saida",
        "pasta_bilhetes": "bilhetes/pregao",
    },
    "lista": {"tickers": ["AAPL", "MSFT", "NVDA"]},
    "universo": {"tickers": ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "JPM", "XOM", "KO", "JNJ"]},
    "grandes_negocios": {
        "multiplo_volume": 4.0,
        "quantil_financeiro": 0.90,
        "quantil_extremo": 0.995,
        "juntar_barras": 3,
    },
    "vpin": {
        "buckets_por_dia_1h": 8,
        "janela_buckets_1h": 40,
        "buckets_por_dia_5m": 50,
        "janela_buckets_5m": 50,
    },
    "noticias": {"dias": 120, "estimacao_dias": 120, "t_critico": 1.96},
    "nomes": {},
}


def _mesclar(base: dict, extra: dict) -> dict:
    saida = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(saida.get(k), dict):
            saida[k] = _mesclar(saida[k], v)
        else:
            saida[k] = v
    return saida


def carregar(caminho: str | Path | None = None) -> dict:
    caminho = Path(caminho) if caminho else RAIZ / "config.toml"
    cfg = PADRAO
    if caminho.exists():
        with open(caminho, "rb") as f:
            cfg = _mesclar(PADRAO, tomllib.load(f))
    cfg = copy.deepcopy(cfg)
    cfg["_raiz"] = RAIZ
    return cfg


def eh_b3(ticker: str) -> bool:
    """Ativo da B3 (ticker do Yahoo com ".SA"). A B3 ficou fora de 12/11 a 01/12/2026; na sessão 29 o usuário pediu
    "coloque investimentos da B3 no app" — ações, FIIs, ETFs e BDRs entram (fase 1: busca, ativo, carteira, alertas)."""
    return (ticker or "").upper().endswith(".SA")


def moeda(ticker: str) -> str:
    """O símbolo da moeda em que o preço do ativo está: R$ na B3, US$ nos EUA e em cripto, a segunda moeda do par no
    câmbio (sessão 30), "" num índice."""
    from .ativos import moeda_cotacao
    return moeda_cotacao(ticker)


def benchmark(ticker: str) -> str:
    """Índice de mercado usado no estudo de evento (retorno anormal)."""
    return "^BVSP" if eh_b3(ticker) else "SPY"
