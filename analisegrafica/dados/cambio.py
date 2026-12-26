"""O fechamento diário do câmbio no dia CERTO (sessão 54).

Nos pares do Yahoo ("USDBRL=X"), a abertura, a máxima e a mínima do dia estão certas, mas o "Close" das barras passadas é o preço do COMEÇO do
dia. Medido em 26/12/2026 contra as velas de 1 hora, um mês, erro mediano em pontos-base:

    par       Close × fim do dia   Close × começo do dia   abertura do dia seguinte × fim do dia
    USD/BRL         41,7                  2,0                          3,3
    EUR/USD         26,1                  2,3                          3,1
    USD/JPY         14,7                  0,3                          1,6

Lido do jeito que vem, o câmbio parece um dia atrasado: a variação do dia é a de ontem, e a relação com os outros ativos some. A correção:
- o fechamento de cada dia passa a ser a ABERTURA da barra seguinte (o mercado de câmbio não para entre um dia útil e outro);
- a última barra fica com o preço mais recente das velas de 1 hora. Sem ele, a barra sai: o "Close" dela não diz se é o preço de agora ou o
  do começo do dia, e é melhor faltar um dia que mostrar um fechamento errado;
- a linha que o Yahoo às vezes põe no sábado ou no domingo, com o último preço, serve de "barra seguinte" e sai.

A semana e o mês são refeitos do diário corrigido. O índice do dólar (DX-Y.NYB) vem certo da fonte e não passa por aqui.
"""
from __future__ import annotations

import logging

import pandas as pd
import yfinance as yf

from .. import cache

log = logging.getLogger(__name__)
PRECOS = ["open", "high", "low", "close"]
VALIDADE_ULTIMO_H = 2 / 60          # os alertas já guardam a cotação por 5 minutos


def eh_par(ticker: str) -> bool:
    return (ticker or "").upper().endswith("=X")


def corrigir(df: pd.DataFrame, ultimo: float | None = None) -> pd.DataFrame:
    """Barras diárias (índice só com a data) com o fechamento no dia certo. `ultimo`: o preço de agora, para a última barra."""
    if df is None or df.empty:
        return df
    df = df.sort_index().copy()
    df["close"] = df["open"].shift(-1)
    df.loc[df.index[-1], "close"] = float("nan") if ultimo is None else ultimo
    df = df[(df.index.weekday < 5) & df["close"].notna()].copy()
    df["high"], df["low"] = df[["high", "open", "close"]].max(axis=1), df[["low", "open", "close"]].min(axis=1)
    return df


def juntar(df: pd.DataFrame, intervalo: str) -> pd.DataFrame:
    """Diário corrigido → semana ("1wk", começando na segunda) ou mês ("1mo")."""
    if df is None or df.empty:
        return df
    inicio = df.index.to_period({"1wk": "W-SUN", "1mo": "M"}[intervalo]).start_time
    g = df.groupby(pd.DatetimeIndex(inicio, name="data"))
    return g.agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})


def ultimos(tickers: list[str]) -> dict[str, float]:
    """{par: preço mais recente} pelas velas de 1 hora. Quem não veio fica de fora: a última barra decide sem ele."""
    out, faltam = {}, []
    for t in tickers:
        guardado = cache.ler(f"cambio_agora_{t}", VALIDADE_ULTIMO_H)
        if guardado is not None:
            out[t] = guardado
        else:
            faltam.append(t)
    if not faltam:
        return out
    from . import valor_mercado                              # a mesma trava dos outros lotes: pedidos juntos fazem o Yahoo recusar parte
    try:
        with valor_mercado._TRAVA_LOTE:
            df = yf.download(faltam, period="5d", interval="60m", auto_adjust=False, progress=False, group_by="ticker", threads=True)
    except Exception as e:  # noqa: BLE001 — fonte fora: a barra de hoje usa o que já tem
        log.warning("câmbio: o preço de agora não veio (%s)", type(e).__name__)
        return out
    if df is None or df.empty:
        return out
    for t in faltam:
        try:
            c = (df[t] if isinstance(df.columns, pd.MultiIndex) else df)["Close"].dropna()
        except (KeyError, TypeError):
            continue
        if len(c) and float(c.iloc[-1]) > 0:
            out[t] = float(c.iloc[-1])
            cache.gravar(f"cambio_agora_{t}", out[t])
    return out


def ultimo(ticker: str) -> float | None:
    return ultimos([ticker]).get(ticker)


def corrigir_lote(lote: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """O mesmo, em {campo: barras × ativos}. O que não é par (o índice do dólar) fica como veio."""
    pares = [t for t in lote["close"].columns if eh_par(t)]
    if not pares:
        return lote
    agora = ultimos(pares)
    out = {k: v.copy() for k, v in lote.items()}
    for t in pares:
        d = pd.DataFrame({k: lote[k][t] for k in PRECOS}).dropna(subset=["open", "close"])
        certo = corrigir(d, agora.get(t))
        for k in PRECOS:
            out[k][t] = certo[k].reindex(out[k].index)
    fica = out["close"].notna().any(axis=1)
    return {k: v.loc[fica] for k, v in out.items()}
