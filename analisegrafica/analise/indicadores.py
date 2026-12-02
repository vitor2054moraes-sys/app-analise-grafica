"""Indicadores técnicos clássicos, puros (arrays numpy → arrays numpy).

Cada valor no índice t usa só barras ≤ t (nada olha o futuro). Os primeiros
valores, sem histórico suficiente, saem NaN — e uma condição com NaN é falsa.

Todos são SIMÉTRICOS ao espelhamento de preço usado para testar a venda
(abertura, máxima, mínima, fechamento → −abertura, −mínima, −máxima, −fechamento):
o IFR vira 100 − IFR, a banda superior vira a inferior, etc. Assim, cada setup de
compra tem a sua versão de venda sem regra escrita duas vezes
(teste: `test_espelho_da_venda`).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _s(x: np.ndarray) -> pd.Series:
    return pd.Series(np.asarray(x, dtype=float))


def mms(x: np.ndarray, n: int) -> np.ndarray:
    """Média móvel simples."""
    return _s(x).rolling(n, min_periods=n).mean().to_numpy()


def mme(x: np.ndarray, n: int) -> np.ndarray:
    """Média móvel exponencial (span n, como nas plataformas de gráfico)."""
    return _s(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def _wilder(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def ifr(c: np.ndarray, n: int) -> np.ndarray:
    """Índice de Força Relativa (RSI) de Welles Wilder."""
    d = _s(c).diff()
    ganho = _wilder(d.clip(lower=0), n)
    perda = _wilder((-d).clip(lower=0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        v = 100 - 100 / (1 + ganho / perda)
    v = v.where(perda > 0, np.where(ganho > 0, 100.0, 50.0))
    return v.where(ganho.notna()).to_numpy()


def maximo(x: np.ndarray, n: int) -> np.ndarray:
    return _s(x).rolling(n, min_periods=n).max().to_numpy()


def minimo(x: np.ndarray, n: int) -> np.ndarray:
    return _s(x).rolling(n, min_periods=n).min().to_numpy()


def estocastico(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Estocástico lento: %K = média de 3 do %K rápido; %D = média de 3 do %K lento."""
    hh, ll = maximo(h, n), minimo(l, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rapido = np.where(hh > ll, 100 * (c - ll) / (hh - ll), 50.0)
    rapido[np.isnan(hh)] = np.nan
    k = mms(rapido, 3)
    return k, mms(k, 3)


def macd(c: np.ndarray, rapida: int = 12, lenta: int = 26, sinal: int = 9) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    linha = mme(c, rapida) - mme(c, lenta)
    sig = _s(linha).ewm(span=sinal, adjust=False, min_periods=sinal).mean().to_numpy()
    return linha, sig, linha - sig


def bollinger(c: np.ndarray, n: int = 20, k: float = 2.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    meio = mms(c, n)
    dp = _s(c).rolling(n, min_periods=n).std(ddof=0).to_numpy()
    return meio + k * dp, meio, meio - k * dp


def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> np.ndarray:
    """Average True Range de Wilder."""
    c1 = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.vstack([h - l, np.abs(h - c1), np.abs(l - c1)]), axis=0)
    return _wilder(_s(tr), n).to_numpy()


def williams_r(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> np.ndarray:
    """%R de Larry Williams (0 = no topo do intervalo, −100 = no fundo)."""
    hh, ll = maximo(h, n), minimo(l, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(hh > ll, -100 * (hh - c) / (hh - ll), -50.0) + np.where(np.isnan(hh), np.nan, 0)


def hilo(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """HiLo Activator (Robert Krausz): direção (+1 alta, −1 baixa) e a linha de stop.

    Vira para alta quando o fechamento passa a média das máximas anteriores; para baixa
    quando perde a média das mínimas anteriores; senão mantém a direção."""
    mh, ml = mms(h, n), mms(l, n)
    ref_h, ref_l = np.r_[np.nan, mh[:-1]], np.r_[np.nan, ml[:-1]]
    direcao = np.zeros(len(c))
    atual = 0.0
    for i in range(len(c)):
        if c[i] > ref_h[i]:
            atual = 1.0
        elif c[i] < ref_l[i]:
            atual = -1.0
        direcao[i] = atual
    direcao[np.isnan(ref_h)] = np.nan
    linha = np.where(direcao > 0, ml, np.where(direcao < 0, mh, np.nan))
    return direcao, linha
