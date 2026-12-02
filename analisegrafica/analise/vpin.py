"""VPIN — Volume-Synchronized Probability of Informed Trading.

Easley, López de Prado & O'Hara (2012), "Flow Toxicity and Liquidity in a
High-Frequency World". Ideia: dividir o volume em "baldes" de tamanho igual
(relógio de volume, não de tempo). Em cada balde mede-se o desequilíbrio
|compra - venda| / volume. A média móvel desse desequilíbrio é a probabilidade
de haver negociação INFORMADA (gente grande com informação) do outro lado.

VPIN em percentil alto (>= 90%) costuma anteceder aumento de volatilidade e
viradas: o formador de mercado, sendo "atropelado", recua a liquidez.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .fluxo import fracao_compra


def calcular(intr: pd.DataFrame, buckets_por_dia: int, janela: int) -> pd.DataFrame:
    """Recebe barras intraday (com colunas volume e frac_compra) e devolve um
    DataFrame indexado pelo horário de fechamento de cada balde."""
    if intr.empty or len(intr) < janela * 2:
        return pd.DataFrame(columns=["vpin", "vpin_pct"])
    frac = intr["frac_compra"] if "frac_compra" in intr else fracao_compra(intr["close"].diff())
    vol = intr["volume"].to_numpy(float)
    vb_all = vol * frac.to_numpy(float)
    adv = intr["volume"].groupby(intr.index.date).sum().median()
    tam = adv / buckets_por_dia
    if not np.isfinite(tam) or tam <= 0:
        return pd.DataFrame(columns=["vpin", "vpin_pct"])

    fins, desequilibrios = [], []
    falta, comp, vend = tam, 0.0, 0.0
    idx = intr.index
    for i in range(len(vol)):
        v = vol[i]
        if v <= 0:
            continue
        pc = vb_all[i] / v  # fração compradora da barra
        while v > 0:
            pega = min(v, falta)
            comp += pega * pc
            vend += pega * (1 - pc)
            v -= pega
            falta -= pega
            if falta <= 1e-9:
                fins.append(idx[i])
                desequilibrios.append(abs(comp - vend) / tam)
                falta, comp, vend = tam, 0.0, 0.0
    out = pd.DataFrame({"desequilibrio": desequilibrios}, index=pd.DatetimeIndex(fins, name="fim_balde"))
    out = out[~out.index.duplicated(keep="last")]
    out["vpin"] = out["desequilibrio"].rolling(janela, min_periods=janela).mean()
    out = out.dropna(subset=["vpin"])
    # percentil EXPANDINDO (só usa o passado: pode entrar no modelo sem vazamento)
    vals = out["vpin"].to_numpy()
    out["vpin_pct"] = [np.mean(vals[: k + 1] <= vals[k]) for k in range(len(vals))]
    return out


def no_fechamento_diario(vp: pd.DataFrame) -> pd.DataFrame:
    """Último VPIN de cada pregão (para cruzar com os dados diários)."""
    if vp.empty:
        return pd.DataFrame(columns=["vpin", "vpin_pct"])
    d = vp.copy()
    d.index = pd.DatetimeIndex(d.index.tz_localize(None).normalize() if d.index.tz is not None else d.index.normalize())
    return d.groupby(level=0)[["vpin", "vpin_pct"]].last()
