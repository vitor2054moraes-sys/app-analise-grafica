"""Universo de calibração: junta vários papéis para a estatística ter poder.

Um papel sozinho tem ~1.000 pregões rotulados com janelas que se sobrepõem
(amostra efetiva pequena) — qualquer modelo treinado só nele tende a
super-ajustar. Juntando ~20 papéis (B3 + EUA) temos ~25 mil observações, e as
taxas de acerto dos sinais ganham intervalos de confiança estreitos.

Resultado da sessão 1 (nov/2026, 22 papéis x 5 anos, alvo 1,5 ATR/10 pregões):
os sinais de exaustão diários isolados NÃO superam a taxa-base de forma
relevante (AUC ~0,50). Ver bilhetes/sessoes/.
"""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from .. import cache
from ..dados import precos
from . import exaustao, fluxo, movimento

ATRIBUTOS_BASE = ["extensao", "fluxo_5d", "fluxo_20d", "cmf", "ret_20d", "ifr", "vol_z", "dias_tendencia",
                  "s_divergencia", "s_absorcao", "s_climax", "s_sem_fluxo"]


def _um(ticker: str, anos: int, horizonte: int, atrs: float, atrs_mov: float):
    d = fluxo.metricas_diarias(precos.diario(ticker, anos))
    d["vpin_pct"] = np.nan
    s, _ = exaustao.sinais(d)
    x = exaustao.atributos(d, s)[ATRIBUTOS_BASE]
    y = exaustao.alvo_reversao(d, horizonte, atrs)
    xm = movimento.atributos(d, s)
    ym = movimento.alvo(d, horizonte, atrs_mov)
    return x, y, s, xm, ym


def _painel(x: pd.DataFrame, y: pd.Series, ticker: str) -> pd.DataFrame:
    df = x.copy()
    df["y"] = y
    df["data"] = x.index
    df["ticker"] = ticker
    return df.reset_index(drop=True)


def montar(tickers: list[str], anos: int, horizonte: int, atrs: float, atrs_mov: float = 3.0) -> dict:
    """P  = painel do alvo de REVERSÃO (direção)
    Pm = painel do alvo de MOVIMENTO FORTE (qualquer direção)"""
    # MD5 só como NOME de arquivo de cache (não é uso de segurança)
    chave = hashlib.md5(f"v2{sorted(tickers)}{anos}{horizonte}{atrs}{atrs_mov}{pd.Timestamp.today():%Y%m%d}".encode(),  # nosemgrep: insecure-hash-algorithm-md5
                        usedforsecurity=False).hexdigest()[:10]

    def construir():
        rev, mov, sinais, falhas = [], [], {}, []
        for t in tickers:
            try:
                x, y, s, xm, ym = _um(t, anos, horizonte, atrs, atrs_mov)
            except Exception as e:  # noqa: BLE001
                falhas.append(f"{t}: {e}")
                continue
            rev.append(_painel(x, y, t))
            mov.append(_painel(xm, ym, t))
            sinais[t] = (s, y)
        P = pd.concat(rev, ignore_index=True) if rev else pd.DataFrame()
        Pm = pd.concat(mov, ignore_index=True) if mov else pd.DataFrame()
        return {"P": P, "Pm": Pm, "sinais": sinais, "falhas": falhas, "tickers": list(sinais)}

    return cache.memo(f"universo_{chave}", 12, construir)
