"""Quem ganhou e quem perdeu valor de mercado no período, por setor (puro, sem I/O).

Valor no início ≈ valor de hoje ÷ (1 + variação do preço). É uma aproximação HONESTA e dita na
tela: usa o número de ações de hoje — recompras e emissões dentro do período não entram. A
variação do setor é a soma dos valores (hoje ÷ início), não a média das porcentagens.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SETORES_PT = {
    "Technology": "Tecnologia", "Finance": "Finanças", "Industrials": "Indústria",
    "Consumer Discretionary": "Consumo não essencial", "Health Care": "Saúde", "Utilities": "Serviços públicos",
    "Energy": "Energia", "Real Estate": "Imobiliário", "Consumer Staples": "Consumo essencial",
    "Basic Materials": "Materiais básicos", "Telecommunications": "Telecomunicações", "Miscellaneous": "Diversos",
    "": "Sem setor informado",
}
DESLOCAMENTO = {"1s": pd.DateOffset(days=7), "1m": pd.DateOffset(months=1), "6m": pd.DateOffset(months=6),
                "1a": pd.DateOffset(years=1), "5a": pd.DateOffset(years=5), "10a": pd.DateOffset(years=10)}
LONGOS = ("5a", "10a")


def variacoes(fech: pd.DataFrame, periodo: str) -> tuple[pd.Series, pd.Timestamp | None, pd.Timestamp | None]:
    """Variação do preço por ticker: último fechamento ÷ fechamento no início do período − 1.
    Quem não tem preço no início (estreou depois) fica NaN — não entra na conta do setor."""
    f = fech.dropna(how="all")
    if f.empty:
        return pd.Series(dtype=float), None, None
    fim = f.index[-1]
    # sem barra na última data = sem dado (NaN), não "0,00%" (sessão 22, revisão ECC: ffill copiava o preço de ontem)
    ultimo = f.iloc[-1]
    if periodo == "1d":
        base = f.ffill().iloc[-2] if len(f) >= 2 else ultimo * np.nan
        inicio = f.index[-2] if len(f) >= 2 else None
    else:
        alvo = fim - DESLOCAMENTO[periodo]
        anteriores = f.loc[:alvo]
        if anteriores.empty:
            return ultimo * np.nan, None, fim
        inicio = anteriores.index[-1]
        base = anteriores.iloc[-1]  # sem ffill: quem não negociava na data fica de fora
    return (ultimo / base - 1).replace([np.inf, -np.inf], np.nan), inicio, fim


def retornos_totais(fech: pd.DataFrame, fator: pd.DataFrame | None, periodo: str) -> pd.Series:
    """Retorno total por ticker (sessão 15): preço + dividendos e juros distribuídos, reinvestidos na data ex — o mesmo
    que o preço ajustado do Yahoo. = (1 + variação do preço) × (fator no fim ÷ fator no início) − 1, com
    fator = Adj Close ÷ Close nas MESMAS datas de `variacoes`. Sem fator (cripto, fonte sem ajuste) = NaN."""
    var, inicio, fim = variacoes(fech, periodo)
    if fator is None or fator.empty or inicio is None or fim is None:
        return pd.Series(np.nan, index=var.index, dtype=float)
    f = fator.reindex(columns=var.index)
    if inicio not in f.index or fim not in f.index:
        return pd.Series(np.nan, index=var.index, dtype=float)
    return ((1 + var) * (f.loc[fim] / f.loc[inicio]) - 1).replace([np.inf, -np.inf], np.nan)


def _agregado_rt(df: pd.DataFrame) -> tuple[float | None, float]:
    """Retorno total de um grupo: carteira pesada pelo valor no início, sobre OS MESMOS ativos da variação (senão o
    "com dividendos" podia sair abaixo do preço só por medir outro conjunto). Quem ainda não tem o ajuste de dividendos
    entra só com o preço (piso); `cobertura` = fração desse valor que tem o ajuste."""
    if "retorno_total" not in df or df["retorno_total"].isna().all():
        return None, 0.0
    ok = df.dropna(subset=["variacao"])
    ini = ok["valor_inicio"].sum()
    if ini <= 0:
        return None, 0.0
    rt = ok["retorno_total"].fillna(ok["variacao"])
    com = ok["valor_mercado"].where(ok["retorno_total"].notna(), 0.0).sum()
    return float((ok["valor_inicio"] * (1 + rt)).sum() / ini - 1), float(com / ok["valor_mercado"].sum())


def _num_ou_none(x) -> float | None:
    return None if pd.isna(x) else float(x)


def por_setor(lista: pd.DataFrame, var: pd.Series, rt: pd.Series | None = None) -> dict:
    df = lista.copy()
    df["variacao"] = df["ticker"].map(var)
    df["retorno_total"] = df["ticker"].map(rt) if rt is not None else np.nan
    df["valor_inicio"] = df["valor_mercado"] / (1 + df["variacao"])
    df["variacao_usd"] = df["valor_mercado"] - df["valor_inicio"]
    setores = []
    for setor, g in df.groupby("setor", sort=False):
        ok = g.dropna(subset=["variacao"])
        ini = ok["valor_inicio"].sum()
        acoes = [{
            "ticker": r.ticker, "nome": r.nome, "industria": r.industria, "pais": r.pais,
            "valor_mercado": float(r.valor_mercado),
            "variacao": None if pd.isna(r.variacao) else float(r.variacao),
            "variacao_usd": None if pd.isna(r.variacao_usd) else float(r.variacao_usd),
            "retorno_total": _num_ou_none(r.retorno_total),
        } for r in g.sort_values("variacao", ascending=False, na_position="last").itertuples()]
        rt_g, cob_g = _agregado_rt(g)
        setores.append({
            "setor": setor or "", "nome": SETORES_PT.get(setor, setor or "Sem setor informado"),
            "valor_mercado": float(g["valor_mercado"].sum()),
            "variacao": float(ok["valor_mercado"].sum() / ini - 1) if ini > 0 else None,
            "variacao_usd": float(ok["variacao_usd"].sum()) if len(ok) else None,
            "sobem": int((ok["variacao"] > 0).sum()), "caem": int((ok["variacao"] < 0).sum()),
            "sem_dado": int(g["variacao"].isna().sum()), "acoes": acoes,
            "retorno_total": rt_g, "retorno_total_cobertura": cob_g,
        })
    setores.sort(key=lambda s: s["valor_mercado"], reverse=True)
    ok = df.dropna(subset=["variacao"])
    ini = ok["valor_inicio"].sum()
    rt_t, cob_t = _agregado_rt(df)
    return {
        "setores": setores,
        "total": {"valor_mercado": float(df["valor_mercado"].sum()),
                  "variacao": float(ok["valor_mercado"].sum() / ini - 1) if ini > 0 else None,
                  "variacao_usd": float(ok["variacao_usd"].sum()), "sobem": int((ok["variacao"] > 0).sum()),
                  "caem": int((ok["variacao"] < 0).sum()), "acoes": int(len(df)), "sem_dado": int(df["variacao"].isna().sum()),
                  "retorno_total": rt_t, "retorno_total_cobertura": cob_t},
    }


def outros(out: pd.DataFrame, var: pd.Series, rt: pd.Series | None = None) -> dict:
    """O bloco "Outros" (todo o resto do universo): um grupo do mapa SEM filhos no mapa principal — o usuário amplia
    e vê a lista. Variação do bloco = soma dos valores de quem tem variação; `cobertura` = fração do valor do bloco
    que tem variação (os outros entram só no valor)."""
    df = out.copy()
    df["variacao"] = df["ticker"].map(var).astype(float)
    df["retorno_total"] = df["ticker"].map(rt).astype(float) if rt is not None else np.nan
    df["valor_inicio"] = df["valor_mercado"] / (1 + df["variacao"])
    df["variacao_usd"] = df["valor_mercado"] - df["valor_inicio"]
    ok = df.dropna(subset=["variacao"])
    ini, total = ok["valor_inicio"].sum(), df["valor_mercado"].sum()
    rt_g, cob_g = _agregado_rt(df)
    grupo = {
        "setor": "__outros__", "nome": "Outros", "outros": True, "n": int(len(df)),
        "valor_mercado": float(total), "variacao": float(ok["valor_mercado"].sum() / ini - 1) if ini > 0 else None,
        "variacao_usd": float(ok["variacao_usd"].sum()) if len(ok) else None,
        "sobem": int((ok["variacao"] > 0).sum()), "caem": int((ok["variacao"] < 0).sum()),
        "sem_dado": int(df["variacao"].isna().sum()),
        "cobertura": float(ok["valor_mercado"].sum() / total) if total > 0 else 0.0, "acoes": [],
        "retorno_total": rt_g, "retorno_total_cobertura": cob_g,
    }
    itens = [{
        "ticker": r.ticker, "nome": r.nome, "grupo": SETORES_PT.get(r.setor, r.setor) if r.setor else "",
        "valor_mercado": float(r.valor_mercado),
        "variacao": None if pd.isna(r.variacao) else float(r.variacao),
        "variacao_usd": None if pd.isna(r.variacao_usd) else float(r.variacao_usd),
        "retorno_total": _num_ou_none(r.retorno_total),
    } for r in df.sort_values("valor_mercado", ascending=False).itertuples()]
    return {"grupo": grupo, "itens": itens}
