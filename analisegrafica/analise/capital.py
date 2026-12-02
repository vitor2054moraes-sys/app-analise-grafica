"""Para onde o capital está indo, por período (10a, 5a, 1a, 6m, 1m, 1s, 1d).

Três lentes, cada uma com sua fonte e honestidade próprias:

1. **Fluxo estimado (BVC)** — saldo comprador − vendedor estimado a partir de
   preço e volume (Easley, López de Prado & O'Hara). Vale para qualquer ativo
   e qualquer período. É ESTIMATIVA (não vem do livro de ofertas).
   Em "1d" usa barras de 5 min do último pregão quando existem.
2. **Grandes negócios** (1d, 1s, 1m) — episódios intraday de grande capital já
   detectados pelo motor (analise/fluxo.py), com volume conferido pelo oficial.
3. **13F** (6m, 1a, 5a, 10a) — posições DECLARADAS por gestores à SEC
   (dados/sec13f.py). Para cripto, a porta institucional são os ETFs à vista
   (IBIT, FBTC, ... — ver ativos.ETFS_CRIPTO), lidos pela lente 1.

Unidades: no Yahoo o volume de ações é em AÇÕES e o de cripto já vem em
DÓLARES. `financeiro_por_barra` resolve isso num lugar só.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..ativos import PERIODOS, ROTULO_PERIODO, inicio_do_periodo

# o "radar" de mercado: setores (SPDR) e classes de ativo
RADAR = [
    ("XLK", "Tecnologia", "setor"), ("XLF", "Financeiro", "setor"), ("XLE", "Energia", "setor"),
    ("XLV", "Saúde", "setor"), ("XLY", "Consumo discricionário", "setor"), ("XLP", "Consumo básico", "setor"),
    ("XLI", "Indústria", "setor"), ("XLB", "Materiais", "setor"), ("XLU", "Utilidades", "setor"),
    ("XLRE", "Imobiliário", "setor"), ("XLC", "Comunicação", "setor"),
    ("SPY", "S&P 500", "classe"), ("QQQ", "Nasdaq 100", "classe"), ("IWM", "Small caps (Russell 2000)", "classe"),
    ("TLT", "Tesouro longo (20+ anos)", "classe"), ("GLD", "Ouro", "classe"),
    ("BTC-USD", "Bitcoin", "cripto"), ("ETH-USD", "Ethereum", "cripto"),
]


def _f(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) else None


def financeiro_por_barra(df: pd.DataFrame, volume_em_dolar: bool) -> tuple[pd.Series, pd.Series]:
    """(saldo em US$, financeiro em US$) por barra. `df` precisa de delta e volume."""
    if volume_em_dolar:
        return df["delta"], df["volume"].astype(float)
    preco = (df["high"] + df["low"] + df["close"]) / 3
    return df["delta"] * preco, df["volume"] * preco


def _janela(d: pd.DataFrame, periodo: str) -> tuple[pd.DataFrame, bool]:
    fim = d.index[-1]
    if periodo == "1d":
        return d.iloc[-1:], True
    ini = inicio_do_periodo(fim, periodo)
    return d.loc[d.index >= ini], bool(d.index[0] <= ini)


def _leitura(saldo_pct: float | None, var_preco: float | None) -> str:
    if saldo_pct is None:
        return "Sem dados."
    lado = "comprador" if saldo_pct > 0.005 else "vendedor" if saldo_pct < -0.005 else "equilibrado"
    if var_preco is None or lado == "equilibrado":
        return f"Saldo {lado}."
    if (saldo_pct > 0) == (var_preco > 0):
        return f"Saldo {lado} e preço na mesma direção: o fluxo explica o movimento."
    if var_preco > 0:
        return "Preço subiu com saldo vendedor: compatível com distribuição (venda na alta)."
    return "Preço caiu com saldo comprador: compatível com acumulação (compra na queda)."


def fluxo_por_periodo(d: pd.DataFrame, volume_em_dolar: bool, intra: pd.DataFrame | None = None,
                      periodos: list[str] = PERIODOS) -> list[dict]:
    """`d` = fluxo.metricas_diarias; `intra` = fluxo.metricas_intraday (5 min) já reconciliado."""
    saldo_d, fin_d = financeiro_por_barra(d, volume_em_dolar)
    out = []
    for p in periodos:
        fonte = "BVC em barras diárias"
        if p == "1d" and intra is not None and len(intra):
            ultimo = intra[intra["dia"] == intra["dia"].iloc[-1]]
            ultimo = ultimo[ultimo["volume"] > 0]
            if len(ultimo) >= 10:
                s, f = financeiro_por_barra(ultimo, volume_em_dolar)
                saldo, fin = float(s.sum()), float(f.sum())
                var = float(ultimo["close"].iloc[-1] / ultimo["open"].iloc[0] - 1)
                out.append({"periodo": p, "rotulo": ROTULO_PERIODO[p], "inicio": str(ultimo["dia"].iloc[0]),
                            "fim": str(ultimo["dia"].iloc[-1]), "pregoes": 1, "completo": True,
                            "saldo": saldo, "financeiro": fin, "saldo_pct": saldo / fin if fin else None,
                            "variacao_preco": var, "fonte": "BVC em barras de 5 min", "leitura": _leitura(saldo / fin if fin else None, var)})
                continue
        w, completo = _janela(d, p)
        if w.empty:
            out.append({"periodo": p, "rotulo": ROTULO_PERIODO[p], "disponivel": False})
            continue
        saldo, fin = float(saldo_d.loc[w.index].sum()), float(fin_d.loc[w.index].sum())
        pos = d.index.get_loc(w.index[0])
        base = d["close"].iloc[pos - 1] if pos > 0 else d["open"].iloc[0]
        var = float(w["close"].iloc[-1] / base - 1)
        sp = saldo / fin if fin else None
        out.append({"periodo": p, "rotulo": ROTULO_PERIODO[p], "inicio": w.index[0].strftime("%Y-%m-%d"),
                    "fim": w.index[-1].strftime("%Y-%m-%d"), "pregoes": int(len(w)), "completo": completo,
                    "saldo": _f(saldo), "financeiro": _f(fin), "saldo_pct": _f(sp), "variacao_preco": _f(var),
                    "fonte": fonte, "leitura": _leitura(sp, var)})
    return out


def grandes_por_periodo(episodios: pd.DataFrame | None, fim: pd.Timestamp, periodos=("1d", "1s", "1m")) -> dict:
    """Soma dos episódios de grande capital (lado provável) em cada janela curta."""
    out = {}
    if episodios is None or episodios.empty:
        return out
    ini_ep = pd.to_datetime(episodios["inicio"])
    if getattr(ini_ep.dt, "tz", None) is not None:
        ini_ep = ini_ep.dt.tz_localize(None)
    for p in periodos:
        ini = inicio_do_periodo(pd.Timestamp(fim), p)
        g = episodios[(ini_ep >= ini).to_numpy()]
        compra = float(g.loc[g["lado"] == "compra", "financeiro"].sum())
        venda = float(g.loc[g["lado"] == "venda", "financeiro"].sum())
        out[p] = {"n": int(len(g)), "compra": compra, "venda": venda, "saldo": compra - venda,
                  "maiores": [
                      {"inicio": pd.Timestamp(r["inicio"]).strftime("%d/%m %H:%M"), "duracao_min": float(r["duracao_min"]),
                       "tipo": r["tipo_dominante"], "lado": r["lado"], "financeiro": float(r["financeiro"]),
                       "janela": r["janela"]}
                      for _, r in g.sort_values("financeiro", ascending=False).head(5).iterrows()]}
    return out


def somar_etfs(listas: dict[str, list[dict]]) -> list[dict]:
    """Soma o fluxo de vários ETFs (ex.: todos os ETFs de BTC) período a período."""
    out = []
    for p in PERIODOS:
        linhas = [next((x for x in lst if x["periodo"] == p), None) for lst in listas.values()]
        linhas = [x for x in linhas if x and x.get("saldo") is not None]
        if not linhas:
            out.append({"periodo": p, "rotulo": ROTULO_PERIODO[p], "disponivel": False})
            continue
        saldo = sum(x["saldo"] for x in linhas)
        fin = sum(x["financeiro"] for x in linhas)
        out.append({"periodo": p, "rotulo": ROTULO_PERIODO[p], "saldo": saldo, "financeiro": fin,
                    "saldo_pct": saldo / fin if fin else None, "completo": all(x["completo"] for x in linhas),
                    "etfs": [k for k, v in listas.items() if any(y["periodo"] == p and y.get("saldo") is not None for y in v)]})
    return out
