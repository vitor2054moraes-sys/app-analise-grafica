"""Movimento FORTE (qualquer direção): onde o fluxo mostrou vantagem.

Sessão 02 (15/11/2026), universo de 25 ações dos EUA x 5 anos (28.325 pregões):
  alvo = excursão máxima >= 3 ATR nos próximos 10 pregões (taxa-base 35%)
  AUC fora da amostra: só volatilidade de preço 0,55 · volatilidade + fluxo 0,55–0,56
  O fluxo melhorou a previsão em 5 de 5 blocos de tempo com modelo não linear
  (GBM) e em 3 de 5 com o logístico usado no relatório (+0,008 de AUC).
Vantagem pequena — vem sobretudo da volatilidade de preço — e coerente com a literatura do VPIN:
fluxo informado antecipa MOVIMENTO/volatilidade, não a direção.
Já a direção (reversão) não teve vantagem nenhuma (AUC 0,51).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import exaustao

ATRIBUTOS_MOV = ["atr_rel", "ret_abs_5d", "ret_abs_20d", "ext_abs", "amp_rel",
                 "fluxo5_abs", "fluxo20_abs", "cmf_abs", "vol_z", "vol_z_5d",
                 "s_divergencia", "s_absorcao", "s_climax", "s_sem_fluxo"]


def atributos(d: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    """Tudo conhecido no fechamento do dia t (sem olhar o futuro)."""
    vol_dia = d["atr"] / d["close"]
    x = pd.DataFrame(index=d.index)
    x["atr_rel"] = np.log(d["atr"] / d["atr"].rolling(100).mean())
    x["ret_abs_5d"] = d["ret"].abs().rolling(5).mean() / vol_dia
    x["ret_abs_20d"] = d["ret"].abs().rolling(20).mean() / vol_dia
    x["ext_abs"] = d["extensao_atr"].abs().clip(0, 8)
    x["amp_rel"] = ((d["high"] - d["low"]) / d["atr"]).rolling(5).mean()
    x["fluxo5_abs"] = d["fluxo_5d"].abs().clip(0, 2)
    x["fluxo20_abs"] = d["fluxo_20d"].abs().clip(0, 2)
    x["cmf_abs"] = d["cmf"].abs()
    x["vol_z"] = d["vol_z"].clip(-4, 6)
    x["vol_z_5d"] = d["vol_z"].rolling(5).mean().clip(-4, 6)
    rec = exaustao.recentes(s)
    for c in ("s_divergencia", "s_absorcao", "s_climax", "s_sem_fluxo"):
        x[c] = rec[c]
    return x[ATRIBUTOS_MOV]


def alvo(d: pd.DataFrame, horizonte: int, atrs: float) -> pd.Series:
    """1 se, nos próximos `horizonte` pregões, a máxima subir OU a mínima cair
    >= `atrs` ATR a partir do fechamento de hoje."""
    alto = d["high"].rolling(horizonte).max().shift(-horizonte)
    baixo = d["low"].rolling(horizonte).min().shift(-horizonte)
    exc = np.maximum(alto - d["close"], d["close"] - baixo) / d["atr"]
    y = (exc >= atrs).astype(float)
    y[alto.isna() | d["atr"].isna()] = np.nan
    return y
