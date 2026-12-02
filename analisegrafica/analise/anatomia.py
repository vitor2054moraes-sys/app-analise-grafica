"""Anatomia do ativo: sazonalidade por mês do ano e por dia da semana, contra o acaso.

Para cada mês (ou dia da semana) compara o retorno daquele grupo com o de TODOS os
outros (teste t de Welch, bilateral), corrige pelos 12 meses (ou 5–7 dias) testados
juntos (Benjamini-Hochberg) e exige o mesmo sinal nas duas metades do histórico. Com
10 anos há só ~10 observações por mês: o normal é "nenhum mês se destaca" — e é isso
que a tela diz, sem inventar padrão.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .backtest import FDR_MAX, benjamini_hochberg

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def _grupos(ret: pd.Series, chave: pd.Index, rotulos: list[str], minimo: int) -> dict:
    datas = ret.index
    meio = datas[0] + (datas[-1] - datas[0]) / 2
    pvals, linhas = {}, []
    for g in sorted(set(chave)):
        dentro = ret[chave == g]
        fora = ret[chave != g]
        if len(dentro) < minimo:
            continue
        p = float(stats.ttest_ind(dentro, fora, equal_var=False).pvalue) if dentro.std() > 0 else 1.0
        d1 = dentro[dentro.index < meio].mean() - fora[fora.index < meio].mean()
        d2 = dentro[dentro.index >= meio].mean() - fora[fora.index >= meio].mean()
        pvals[g] = p if np.isfinite(p) else 1.0
        linhas.append({"grupo": int(g), "rotulo": rotulos[int(g)], "n": int(len(dentro)),
                       "media": float(dentro.mean()), "mediana": float(dentro.median()),
                       "positivos": float((dentro > 0).mean()), "diferenca": float(dentro.mean() - fora.mean()),
                       "p_valor": pvals[g], "estavel": bool(np.sign(d1) == np.sign(d2) != 0)})
    q = benjamini_hochberg(pvals)
    for ln in linhas:
        ln["q_valor"] = q[ln["grupo"]]
        ln["destaque"] = bool(ln["q_valor"] < FDR_MAX and ln["estavel"])
    return {"linhas": linhas, "media_geral": float(ret.mean()), "n_testes": len(linhas),
            "destaques": [ln["rotulo"] for ln in linhas if ln["destaque"]]}


def analisar(df: pd.DataFrame, cripto: bool, hoje: pd.Timestamp | None = None) -> dict:
    c = df["close"].astype(float)
    mensal = c.resample("ME").last().pct_change().dropna()
    # o mês corrente ainda não fechou: fica fora da estatística
    if len(mensal) and (hoje or c.index[-1]).to_period("M") == mensal.index[-1].to_period("M"):
        mensal = mensal.iloc[:-1]
    diario = c.pct_change().dropna()
    meses = _grupos(mensal, mensal.index.month - 1, MESES, minimo=4)
    dias = _grupos(diario, diario.index.day_of_week, DIAS, minimo=30)
    if not cripto:
        dias["linhas"] = [ln for ln in dias["linhas"] if ln["grupo"] < 5]
    agora = (hoje or c.index[-1])
    mes_atual = next((ln for ln in meses["linhas"] if ln["grupo"] == agora.month - 1), None)
    return {"meses": meses, "dias": dias, "anos": round((c.index[-1] - c.index[0]).days / 365.25, 1),
            "mes_atual": mes_atual, "desde": c.index[0].strftime("%Y-%m-%d")}
