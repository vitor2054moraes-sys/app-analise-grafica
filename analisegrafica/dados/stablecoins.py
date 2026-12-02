"""Estoque total de stablecoins (dólares digitais em circulação), pela API pública da DefiLlama — sem chave.

Sessão 23 (Tendência macro; o "fluxo de stablecoins" do Cripto Control, na nossa versão): a série diária do valor em
US$ de TODAS as stablecoins somadas (`totalCirculatingUSD`, todas as moedas de referência). Subir = mais dólar digital
disponível dentro do cripto. Testado em 27/11/2026: 200 OK, lista [{date (epoch s), totalCirculatingUSD: {peggedUSD…}}].
"""
from __future__ import annotations

import pandas as pd

from .. import cache
from . import http

URL = "https://stablecoins.llama.fi/stablecoincharts/all"
UA = {"User-Agent": "analise-grafica/0.9 (estoque de stablecoins)", "Accept": "application/json"}


def _ler(dados: list) -> pd.Series:
    pontos = {}
    for x in dados or []:
        try:
            dia = pd.Timestamp(int(x["date"]), unit="s").normalize()
            total = sum(float(v) for v in (x.get("totalCirculatingUSD") or {}).values() if isinstance(v, (int, float)))
        except (KeyError, TypeError, ValueError):
            continue
        if total > 0:
            pontos[dia] = total
    return pd.Series(pontos, dtype=float).sort_index()


def total() -> pd.Series:
    def baixar():
        r = http.get(URL, headers=UA, timeout=30)
        r.raise_for_status()
        s = _ler(r.json())
        return s if len(s) else None
    s = cache.memo("stablecoins_total_v1", 6, baixar)
    if s is None:
        raise RuntimeError("DefiLlama sem dados de stablecoins agora")
    return s
