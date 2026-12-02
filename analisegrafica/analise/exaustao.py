"""Sinais de EXAUSTÃO: onde a força da tendência começa a acabar.

Todos os sinais são datados no dia em que ficariam CONHECIDOS (sem olhar o
futuro), para que a estatística histórica seja honesta.

1. Divergência preço x fluxo
   Topo mais alto no preço, mas CMF menor ou delta acumulado menor (entre os
   dois topos o saldo foi vendedor) -> compradores grandes saindo na alta.
   Espelho para fundos. Pivô de k barras é confirmado k barras depois.
2. Absorção (esforço x resultado, Wyckoff)
   Volume muito acima do normal (z >= 1,5) com amplitude pequena (<= 0,8 ATR)
   perto da máxima/mínima de 20 dias: um lado grande está segurando o outro.
3. Clímax
   Volume extremo (z >= 2) com preço esticado (>= 2 ATR da média de 20) e
   fechamento CONTRA a tendência (pavio): compra/venda de clímax.
4. Movimento sem fluxo
   Preço renovando máxima (ou mínima) de 20 dias, mas o saldo de 5 dias do
   fluxo é do lado oposto.
5. VPIN alto (percentil >= 90%): fluxo tóxico/informado, ver vpin.py.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NOMES = {
    "s_divergencia": "Divergência preço × fluxo",
    "s_absorcao": "Absorção (esforço sem resultado)",
    "s_climax": "Clímax de volume",
    "s_sem_fluxo": "Movimento sem fluxo",
    "s_vpin": "VPIN alto (fluxo informado)",
}


def _pivos(serie: pd.Series, k: int, maximo: bool) -> np.ndarray:
    janela = serie.rolling(2 * k + 1, center=True)
    ref = janela.max() if maximo else janela.min()
    return np.where((serie == ref) & ref.notna())[0]


def divergencias(d: pd.DataFrame, k: int = 5, dist_max: int = 40) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    n = len(d)
    baixista = np.zeros(n, bool)
    altista = np.zeros(n, bool)
    registros = []
    alto, baixo = d["high"].to_numpy(), d["low"].to_numpy()
    cmf, dac = d["cmf"].to_numpy(), d["delta_acum"].to_numpy()

    for pivos, eh_topo in ((_pivos(d["high"], k, True), True), (_pivos(d["low"], k, False), False)):
        for a, b in zip(pivos[:-1], pivos[1:]):
            if not (k <= b - a <= dist_max) or b + k >= n:
                continue
            if eh_topo and alto[b] > alto[a]:
                por_cmf, por_delta = cmf[b] < cmf[a], dac[b] < dac[a]
            elif not eh_topo and baixo[b] < baixo[a]:
                por_cmf, por_delta = cmf[b] > cmf[a], dac[b] > dac[a]
            else:
                continue
            if not (por_cmf or por_delta):
                continue
            conf = b + k
            (baixista if eh_topo else altista)[conf] = True
            registros.append(
                {
                    "confirmada_em": d.index[conf],
                    "tipo": "Baixista (exaustão da alta)" if eh_topo else "Altista (exaustão da baixa)",
                    "pivo_1": d.index[a],
                    "pivo_2": d.index[b],
                    "preco_1": float(alto[a] if eh_topo else baixo[a]),
                    "preco_2": float(alto[b] if eh_topo else baixo[b]),
                    "por_cmf": bool(por_cmf),
                    "por_delta": bool(por_delta),
                    "forca": int(por_cmf) + int(por_delta),
                }
            )
    reg = pd.DataFrame(registros)
    if len(reg):
        reg = reg.sort_values("confirmada_em", ascending=False).reset_index(drop=True)
    return pd.Series(baixista, index=d.index), pd.Series(altista, index=d.index), reg


def sinais(d: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Acrescenta colunas de sinal (brutas e relativas à tendência)."""
    s = pd.DataFrame(index=d.index)
    sobe, desce = d["direcao"] == 1, d["direcao"] == -1
    perto_max = d["close"] >= d["max20"] - 1.0 * d["atr"]
    perto_min = d["close"] <= d["min20"] + 1.0 * d["atr"]
    vol_z = d["vol_z"].fillna(0)

    div_b, div_a, tabela_div = divergencias(d)
    s["div_baixista"], s["div_altista"] = div_b, div_a
    s["absorcao_topo"] = sobe & (vol_z >= 1.5) & (d["amplitude_atr"] <= 0.8) & perto_max
    s["absorcao_fundo"] = desce & (vol_z >= 1.5) & (d["amplitude_atr"] <= 0.8) & perto_min
    s["climax_compra"] = sobe & (vol_z >= 2.0) & (d["extensao_atr"] >= 2) & (d["clv"] <= -0.2)
    s["climax_venda"] = desce & (vol_z >= 2.0) & (d["extensao_atr"] <= -2) & (d["clv"] >= 0.2)
    s["alta_sem_fluxo"] = sobe & (d["close"] >= d["max20"] - 0.5 * d["atr"]) & (d["fluxo_5d"] < -0.05)
    s["baixa_sem_fluxo"] = desce & (d["close"] <= d["min20"] + 0.5 * d["atr"]) & (d["fluxo_5d"] > 0.05)
    s["vpin_alto"] = d.get("vpin_pct", pd.Series(np.nan, index=d.index)).fillna(0) >= 0.9

    # relativos à tendência atual: "exaustão CONTRA a tendência"
    s["s_divergencia"] = (sobe & s["div_baixista"]) | (desce & s["div_altista"])
    s["s_absorcao"] = s["absorcao_topo"] | s["absorcao_fundo"]
    s["s_climax"] = s["climax_compra"] | s["climax_venda"]
    s["s_sem_fluxo"] = s["alta_sem_fluxo"] | s["baixa_sem_fluxo"]
    s["s_vpin"] = s["vpin_alto"]
    return s.fillna(False).astype(bool), tabela_div


def recentes(s: pd.DataFrame, dias: int = 5) -> pd.DataFrame:
    """Sinal ativo se ocorreu nos últimos `dias` pregões."""
    cols = list(NOMES)
    return s[cols].astype(float).rolling(dias, min_periods=1).max()


def alvo_reversao(d: pd.DataFrame, horizonte: int, atrs: float) -> pd.Series:
    """1 se, em `horizonte` pregões, o preço andou >= `atrs` ATR CONTRA a tendência."""
    fut = d["close"].shift(-horizonte) - d["close"]
    alvo = ((fut * d["direcao"]) <= -atrs * d["atr"]).astype(float)
    alvo[fut.isna() | d["atr"].isna()] = np.nan
    return alvo


def atributos(d: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    """Variáveis do modelo, todas "relativas à tendência" (x direção), para que
    um único modelo sirva para topos e fundos."""
    dire = d["direcao"]
    vol_diaria = d["atr"] / d["close"]
    x = pd.DataFrame(index=d.index)
    x["extensao"] = (d["extensao_atr"] * dire).clip(-6, 6)
    x["cmf"] = d["cmf"] * dire
    x["fluxo_5d"] = (d["fluxo_5d"] * dire).clip(-1.5, 1.5)
    x["fluxo_20d"] = (d["fluxo_20d"] * dire).clip(-1.5, 1.5)
    x["vol_z"] = d["vol_z"].clip(-4, 6)
    x["ifr"] = (d["ifr"] - 50) / 50 * dire
    x["dias_tendencia"] = np.log1p(d["dias_tendencia"])
    x["ret_20d"] = (d["close"].pct_change(20) * dire / (vol_diaria * np.sqrt(20))).clip(-6, 6)
    rec = recentes(s)
    for c in NOMES:
        x[c] = rec[c]
    if "vpin_pct" in d and d["vpin_pct"].notna().sum() > 100:
        x["vpin_pct"] = d["vpin_pct"]
    else:
        x = x.drop(columns=["s_vpin"])
    return x


def placar(s: pd.DataFrame, dias: int = 5) -> pd.Series:
    """Quantos dos 5 tipos de sinal estão ativos (0-5)."""
    return recentes(s, dias)[list(NOMES)].sum(axis=1)
