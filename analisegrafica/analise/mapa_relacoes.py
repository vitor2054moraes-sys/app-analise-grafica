"""Mapa de relações (sessão 49) — puro: quais ativos da carteira andam juntos.

A relação é medida, não declarada: correlação de Pearson dos RETORNOS diários (nunca dos preços, que dão correlação
falsa), nos dias em que todos têm preço. Três saídas:
- a matriz, na ordem do agrupamento hierárquico (parecidos ficam lado a lado);
- os grupos: ativos cuja correlação média entre si é de pelo menos `CORTE_GRUPO`;
- a "espinha": a árvore geradora mínima de Mantegna (1999), que liga cada ativo ao mais parecido com N − 1 linhas.

Correlação muda com o tempo e não diz quem causa o quê. |r| abaixo de 2 ÷ √n não se separa de zero (`limiar_ruido`).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.cluster import hierarchy
from scipy.sparse.csgraph import minimum_spanning_tree
from scipy.spatial.distance import squareform

MIN_DIAS = 40
CORTE_GRUPO = 0.5
PERIODOS = {"3m": 63, "6m": 126, "1a": 252}


def calcular(fech: pd.DataFrame, periodo: str = "1a") -> dict:
    """`fech`: um fechamento diário por coluna (ativo)."""
    n = PERIODOS[periodo]
    fech = fech.sort_index()
    curtos = [t for t in fech.columns if fech[t].notna().sum() < MIN_DIAS + 1]
    usados = fech.drop(columns=curtos)
    r = usados.dropna().pct_change().iloc[1:].iloc[-n:]
    parados = [t for t in r.columns if not np.isfinite(r[t].std()) or r[t].std() == 0]    # preço que não se mexe
    r = r.drop(columns=parados)
    fora = curtos + parados
    if r.shape[1] < 2 or len(r) < MIN_DIAS:
        return {"ok": False, "fora": fora, "motivo": "poucos_ativos" if r.shape[1] < 2 else "poucos_dias", "dias": int(len(r))}
    corr = r.corr().clip(-1, 1)
    nomes = list(corr.columns)
    c = corr.to_numpy().copy()
    np.fill_diagonal(c, 1.0)
    dist = np.sqrt(np.clip(2 * (1 - c), 0, None))
    ligacao = hierarchy.linkage(squareform(1 - c, checks=False), method="average", optimal_ordering=True)
    ordem = [int(i) for i in hierarchy.leaves_list(ligacao)]
    marca = hierarchy.fcluster(ligacao, t=1 - CORTE_GRUPO, criterion="distance")
    # perto de zero (até 1e-8) o SciPy lê "sem ligação", e um par idêntico sumia: + 1 em todas não muda a árvore
    arvore = minimum_spanning_tree(np.where(np.eye(len(nomes)) > 0, 0, dist + 1)).tocoo()
    espinha = sorted(({"a": nomes[i], "b": nomes[j], "r": float(c[i, j])} for i, j in zip(arvore.row, arvore.col)),
                     key=lambda x: -x["r"])
    grupos: dict[int, list[str]] = {}
    for i in ordem:
        grupos.setdefault(int(marca[i]), []).append(nomes[i])
    pares = [(nomes[i], nomes[j], float(c[i, j])) for i in range(len(nomes)) for j in range(i + 1, len(nomes))]
    pares.sort(key=lambda x: x[2])
    return {
        "ok": True, "periodo": periodo, "dias": int(len(r)), "de": r.index[0].strftime("%Y-%m-%d"),
        "ate": r.index[-1].strftime("%Y-%m-%d"), "fora": fora, "ativos": [nomes[i] for i in ordem],
        "matriz": [[float(c[i, j]) for j in ordem] for i in ordem],
        "grupos": [g for g in grupos.values() if len(g) > 1], "sozinhos": [g[0] for g in grupos.values() if len(g) == 1],
        "espinha": espinha, "opostos": [{"a": a, "b": b, "r": v} for a, b, v in pares[:3]],
        "media": float(np.mean([v for _, _, v in pares])), "corte_grupo": CORTE_GRUPO,
        "limiar_ruido": float(2 / np.sqrt(len(r))),
    }
