"""Mercado futuro perpétuo de cripto (Binance, API pública sem chave) — o combustível dos squeezes:

- taxa de financiamento (funding) a cada 8 h: positiva = comprados pagam os vendidos (muita gente
  comprada e alavancada); negativa = o contrário;
- contratos em aberto (open interest): quanto dinheiro alavancado está posicionado;
- proporção de contas compradas × vendidas (global, todos os usuários do futuro).
Testado em 19/11/2026: tudo responde deste computador. Par = {MOEDA}USDT; moeda sem futuro → None.
"""
from __future__ import annotations

import re

import pandas as pd
import requests

from .. import cache
from . import http

UA = {"User-Agent": "analise-grafica/0.9 (futuros de cripto)", "Accept": "application/json"}
BASE = "https://fapi.binance.com"


def _get(caminho: str, **params):
    r = http.get(f"{BASE}{caminho}", params=params, headers=UA, timeout=15)
    r.raise_for_status()
    return r.json()


def futuros(moeda: str) -> dict | None:
    moeda = (moeda or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,10}", moeda):
        raise ValueError(f"moeda inválida: {moeda!r}")
    par = f"{moeda}USDT"

    def baixar():
        try:
            agora = _get("/fapi/v1/premiumIndex", symbol=par)
        except requests.HTTPError:
            return {"sem_futuro": True}  # moeda sem contrato perpétuo na Binance
        funding = _get("/fapi/v1/fundingRate", symbol=par, limit=90)  # ~30 dias de 8 h
        oi = _get("/futures/data/openInterestHist", symbol=par, period="1d", limit=30)
        ls = _get("/futures/data/globalLongShortAccountRatio", symbol=par, period="1d", limit=30)
        serie = lambda xs, t, v: pd.Series({pd.Timestamp(int(x[t]), unit="ms"): float(x[v]) for x in xs}).sort_index()  # noqa: E731
        return {"par": par, "funding_atual": float(agora["lastFundingRate"]), "preco_marca": float(agora["markPrice"]),
                "funding": serie(funding, "fundingTime", "fundingRate"),
                "contratos_usd": serie(oi, "timestamp", "sumOpenInterestValue"),
                "compradas_vendidas": serie(ls, "timestamp", "longShortRatio")}

    d = cache.memo(f"futuros_{par}", 0.5, baixar)
    return None if not d or d.get("sem_futuro") else d
