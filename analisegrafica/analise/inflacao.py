"""Inflação e juro real (sessão 49) — puro: acumula variações mensais e desconta a inflação do juro.

- Brasil: o SGS entrega a variação do MÊS em %; o acumulado em 12 meses é o PRODUTO dos 12 (não a soma).
- EUA: o FRED entrega o número-índice; 12 meses = índice de hoje ÷ índice do mesmo mês do ano anterior. Mês sem dado
  (o CPI de out/2025 não saiu) fica vazio: nada é interpolado.
- Juro real = (1 + juro) ÷ (1 + inflação de 12 meses) − 1. É o juro de hoje contra a inflação que JÁ passou (ex-post),
  não a esperada.
"""
from __future__ import annotations

import pandas as pd


def _mensal(s: pd.Series) -> pd.Series:
    s = s.dropna().sort_index()
    s.index = pd.DatetimeIndex(s.index).to_period("M")
    return s[~s.index.duplicated(keep="last")]


def acumulado_12m(variacao: pd.Series) -> pd.Series:
    """De variação mensal em % para o acumulado em 12 meses em %. Só onde há 12 meses SEGUIDOS."""
    s = _mensal(variacao)
    if s.empty:
        return s
    s = s.reindex(pd.period_range(s.index[0], s.index[-1], freq="M"))
    return ((1 + s / 100).rolling(12, min_periods=12).apply(lambda x: x.prod(), raw=True) - 1).mul(100).dropna()


def indice_12m(indice: pd.Series) -> pd.Series:
    """De número-índice para a variação em 12 meses em %. Mês sem o par do ano anterior fica de fora."""
    s = _mensal(indice)
    if s.empty:
        return s
    s = s.reindex(pd.period_range(s.index[0], s.index[-1], freq="M"))
    return ((s / s.shift(12) - 1) * 100).dropna()


def juro_real(juro: float | None, inflacao_12m: float | None) -> float | None:
    if juro is None or inflacao_12m is None:
        return None
    return ((1 + juro / 100) / (1 + inflacao_12m / 100) - 1) * 100


def medida(doze: pd.Series, mes: pd.Series | None, anos: int = 5) -> dict:
    """O que a tela mostra de UM índice: 12 meses agora, há um ano, o último mês e a série."""
    if doze.empty:
        return {"ok": False, "motivo": "sem dado"}
    ultimo = doze.index[-1]
    antes = doze.get(ultimo - 12)
    m = _mensal(mes) if mes is not None else None
    serie = doze[doze.index > ultimo - 12 * anos]
    return {"ok": True, "mes": str(ultimo), "doze": float(doze.iloc[-1]), "doze_ha_1a": None if antes is None else float(antes),
            "no_mes": None if m is None or m.empty else float(m.iloc[-1]),
            "mes_do_dado": None if m is None or m.empty else str(m.index[-1]),
            "serie": [[f"{p}-01", float(v)] for p, v in serie.items()]}
