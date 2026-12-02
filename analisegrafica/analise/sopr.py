"""SOPR do Bitcoin: a leitura de hoje e o que aconteceu DEPOIS de cada cruzamento do nível 1. (puro)

Leitura (didática, não sinal): SOPR > 1 = quem moveu moedas vendeu no lucro; < 1 = no prejuízo.
Em mercados de alta, o 1 costuma segurar (quem comprou não quer vender no prejuízo); em baixa, costuma
travar as altas. STH-SOPR < 1 = compradores recentes vendendo no prejuízo (capitulação de curto prazo).

Sinais (na média de 7 dias, datados no dia em que o cruzamento fica conhecido — sem olhar o futuro):
SOPR caiu abaixo de 1 / voltou acima de 1; STH-SOPR caiu abaixo de 1 / voltou acima de 1.
Estudo: o mesmo critério do RSI e dos setups — retorno do BTC em 30 e 90 dias depois do sinal contra
um dia QUALQUER do mesmo período, sem sobreposição, teste binomial, Benjamini-Hochberg, metades e custo.
Com ~4 anos de dados, quase tudo dá "poucos casos" — e é isso que a tela mostra.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .backtest import benjamini_hochberg
from .probabilidade import wilson
from .rsi import MIN_POR_METADE, motivo_veredito, sem_sobreposicao

SINAIS = {
    "sopr_abaixo": ("SOPR (7 dias) caiu abaixo de 1", "sopr", "abaixo", "baixa"),
    "sopr_acima": ("SOPR (7 dias) voltou acima de 1", "sopr", "acima", "alta"),
    "sth_abaixo": ("STH-SOPR (7 dias) caiu abaixo de 1 — capitulação de curto prazo", "sth", "abaixo", "alta"),
    "sth_acima": ("STH-SOPR (7 dias) voltou acima de 1", "sth", "acima", "alta"),
}


def cruzamentos(s7: pd.Series, nivel: float = 1.0) -> pd.DataFrame:
    a, b = s7.shift(1), s7
    abaixo = (a >= nivel) & (b < nivel)
    acima = (a < nivel) & (b >= nivel)
    out = [{"data": i, "tipo": "abaixo"} for i in s7.index[abaixo.to_numpy()]] + \
          [{"data": i, "tipo": "acima"} for i in s7.index[acima.to_numpy()]]
    return pd.DataFrame(out, columns=["data", "tipo"]).sort_values("data").reset_index(drop=True)


def leitura(nome: str, s: pd.Series, janela: int = 7) -> dict | None:
    s = s.dropna()
    if s.empty:
        return None
    m = s.rolling(janela, min_periods=janela).mean().dropna()
    if m.empty:
        return None
    cruz = cruzamentos(m)
    ultimo = cruz.iloc[-1] if len(cruz) else None
    lado = "acima" if m.iloc[-1] >= 1 else "abaixo"
    return {"serie": nome, "valor": float(s.iloc[-1]), "media7": float(m.iloc[-1]), "lado": lado, "data": s.index[-1].isoformat(),
            "ultimo_cruzamento": ({"data": ultimo["data"].isoformat(), "tipo": ultimo["tipo"]} if ultimo is not None else None),
            "dias_do_lado": int((m.index[-1] - ultimo["data"]).days) if ultimo is not None else None}


def estudo(preco: pd.Series, medias: dict[str, pd.Series], horizontes=(30, 90), custo: float = 0.003) -> dict:
    """Retorno do BTC h dias depois de cada sinal × um dia qualquer da MESMA janela de dados."""
    ini = medias["sopr"].dropna().index[0]
    p = preco[preco.index >= ini].astype(float)
    c, idx, n_total = p.to_numpy(), p.index, len(p)
    meio = n_total // 2
    posicoes = {}
    for chave, (_, serie, tipo, _) in SINAIS.items():
        cz = cruzamentos(medias[serie].dropna())
        datas = cz.loc[cz["tipo"] == tipo, "data"]
        posicoes[chave] = np.array(sorted({int(idx.searchsorted(d)) for d in datas if d >= idx[0] and idx.searchsorted(d) < n_total}), dtype=int)
    base, linhas, pvals = {}, [], {}
    for h in horizontes:
        fwd = np.full(n_total, np.nan)
        if n_total > h:
            fwd[:-h] = c[h:] / c[:-h] - 1
        ok = np.isfinite(fwd)
        tb = fwd[ok]
        p_base, m_base = (float((tb > 0).mean()), float(tb.mean())) if len(tb) else (float("nan"), float("nan"))
        base[str(h)] = {"p_sobe": p_base, "media": m_base, "n": int(len(tb))}
        metades_base = [fwd[:meio][ok[:meio]], fwd[meio:][ok[meio:]]]
        for chave, (nome, _, _, direcao) in SINAIS.items():
            pos = [i for i in sem_sobreposicao(posicoes[chave], h) if ok[i]]
            rets = fwd[pos]
            n, k = len(rets), int((rets > 0).sum())
            pr, lo, hi = wilson(k, n)
            media = float(rets.mean()) if n else float("nan")
            excesso = media - m_base if n else float("nan")
            p_dir = float(stats.binomtest(k, n, p_base).pvalue) if n and 0 < p_base < 1 else float("nan")
            metades = []
            for sel, b in ((np.array(pos) < meio, metades_base[0]), (np.array(pos) >= meio, metades_base[1])):
                rs = rets[sel] if n else np.array([])
                metades.append(float(rs.mean() - b.mean()) if len(rs) >= MIN_POR_METADE and len(b) else None)
            estavel = None not in metades and np.sign(metades[0]) == np.sign(metades[1]) != 0
            sentido = 1.0 if direcao == "alta" else -1.0
            ganho = float((sentido * rets - custo).mean()) if n else float("nan")
            if np.isfinite(p_dir):
                pvals[f"{chave}|{h}"] = p_dir
            linhas.append({"sinal": chave, "nome": nome, "direcao_esperada": direcao, "horizonte": h, "n": n, "p_sobe": pr,
                           "ic": [lo, hi], "media": media, "excesso": excesso, "p_valor": p_dir, "estavel": bool(estavel),
                           "metades": metades, "ganho_liquido": ganho, "_a_favor": bool(n and np.sign(excesso) == sentido)})
    q = benjamini_hochberg(pvals)
    for ln in linhas:
        ln["q"] = q.get(f"{ln['sinal']}|{ln['horizonte']}", float("nan"))
        ln["veredito"], ln["motivo"] = motivo_veredito(ln["n"], ln["q"], ln["estavel"], ln["ganho_liquido"], ln.pop("_a_favor"))
    return {"base": base, "sinais": linhas, "custo": custo, "testes": len(pvals), "inicio": idx[0].isoformat() if n_total else None}


def analisar(preco: pd.Series, sopr: pd.Series, sth: pd.Series | None = None, lth: pd.Series | None = None,
             horizontes=(30, 90), custo: float = 0.003) -> dict:
    series = {"sopr": sopr, "sth": sth, "lth": lth}
    medias = {k: s.rolling(7, min_periods=7).mean() for k, s in series.items() if s is not None and len(s)}
    medias.setdefault("sth", pd.Series(dtype=float))
    leituras = [x for x in (leitura(k, s) for k, s in series.items() if s is not None) if x]
    tem_sopr = "sopr" in medias and len(medias["sopr"].dropna()) > 0
    return {"leituras": leituras, "estudo": estudo(preco, medias, horizontes, custo) if tem_sopr else None}
