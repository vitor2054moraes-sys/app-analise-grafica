"""Gestão de risco da operação (sessão 21) — puro, sem I/O.

Pedido do usuário: reformas para deixar o app "mais equipado com ferramentas de traders … dicas de gerência de risco para
o usuário". A calculadora (capital, risco por operação, tamanho da posição) roda NO NAVEGADOR — o capital do usuário não
vem para o servidor. Aqui sai só o que depende do histórico do ativo, medido nele mesmo (frequência real, não fórmula):

- **Toque do stop**: em quantos dias do histórico o preço andou contra a posição pelo menos k ATR(14) em 1, 5 e 20
  pregões (entrada no fechamento; mínima/máxima dos pregões seguintes). É o "ruído" que um stop de k ATR enfrenta.
- **Alvo × stop numa entrada qualquer** (a taxa-base de qualquer setup): stop a k ATR e alvo a R × k ATR; o que veio
  primeiro em até HORIZONTE pregões. Se os dois no mesmo pregão, conta o STOP (conservador: sem dado intradiário não dá
  para saber a ordem). Expectativa em R = p(alvo)·R − p(stop) + (sem desfecho: o resultado no fim, em R).
- **Gaps**: abertura além do fechamento anterior, em ATRs — em quantos pregões um gap pulou um stop de k ATR (o stop
  sai a preço pior que o planejado).
- **Liquidez**: dinheiro negociado por dia (mediana de 20 pregões) para medir a posição contra ele.

Os casos se sobrepõem (um por dia): servem para frequência, não para teste de significância — e a tela diz isso.
Descreve; não diz o que fazer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from .indicadores import atr as atr_wilder
from .liquidez import financeiro

STOPS_ATR = (0.5, 1.0, 1.5, 2.0, 3.0)
ALVOS_R = (1.0, 1.5, 2.0, 3.0)
DIAS_TOQUE = (1, 5, 20)
HORIZONTE = 20
N_ATR = 14


def _k(x: float) -> str:
    """Chave igual à do navegador: 1 → "1", 1.5 → "1.5" (String(1) no JavaScript é "1", não "1.0")."""
    return f"{x:g}"


def _janelas(x: np.ndarray, h: int) -> np.ndarray:
    """Linha t = x[t+1 … t+h] (NaN onde o histórico acaba)."""
    pad = np.r_[x, np.full(h, np.nan)]
    return sliding_window_view(pad[1:], h)[: len(x)]


def toque_do_stop(c: np.ndarray, h: np.ndarray, l: np.ndarray, a: np.ndarray, lado: str,
                  stops=STOPS_ATR, dias=DIAS_TOQUE) -> dict:
    """{k: {n_dias: fração dos dias em que o preço andou ≥ k ATR contra a posição em n pregões}}."""
    out = {}
    for n in dias:
        hi, lo = _janelas(h, n), _janelas(l, n)
        completo = np.isfinite(hi).all(axis=1) & np.isfinite(a)
        with np.errstate(invalid="ignore"):
            contra = (c[:, None] - lo).max(axis=1) if lado == "compra" else (hi - c[:, None]).max(axis=1)
        for k in stops:
            toca = contra[completo] >= k * a[completo]
            out.setdefault(_k(k), {})[str(n)] = float(toca.mean()) if toca.size else None
    out["_n"] = int(np.isfinite(a).sum())
    return out


def alvo_e_stop(c: np.ndarray, h: np.ndarray, l: np.ndarray, a: np.ndarray, lado: str, k: float, r: float,
                horizonte: int = HORIZONTE, o: np.ndarray | None = None) -> dict:
    """Entrada em todo fechamento: alvo a r·k ATR, stop a k ATR; o que veio primeiro em até `horizonte` pregões.
    Com `o` (aberturas): se o pregão do stop ABRE além dele (gap), a saída é na abertura — perde mais que 1 R, como no
    backtest dos setups (sessão 22, revisão ECC: antes todo stop contava −1 R, otimista justo nos ativos com gap)."""
    sinal = 1.0 if lado == "compra" else -1.0
    hi, lo, cf = _janelas(h, horizonte), _janelas(l, horizonte), _janelas(c, horizonte)
    ab = _janelas(o, horizonte) if o is not None else None
    ok = np.isfinite(hi).all(axis=1) & np.isfinite(a) & (a > 0)
    hi, lo, cf, c0, a0 = hi[ok], lo[ok], cf[ok], c[ok], a[ok]
    ab = ab[ok] if ab is not None else None
    if not len(c0):
        return {"n": 0}
    dist = k * a0
    if lado == "compra":
        bate_stop, bate_alvo = lo <= (c0 - dist)[:, None], hi >= (c0 + r * dist)[:, None]
    else:
        bate_stop, bate_alvo = hi >= (c0 + dist)[:, None], lo <= (c0 - r * dist)[:, None]
    i_stop = np.where(bate_stop.any(axis=1), bate_stop.argmax(axis=1), horizonte)
    i_alvo = np.where(bate_alvo.any(axis=1), bate_alvo.argmax(axis=1), horizonte)
    stop = (i_stop <= i_alvo) & (i_stop < horizonte)              # mesmo pregão → conta o stop
    alvo = (i_alvo < i_stop)
    nada = ~(stop | alvo)
    fim_r = sinal * (cf[:, -1] - c0) / dist                         # sem desfecho: resultado no fim, em R
    perda = np.full(len(c0), -1.0)
    gap = np.zeros(len(c0), dtype=bool)
    if ab is not None:
        abre = ab[np.arange(len(c0)), np.minimum(i_stop, horizonte - 1)]
        gap = stop & np.isfinite(abre) & ((abre <= c0 - dist) if lado == "compra" else (abre >= c0 + dist))
        perda = np.where(gap, sinal * (abre - c0) / dist, -1.0)
    resultado = np.where(alvo, r, np.where(stop, perda, np.clip(fim_r, -1.0, r)))
    return {"n": int(len(c0)), "alvo": float(alvo.mean()), "stop": float(stop.mean()), "nenhum": float(nada.mean()),
            "expectativa_r": float(resultado.mean()), "stop_com_gap": float(gap.mean()),
            "pior_r": float(resultado.min()),
            "pregoes_mediana": float(np.median(np.minimum(i_stop, i_alvo)[~nada] + 1)) if (~nada).any() else None}


def gaps(o: np.ndarray, c: np.ndarray, a: np.ndarray, stops=STOPS_ATR) -> dict:
    """Gaps de abertura em ATRs (do pregão anterior): percentis e em quantos pregões pularam um stop de k ATR, por lado."""
    a_ant, c_ant = a[:-1], c[:-1]
    ok = np.isfinite(a_ant) & (a_ant > 0) & np.isfinite(o[1:])
    g = (o[1:][ok] - c_ant[ok]) / a_ant[ok]
    if not len(g):
        return {"n": 0}
    return {"n": int(len(g)), "p50": float(np.percentile(np.abs(g), 50)), "p90": float(np.percentile(np.abs(g), 90)),
            "p99": float(np.percentile(np.abs(g), 99)), "maior_baixa": float(g.min()), "maior_alta": float(g.max()),
            "pulou_stop": {_k(k): {"compra": float((g <= -k).mean()), "venda": float((g >= k).mean())} for k in stops}}


def medir(df: pd.DataFrame, volume_em_dolar: bool) -> dict:
    """Tudo o que a calculadora precisa do histórico (pregões FECHADOS)."""
    o, h, l, c = (df[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    a = atr_wilder(h, l, c, N_ATR)
    fin = financeiro(df, volume_em_dolar).to_numpy(float)
    ret = np.diff(np.log(c))
    ret = ret[np.isfinite(ret)]
    lados = {}
    for lado in ("compra", "venda"):
        lados[lado] = {"toque": toque_do_stop(c, h, l, a, lado),
                       "alvos": {_k(k): {_k(r): alvo_e_stop(c, h, l, a, lado, k, r, o=o) for r in ALVOS_R} for k in STOPS_ATR}}
    return {"preco": float(c[-1]), "atr": float(a[-1]), "atr_pct": float(a[-1] / c[-1]),
            "vol_diaria": float(ret[-252:].std()) if len(ret) >= 20 else None,
            "volume_dia_mediana": float(np.median(fin[-20:])) if len(fin) >= 20 else None,
            "gaps": gaps(o, c, a), "lados": lados, "pregoes": int(len(c)),
            "stops_atr": list(STOPS_ATR), "alvos_r": list(ALVOS_R), "dias_toque": list(DIAS_TOQUE), "horizonte": HORIZONTE}
