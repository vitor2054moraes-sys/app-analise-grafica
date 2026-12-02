"""Dois ativos seguem uma tendência semelhante? (puro, sem I/O)

Compara RETORNOS, não preços: dois preços que sobem no período sempre "andam juntos" no gráfico
(correlação espúria de séries com tendência). A pergunta honesta é se eles sobem e caem nos MESMOS
períodos. Entregamos:

- correlação de Pearson dos retornos com IC 95% (transformação z de Fisher) e Spearman (robusta);
- beta (quanto o ativo anda para cada 1% do outro);
- % de períodos na mesma direção, contra o esperado se fossem independentes;
- correlação móvel (para ver se a relação é estável) e a mesma medida em cada metade do período;
- desempenho de cada um no período (força relativa) — tendência parecida no NÍVEL ≠ movimentos juntos.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

MIN_PONTOS = 20


def alinhar(a: pd.Series, b: pd.Series) -> pd.DataFrame:
    """Só os instantes em que os dois têm preço (ex.: ação × cripto perde os fins de semana)."""
    df = pd.concat({"a": a.astype(float), "b": b.astype(float)}, axis=1, join="inner").dropna()
    df = df[(df["a"] > 0) & (df["b"] > 0)]
    return df[~df.index.duplicated(keep="last")].sort_index()


def _faixa(r: float) -> str:
    x = abs(r)
    sinal = "" if r >= 0 else " (em sentido contrário)"
    if x >= 0.7:
        return "forte" + sinal
    if x >= 0.4:
        return "moderada" + sinal
    if x >= 0.2:
        return "fraca" + sinal
    return "sem relação"


def _ic_pearson(r: float, n: int) -> tuple[float, float]:
    if n <= 3 or abs(r) >= 1:
        return (r, r)
    z, se = math.atanh(r), 1 / math.sqrt(n - 3)
    return (math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se))


def analisar(a: pd.Series, b: pd.Series, janela: int = 20) -> dict:
    """`a` = ativo principal, `b` = o de comparação (fechamentos indexados por tempo)."""
    df = alinhar(a, b)
    ret = np.log(df).diff().dropna()
    n = len(ret)
    if n < MIN_PONTOS:
        return {"disponivel": False, "n": n,
                "motivo": f"só {n} períodos em comum — poucos para comparar (mínimo {MIN_PONTOS})"}
    ra, rb = ret["a"], ret["b"]
    pearson = float(ra.corr(rb))
    spearman = float(stats.spearmanr(ra, rb).statistic)
    p = float(stats.pearsonr(ra, rb).pvalue)
    ic = _ic_pearson(pearson, n)
    var_b = float(rb.var())
    beta = float(ra.cov(rb) / var_b) if var_b > 0 else None
    sa, sb = np.sign(ra), np.sign(rb)
    mesma = float(((sa == sb) & (sa != 0)).mean())
    pa, pb = float((sa > 0).mean()), float((sb > 0).mean())
    qa, qb = float((sa < 0).mean()), float((sb < 0).mean())
    esperado = pa * pb + qa * qb  # se fossem independentes
    meio = n // 2
    metades = [float(ret["a"].iloc[:meio].corr(ret["b"].iloc[:meio])),
               float(ret["a"].iloc[meio:].corr(ret["b"].iloc[meio:]))]
    estavel = all(np.sign(m) == np.sign(pearson) and abs(m) >= 0.2 for m in metades) if abs(pearson) >= 0.2 else True
    movel = ra.rolling(janela, min_periods=janela).corr(rb).dropna()
    total_a = float(df["a"].iloc[-1] / df["a"].iloc[0] - 1)
    total_b = float(df["b"].iloc[-1] / df["b"].iloc[0] - 1)
    faixa = _faixa(pearson)
    br = lambda x: f"{x:.2f}".replace(".", ",")  # noqa: E731 — vírgula decimal, como no resto da tela
    if p >= 0.05 or faixa == "sem relação":
        leitura = (f"Os movimentos não andam juntos de forma clara (correlação {br(pearson)}). "
                   "Se os dois subiram no período, foi coincidência de tendência, não movimento conjunto.")
    else:
        leitura = (f"Correlação {faixa} dos retornos ({br(pearson)}; IC 95% {br(ic[0])} a {br(ic[1])}): "
                   f"na mesma direção em {mesma:.0%} dos períodos (o acaso daria {esperado:.0%}).")
        if not estavel:
            leitura += " Atenção: a relação muda entre a 1ª e a 2ª metade do período."
    return {
        "disponivel": True, "n": n, "pearson": pearson, "pearson_ic95": list(ic), "p_valor": p,
        "spearman": spearman, "beta": beta, "mesma_direcao": mesma, "mesma_direcao_acaso": esperado,
        "metades": metades, "estavel": bool(estavel), "faixa": faixa, "leitura": leitura,
        "retorno_a": total_a, "retorno_b": total_b, "janela_movel": janela,
        "movel": [{"data": i.isoformat(), "valor": float(v)} for i, v in movel.items()],
    }
