"""Livro de ofertas de cripto AGORA (nível 2), por APIs públicas sem chave.

Ordem: Coinbase Exchange (EUA, par em USD, livro inteiro agregado por preço) → Kraken (até 500 níveis
por lado) → Binance (par em USDT). Testado em 18/11/2026: as três respondem deste computador.
Limites públicos: Coinbase 10 pedidos/s por IP; Binance 6.000 de peso/min (limit=1000 pesa 50);
o app pede no máximo 1 vez a cada 25 s por moeda (cache em memória no serviço).
Para ações dos EUA o nível 2 é pago nas bolsas — o mapa delas usa o volume negociado por preço.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from . import http

UA = {"User-Agent": "analise-grafica/0.8 (livro de ofertas)", "Accept": "application/json"}
TEMPO = 15
_KRAKEN = {"BTC": "XBT", "DOGE": "XDG"}


def _pares(linhas) -> list[tuple[float, float]]:
    return [(float(x[0]), float(x[1])) for x in linhas]


def _coinbase(moeda: str) -> dict:
    r = http.get(f"https://api.exchange.coinbase.com/products/{moeda}-USD/book", params={"level": 2},
                     headers=UA, timeout=TEMPO)
    r.raise_for_status()
    j = r.json()
    return {"bids": _pares(j["bids"]), "asks": _pares(j["asks"]), "fonte": "Coinbase Exchange",
            "par": f"{moeda}-USD", "cotacao": "USD"}


def _kraken(moeda: str) -> dict:
    par = f"{_KRAKEN.get(moeda, moeda)}USD"
    r = http.get("https://api.kraken.com/0/public/Depth", params={"pair": par, "count": 500}, headers=UA, timeout=TEMPO)
    r.raise_for_status()
    j = r.json()
    if j.get("error"):
        raise RuntimeError(", ".join(map(str, j["error"]))[:120])
    dados = next(iter((j.get("result") or {}).values()))
    return {"bids": _pares(dados["bids"]), "asks": _pares(dados["asks"]), "fonte": "Kraken", "par": par, "cotacao": "USD"}


def _binance(moeda: str) -> dict:
    r = http.get("https://api.binance.com/api/v3/depth", params={"symbol": f"{moeda}USDT", "limit": 1000},
                     headers=UA, timeout=TEMPO)
    r.raise_for_status()
    j = r.json()
    if "bids" not in j:
        raise RuntimeError(str(j.get("msg", "resposta sem livro"))[:120])
    return {"bids": _pares(j["bids"]), "asks": _pares(j["asks"]), "fonte": "Binance", "par": f"{moeda}USDT",
            "cotacao": "USDT"}


FONTES = (("Coinbase", _coinbase), ("Kraken", _kraken), ("Binance", _binance))


def buscar(moeda: str) -> dict:
    moeda = (moeda or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,10}", moeda):
        raise ValueError(f"moeda inválida: {moeda!r}")
    falhas = []
    for nome, f in FONTES:
        try:
            livro = f(moeda)
        except Exception as e:  # noqa: BLE001 — uma corretora fora não derruba o painel
            falhas.append(f"{nome}: {type(e).__name__}")
            continue
        if livro["bids"] and livro["asks"]:
            livro["hora"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            livro["falhas"] = falhas
            return livro
        falhas.append(f"{nome}: livro vazio")
    raise RuntimeError("livro de ofertas indisponível agora — " + "; ".join(falhas))
