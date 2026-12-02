"""Validação contínua: refaz os testes de poder preditivo com o histórico atual.

Rodar de tempos em tempos (`python -m analisegrafica validar`): o intraday acumula a cada
execução, então o teste 3 ganha poder com o tempo. Gera saida/validacao_AAAA-MM-DD.md.

1. Reversão (direção): taxa de cada sinal de exaustão vs. taxa-base + AUC do modelo.
2. Movimento forte (qualquer direção): o fluxo acrescenta algo a um modelo só de
   volatilidade de preço? AUC por bloco de tempo, os dois modelos lado a lado.
3. Grandes negócios intraday -> direção nos pregões seguintes (retorno ajustado ao
   SPY, testado por DATA para não contar o mesmo movimento de mercado 25 vezes).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..dados import precos
from . import fluxo, movimento, probabilidade, qualidade, universo

SO_VOLATILIDADE = ["atr_rel", "ret_abs_5d", "ret_abs_20d", "ext_abs", "amp_rel"]


def _walk_auc(P: pd.DataFrame, cols: list[str], horizonte: int, n: int = 5) -> tuple[float, list[float]]:
    Q = P.dropna(subset=cols + ["y"]).sort_values("data").reset_index(drop=True)
    y = Q["y"].astype(int).to_numpy()
    cortes = Q["data"].quantile(np.linspace(0, 1, n + 2)[1:-1]).to_numpy()
    purga = pd.Timedelta(days=int(horizonte * 1.5))
    prev, aucs = np.full(len(Q), np.nan), []
    for i in range(1, len(cortes) + 1):
        ini = cortes[i - 1]
        fim = cortes[i] if i < len(cortes) else Q["data"].max() + pd.Timedelta(days=1)
        tr = (Q["data"] < ini - purga).to_numpy()
        te = ((Q["data"] >= ini) & (Q["data"] < fim)).to_numpy()
        if tr.sum() < 500 or len(np.unique(y[te])) < 2:
            continue
        m = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=3000)).fit(Q.loc[tr, cols], y[tr])
        prev[te] = m.predict_proba(Q.loc[te, cols])[:, 1]
        aucs.append(float(roc_auc_score(y[te], prev[te])))
    ok = ~np.isnan(prev)
    return float(roc_auc_score(y[ok], prev[ok])), aucs


def teste_intraday(tickers: list[str], cfg_gn: dict) -> dict:
    spy = precos.diario("SPY", 5)["close"]
    linhas = []
    for t in tickers:
        try:
            d = precos.diario(t, 5)
            vo = precos.volume_oficial_recente(t)
            ref = pd.concat([d["volume"], vo[~vo.index.isin(d.index)]]).sort_index()
            limpo, _, _ = qualidade.reconciliar(precos.intraday(t, "5m"), ref, "5m")
            m5 = fluxo.metricas_intraday(limpo)
            b, _ = fluxo.grandes_negocios(m5, cfg_gn)
        except Exception:  # noqa: BLE001
            continue
        if b.empty:
            continue
        fin_dia = m5.groupby("dia")["financeiro"].sum()
        g = b.groupby("dia")
        saldo = g["delta_fin"].sum() / fin_dia.reindex(g.size().index)
        abs_c = b[b["tipo"].str.startswith("Absorção compradora")].groupby("dia").size()
        c = d["close"]
        rel = {h: (c.shift(-h) / c - 1) - (spy.shift(-h) / spy - 1).reindex(c.index) for h in (1, 5)}
        hoje = (c / c.shift(1) - 1) - (spy / spy.shift(1) - 1).reindex(c.index)
        for dia, s in saldo.items():
            ts = pd.Timestamp(dia)
            if ts in c.index:
                linhas.append({"ticker": t, "data": ts, "saldo": s, "abs_c": int(abs_c.get(dia, 0)),
                               "r0": hoje.get(ts), "r1": rel[1].get(ts), "r5": rel[5].get(ts)})
    D = pd.DataFrame(linhas)
    if D.empty:
        return {"disponivel": False}
    out = {"disponivel": True, "papeis": int(D["ticker"].nunique()), "datas": int(D["data"].nunique()), "n": len(D),
           "inicio": D["data"].min(), "fim": D["data"].max()}
    ok = D.dropna(subset=["r0"])
    out["corr_mesmo_dia"] = float(stats.spearmanr(ok["saldo"], ok["r0"])[0])
    for h in ("r1", "r5"):
        X = D.dropna(subset=[h])
        X = X[X["saldo"].abs() >= X["saldo"].abs().quantile(0.5)].copy()
        X["seguir"] = np.sign(X["saldo"]) * X[h]
        acertos = int((X["seguir"] > 0).sum())
        por_data = X.groupby("data")["seguir"].mean()
        out[h] = {"n": len(X), "acerto": acertos / len(X) if len(X) else np.nan,
                  "p_binomial": float(stats.binomtest(acertos, len(X), 0.5).pvalue) if len(X) else np.nan,
                  "ret_medio": float(por_data.mean()), "p_data": float(stats.ttest_1samp(por_data, 0).pvalue) if len(por_data) > 2 else np.nan}
        A = D[D["abs_c"] > 0].dropna(subset=[h])
        pd_a = A.groupby("data")[h].mean()
        out[f"abs_{h}"] = {"n": len(A), "acerto": float((A[h] > 0).mean()) if len(A) else np.nan, "ret_medio": float(A[h].mean()) if len(A) else np.nan,
                           "p_data": float(stats.ttest_1samp(pd_a, 0).pvalue) if len(pd_a) > 2 else np.nan}
    return out


def rodar(cfg: dict) -> tuple[str, dict]:
    g = cfg["geral"]
    tick = cfg["universo"]["tickers"]
    U = universo.montar(tick, g["anos_historico"], g["horizonte_dias"], g["atr_reversao"], g["atr_movimento"])
    res: dict = {"papeis": len(U["tickers"])}
    sinais = probabilidade.tabela_sinais_universo(U["sinais"])
    auc_rev, blocos_rev = _walk_auc(U["P"], universo.ATRIBUTOS_BASE, g["horizonte_dias"])
    Pm = U["Pm"]
    auc_v, blocos_v = _walk_auc(Pm, SO_VOLATILIDADE, g["horizonte_dias"])
    auc_vf, blocos_vf = _walk_auc(Pm, movimento.ATRIBUTOS_MOV, g["horizonte_dias"])
    ganho = np.array(blocos_vf) - np.array(blocos_v)
    intr = teste_intraday(tick, cfg["grandes_negocios"])
    res.update(auc_reversao=auc_rev, auc_mov_vol=auc_v, auc_mov_vol_fluxo=auc_vf, blocos_melhores=int((ganho > 0).sum()),
               blocos=len(ganho), intraday=intr)

    hoje = pd.Timestamp.today()
    L = [f"# Validação do Análise Gráfica — {hoje:%d/%m/%Y}", "",
         f"Universo: {len(U['tickers'])} papéis × {g['anos_historico']} anos · horizonte {g['horizonte_dias']} pregões.", "",
         f"## 1. Reversão (direção, ≥{g['atr_reversao']} ATR contra a tendência)", "",
         f"Taxa-base: **{U['P']['y'].mean():.1%}** · AUC do modelo fora da amostra: **{auc_rev:.3f}** (blocos: {', '.join(f'{a:.2f}' for a in blocos_rev)})", "",
         "| Sinal | n | Reverteu | IC95 | p-valor |", "|---|---:|---:|---|---:|"]
    from .exaustao import NOMES
    for _, r in sinais.iterrows():
        L.append(f"| {NOMES[r['chave']]} | {r['u_ocorrencias']:.0f} | {r['u_taxa']:.1%} | {r['u_ic95_min']:.0%}–{r['u_ic95_max']:.0%} | {r['u_p_valor']:.3f} |")
    L += ["", f"## 2. Movimento forte (≥{g['atr_movimento']} ATR, qualquer direção)", "",
          f"Taxa-base: **{Pm['y'].mean():.1%}**", "",
          "| Modelo | AUC fora da amostra | AUC por bloco |", "|---|---:|---|",
          f"| Só volatilidade de preço | {auc_v:.3f} | {', '.join(f'{a:.3f}' for a in blocos_v)} |",
          f"| Volatilidade + fluxo | {auc_vf:.3f} | {', '.join(f'{a:.3f}' for a in blocos_vf)} |", "",
          f"O fluxo melhorou o modelo em **{int((ganho > 0).sum())} de {len(ganho)}** blocos de tempo (ganho médio {ganho.mean():+.3f} de AUC).", "",
          "## 3. Grandes negócios intraday → direção seguinte (retorno ajustado ao SPY)", ""]
    if intr.get("disponivel"):
        L += [f"{intr['papeis']} papéis, {intr['datas']} pregões ({intr['inicio']:%d/%m/%Y} a {intr['fim']:%d/%m/%Y}), {intr['n']} papel-dias com grande negócio.",
              f"Sanidade: correlação saldo × retorno do MESMO dia = {intr['corr_mesmo_dia']:+.3f} (a estimativa de lado funciona no presente).", "",
              "| Teste | n | Acerto | Retorno médio | p-valor (por data) |", "|---|---:|---:|---:|---:|"]
        for h, nome in (("r1", "Seguir o saldo — 1 pregão"), ("r5", "Seguir o saldo — 5 pregões"),
                        ("abs_r1", "Absorção compradora — 1 pregão"), ("abs_r5", "Absorção compradora — 5 pregões")):
            x = intr[h]
            L.append(f"| {nome} | {x['n']} | {x['acerto']:.1%} | {x['ret_medio'] * 100:+.2f}% | {x['p_data']:.3f} |")
        L += ["", "Com poucos pregões o teste tem pouco poder: re-rodar quando o histórico acumulado passar de ~120 pregões."]
    else:
        L.append("Sem dados intraday suficientes.")
    return "\n".join(L) + "\n", res
