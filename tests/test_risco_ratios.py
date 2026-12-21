"""Sessão 43 — razões de risco extras (Omega, Ulcer Index, Information Ratio).

Inspiradas em terminais de análise mais amplos (ideia do FinceptTerminal; cálculo
próprio). Testes offline e determinísticos: séries sintéticas, sem rede.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analisegrafica.analise import risco


def _serie(n: int = 500, seed: int = 1, drift: float = 0.0005, vol: float = 0.01,
           fim: str = "2025-06-30") -> pd.Series:
    idx = pd.bdate_range(end=fim, periods=n)
    r = np.random.default_rng(seed).normal(drift, vol, n)
    return pd.Series(100 * np.exp(np.cumsum(r)), index=idx)


def test_razoes_extras_presentes_e_coerentes():
    fech = _serie(seed=1, drift=0.0006)
    ref = _serie(seed=2, drift=0.0003)
    m = risco.metricas(fech, ref, 0.02, 252, "1a")
    assert m["disponivel"] and not m["amostra_pequena"]
    for k in ("omega", "ulcer", "information_ratio"):
        assert k in m and m[k] is not None
    assert m["omega"] > 0            # há ganhos e perdas: razão positiva
    assert m["ulcer"] >= 0           # RMS do drawdown (fração) nunca é negativo


def test_omega_sem_perdas_fica_vazio_e_sem_referencia_sem_ir():
    idx = pd.bdate_range(end="2025-06-30", periods=60)
    fech = pd.Series(100 * (1.001 ** np.arange(60)), index=idx)   # sobe todo pregão
    m = risco.metricas(fech, None, 0.0, 252, "1a")
    assert not m["amostra_pequena"]
    assert m["omega"] is None                 # nenhuma perda → razão indefinida
    assert m["ulcer"] == 0.0                  # sem drawdown
    assert m["information_ratio"] is None     # sem referência não há IR


def test_amostra_pequena_zera_razoes_extras():
    fech = _serie(n=400)
    m = risco.metricas(fech, None, 0.0, 252, "1s")   # 1 semana → menos de 20 retornos
    assert m["amostra_pequena"]
    for k in ("omega", "ulcer", "information_ratio"):
        assert k in m and m[k] is None
