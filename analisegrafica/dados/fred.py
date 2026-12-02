"""Séries do FRED (Federal Reserve Bank of St. Louis) pelo CSV público, sem chave de API.

Usadas no resumo pós-evento: DFEDTARU/DFEDTARL (teto/piso da meta dos Fed Funds — a mudança vale no
dia SEGUINTE à decisão do FOMC), CPIAUCSL (índice de preços ao consumidor) e CPILFESL (núcleo, sem
alimentos e energia). Os valores são os ATUAIS do FRED (podem ter revisão desde a divulgação).
Testado em 18/11/2026: 200 OK, CSV "observation_date,<código>"; mês sem dado vem vazio (ex.: out/2025).
"""
from __future__ import annotations

import io
import re

import pandas as pd

from .. import cache
from . import http

UA = {"User-Agent": "analise-grafica/0.8 (series FRED)", "Accept": "text/csv"}


def _ler_csv(texto: str, codigo: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(texto))
    if df.shape[1] < 2:
        raise ValueError(f"FRED {codigo}: CSV inesperado")
    datas = pd.to_datetime(df.iloc[:, 0], errors="coerce")
    valores = pd.to_numeric(df.iloc[:, 1], errors="coerce")  # vazio ou "." → NaN
    s = pd.Series(valores.to_numpy(), index=pd.DatetimeIndex(datas), name=codigo)
    return s[s.index.notna()].sort_index()


def serie(codigo: str) -> pd.Series:
    codigo = (codigo or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{2,30}", codigo):
        raise ValueError(f"código FRED inválido: {codigo!r}")

    def baixar():
        r = http.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": codigo}, headers=UA, timeout=20)
        r.raise_for_status()
        return _ler_csv(r.text, codigo)

    return cache.memo(f"fred_{codigo}", 12, baixar)
