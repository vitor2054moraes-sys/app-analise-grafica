"""Cálculos probabilísticos e estatísticos.

- Taxa de acerto de cada sinal com intervalo de confiança de Wilson e teste
  binomial contra a taxa-base (a "sorte").
- Modelo logístico de P(reversão em h pregões) validado em janela deslizante
  (walk-forward, com intervalo = h para não vazar o futuro) -> AUC, Brier e
  tabela de calibração fora da amostra.
- Análogos históricos (k vizinhos mais próximos): "nas N situações mais
  parecidas com a de hoje, quantas reverteram?".
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .exaustao import NOMES


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float, float]:
    if n == 0:
        return (np.nan, np.nan, np.nan)
    p = k / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    meia = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return p, max(0.0, centro - meia), min(1.0, centro + meia)


def desagrupar(sinal: pd.Series, intervalo: int = 5) -> pd.Series:
    """Mantém só o 1º disparo de cada grupo (evita contar o mesmo evento 5x)."""
    s = sinal.astype(bool)
    anteriores = s.shift(1, fill_value=False).rolling(intervalo, min_periods=1).max().astype(bool)
    return s & ~anteriores


def tabela_sinais(s: pd.DataFrame, alvo: pd.Series) -> pd.DataFrame:
    valido = alvo.notna()
    base = float(alvo[valido].mean()) if valido.any() else np.nan
    linhas = []
    for col, nome in NOMES.items():
        if col not in s:
            continue
        ev = desagrupar(s[col])
        usados = ev & valido
        n = int(usados.sum())
        k = int(alvo[usados].sum()) if n else 0
        p, lo, hi = wilson(k, n)
        pval = stats.binomtest(k, n, base, alternative="greater").pvalue if n and 0 < base < 1 else np.nan
        ult = s.index[s[col]].max() if s[col].any() else pd.NaT
        linhas.append(
            {
                "sinal": nome,
                "chave": col,
                "ocorrencias": n,
                "reverteu": k,
                "taxa": p,
                "ic95_min": lo,
                "ic95_max": hi,
                "taxa_base": base,
                "lift": p / base if n and base else np.nan,
                "p_valor": pval,
                "ultima_vez": ult,
                "ativo_5d": bool(s[col].iloc[-5:].any()),
            }
        )
    return pd.DataFrame(linhas)


def _novo_modelo():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000))


def modelo_reversao(P: pd.DataFrame, colunas: list[str], x_alvo: pd.DataFrame, ticker: str, horizonte: int, n_blocos: int = 5) -> dict:
    """Regressão logística treinada no UNIVERSO (P: linhas de vários papéis,
    com colunas `colunas`, `y`, `data`, `ticker`).

    Validação walk-forward por DATA: treina só com o passado, pula
    1,5 x horizonte de dias (purga) e testa no bloco seguinte. Assim nenhum
    papel "vê" o futuro de outro.
    """
    P = P.dropna(subset=colunas + ["y"]).sort_values("data").reset_index(drop=True)
    if len(P) < 1000 or P["y"].nunique() < 2:
        return {"disponivel": False, "motivo": "universo insuficiente"}
    y = P["y"].astype(int).to_numpy()
    datas = P["data"]
    cortes = datas.quantile(np.linspace(0, 1, n_blocos + 2)[1:-1]).to_numpy()
    oos = np.full(len(P), np.nan)
    base_fold = np.full(len(P), np.nan)
    purga = pd.Timedelta(days=int(horizonte * 1.5))
    for i in range(1, len(cortes) + 1):
        ini = cortes[i - 1]
        fim = cortes[i] if i < len(cortes) else datas.max() + pd.Timedelta(days=1)
        tr = (datas < ini - purga).to_numpy()
        te = ((datas >= ini) & (datas < fim)).to_numpy()
        if tr.sum() < 500 or te.sum() == 0 or len(np.unique(y[tr])) < 2:
            continue
        m = _novo_modelo().fit(P.loc[tr, colunas], y[tr])
        oos[te] = m.predict_proba(P.loc[te, colunas])[:, 1]
        base_fold[te] = y[tr].mean()
    ok = ~np.isnan(oos)
    auc = roc_auc_score(y[ok], oos[ok]) if len(np.unique(y[ok])) == 2 else np.nan
    brier = brier_score_loss(y[ok], oos[ok])
    brier_base = brier_score_loss(y[ok], base_fold[ok])

    cal = pd.DataFrame({"prev": oos[ok], "real": y[ok]})
    cal["faixa"] = pd.qcut(cal["prev"], 5, duplicates="drop")
    calib = cal.groupby("faixa", observed=True).agg(prevista=("prev", "mean"), realizada=("real", "mean"), n=("real", "size")).reset_index(drop=True)

    final = _novo_modelo().fit(P[colunas], y)
    xa = x_alvo[colunas]
    completo = xa.notna().all(axis=1)
    prob_final = pd.Series(np.nan, index=xa.index)
    prob_final[completo] = final.predict_proba(xa[completo])[:, 1]
    # série do papel: fora da amostra onde existe; modelo final nos dias recentes
    meu = P["ticker"] == ticker
    serie_oos = pd.Series(oos[meu.to_numpy()], index=pd.DatetimeIndex(P.loc[meu, "data"]))
    serie_oos = serie_oos[~serie_oos.index.duplicated()].reindex(xa.index)
    ultimo_rotulado = P.loc[meu, "data"].max() if meu.any() else xa.index[0]
    serie = serie_oos.combine_first(prob_final.where(xa.index > ultimo_rotulado))

    esc, reg = final.named_steps["standardscaler"], final.named_steps["logisticregression"]
    hoje = xa[completo].iloc[[-1]]
    z = esc.transform(hoje)[0]
    contrib = pd.DataFrame({"variavel": colunas, "valor_hoje": hoje.iloc[0].values, "coef": reg.coef_[0], "contribuicao": reg.coef_[0] * z})
    contrib = contrib.reindex(contrib["contribuicao"].abs().sort_values(ascending=False).index).reset_index(drop=True)
    return {
        "disponivel": True,
        "prob_hoje": float(prob_final[completo].iloc[-1]),
        "data_ref": xa[completo].index[-1],
        "auc": float(auc),
        "brier": float(brier),
        "brier_base": float(brier_base),
        "melhora_brier": float(1 - brier / brier_base) if brier_base else np.nan,
        "n_treino": int(len(P)),
        "n_papeis": int(P["ticker"].nunique()),
        "taxa_base": float(y.mean()),
        "serie": serie,
        "contribuicoes": contrib,
        "calibracao": calib,
        "tem_vantagem": bool(auc >= 0.55 and brier < brier_base),
    }


def tabela_sinais_universo(sinais: dict) -> pd.DataFrame:
    """Taxa de acerto de cada sinal somando todos os papéis do universo."""
    linhas = []
    for col, nome in NOMES.items():
        if col == "s_vpin":
            continue
        k = n = 0
        base_k = base_n = 0
        for s, alvo in sinais.values():
            val = alvo.notna()
            ev = desagrupar(s[col]) & val
            n += int(ev.sum())
            k += int(alvo[ev].sum())
            base_k += int(alvo[val].sum())
            base_n += int(val.sum())
        base = base_k / base_n if base_n else np.nan
        p, lo, hi = wilson(k, n)
        pval = stats.binomtest(k, n, base, alternative="greater").pvalue if n and 0 < base < 1 else np.nan
        linhas.append({"chave": col, "u_ocorrencias": n, "u_taxa": p, "u_ic95_min": lo, "u_ic95_max": hi, "u_base": base, "u_p_valor": pval})
    return pd.DataFrame(linhas)


def analogos(x: pd.DataFrame, alvo: pd.Series, k: int = 60, horizonte: int = 10) -> dict:
    """Vizinhos mais próximos no espaço padronizado de atributos (só passado rotulado)."""
    completo = x.notna().all(axis=1)
    if completo.sum() < 300:
        return {"disponivel": False}
    xx = x[completo]
    mu, sd = xx.mean(), xx.std().replace(0, 1)
    z = (xx - mu) / sd
    hoje = z.iloc[-1]
    passado = z.iloc[: -horizonte - 1]
    passado = passado[alvo.reindex(passado.index).notna()]
    dist = np.sqrt(((passado - hoje) ** 2).sum(axis=1))
    viz = dist.nsmallest(k).index
    y = alvo.reindex(viz)
    acertos, n = int(y.sum()), int(y.notna().sum())
    p, lo, hi = wilson(acertos, n)
    return {"disponivel": True, "k": n, "reverteram": acertos, "prob": p, "ic95_min": lo, "ic95_max": hi, "datas": list(viz)}
