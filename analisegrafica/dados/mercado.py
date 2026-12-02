"""Dados de contexto de mercado (gratuitos, sem chave).

- VIX e VIX3M (Cboe, via Yahoo): medo do mercado acionário e sua estrutura a termo
- ^IRX (T-bill de 13 semanas, via Yahoo): taxa livre de risco para Sharpe/Sortino
- Fear & Greed de cripto: api.alternative.me (índice público, 0 = medo extremo)
- DVOL (Deribit): volatilidade implícita de 30 dias do BTC e do ETH
"""
from __future__ import annotations

import time

import pandas as pd
import yfinance as yf

from .. import cache
from . import http

UA = {"User-Agent": "Mozilla/5.0 (compatible; analise-grafica/0.3)"}


def serie_fechamento(ticker: str, anos: int = 5) -> pd.Series:
    """Fechamento diário SEM o filtro de volume de `precos.diario`: índices
    (^VIX, ^IRX) não têm volume e sumiriam."""
    def baixar():
        df = yf.Ticker(ticker).history(period=f"{anos}y", interval="1d", auto_adjust=False)
        s = df["Close"].dropna()
        s.index = pd.DatetimeIndex(s.index.tz_localize(None).normalize(), name="data")
        return s[~s.index.duplicated(keep="last")]

    s = cache.memo(f"fech_{ticker}_{anos}y", 4, baixar)
    return s if s is not None else pd.Series(dtype=float)


def taxa_livre_de_risco(inicio: pd.Timestamp, fim: pd.Timestamp) -> float:
    """Média anual (fração) do T-bill de 13 semanas no período. Fallback 0."""
    irx = serie_fechamento("^IRX", 10)
    if irx.empty:
        return 0.0
    x = irx.loc[(irx.index >= inicio) & (irx.index <= fim)]
    if x.empty:
        x = irx.iloc[-5:]
    return float(x.mean()) / 100


def medo_ganancia_cripto(dias: int = 400) -> pd.Series:
    """Índice Fear & Greed de cripto (0–100), diário."""
    def baixar():
        r = http.get("https://api.alternative.me/fng/", params={"limit": dias}, headers=UA, timeout=20)
        r.raise_for_status()
        dados = r.json().get("data") or []
        s = pd.Series({pd.Timestamp(int(x["timestamp"]), unit="s").normalize(): float(x["value"]) for x in dados})
        return s.sort_index()

    s = cache.memo(f"fng_cripto_{dias}", 3, baixar)
    return s if s is not None else pd.Series(dtype=float)


def dvol(moeda: str, dias: int = 400) -> pd.Series:
    """DVOL da Deribit (vol. implícita 30d anualizada, em %) — só BTC e ETH."""
    moeda = moeda.upper()
    if moeda not in ("BTC", "ETH"):
        return pd.Series(dtype=float)

    def baixar():
        fim = int(time.time() * 1000)
        ini = fim - dias * 86_400_000
        r = http.get("https://www.deribit.com/api/v2/public/get_volatility_index_data",
                         params={"currency": moeda, "start_timestamp": ini, "end_timestamp": fim, "resolution": "1D"},
                         headers=UA, timeout=20)
        r.raise_for_status()
        linhas = (r.json().get("result") or {}).get("data") or []
        # [timestamp, abertura, máxima, mínima, fechamento]
        s = pd.Series({pd.Timestamp(x[0], unit="ms").normalize(): float(x[4]) for x in linhas})
        return s.sort_index()

    s = cache.memo(f"dvol_{moeda}_{dias}", 6, baixar)
    return s if s is not None else pd.Series(dtype=float)
