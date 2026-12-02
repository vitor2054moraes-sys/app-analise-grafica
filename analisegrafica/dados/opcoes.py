"""EUA: fluxo incomum de opções (onde o "dinheiro grande" costuma se posicionar).

Para cada contrato negociado no último pregão:
  - prêmio financeiro  = volume x último preço x 100
  - volume / contratos em aberto (OI): > 1 indica posição NOVA
  - lado provável: último negócio perto do ASK = comprador agrediu;
    perto do BID = vendedor agrediu (regra de cotação, Lee & Ready)
Tipo de operação resultante: compra de call (altista), compra de put
(baixista), venda de call, venda de put.

Limitação: o Yahoo só dá a FOTO do dia (sem histórico). Cada execução guarda
um resumo em cache, então a série de put/call cresce com o uso.
B3: o Yahoo não fornece opções brasileiras (ver próximos passos no README).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import yfinance as yf

from .. import cache

_DIRECAO = {
    ("call", "comprador"): ("Compra de call (altista)", 1.0),
    ("put", "comprador"): ("Compra de put (baixista)", -1.0),
    ("call", "vendedor"): ("Venda de call (neutro/baixista)", -0.5),
    ("put", "vendedor"): ("Venda de put (neutro/altista)", 0.5),
}


def _cadeia(ticker: str, max_dias: int, max_venc: int) -> pd.DataFrame:
    t = yf.Ticker(ticker)
    vencs = list(t.options or [])
    hoje = pd.Timestamp.today().normalize()
    escolhidos = [v for v in vencs if (pd.Timestamp(v) - hoje).days <= max_dias][:max_venc]
    partes = []
    for v in escolhidos:
        try:
            ch = t.option_chain(v)
        except Exception:
            continue
        for df, tipo in ((ch.calls, "call"), (ch.puts, "put")):
            if df is None or df.empty:
                continue
            df = df.copy()
            df["tipo"] = tipo
            df["vencimento"] = pd.Timestamp(v)
            partes.append(df)
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def fluxo(ticker: str, preco_atual: float, max_dias: int = 60, max_venc: int = 8) -> dict:
    bruto = cache.memo(f"opcoes_{ticker}", 2, lambda: _cadeia(ticker, max_dias, max_venc))
    if bruto is None or bruto.empty:
        return {"disponivel": False}
    df = bruto.copy()
    df["lastTradeDate"] = pd.to_datetime(df["lastTradeDate"], utc=True)
    ultimo_dia = df["lastTradeDate"].dt.normalize().max()
    df = df[(df["lastTradeDate"] >= ultimo_dia) & (df["volume"].fillna(0) > 0)].copy()
    if df.empty:
        return {"disponivel": False}
    df["volume"] = df["volume"].fillna(0)
    df["openInterest"] = df["openInterest"].fillna(0)
    df["premio"] = df["volume"] * df["lastPrice"] * 100
    df["vol_oi"] = df["volume"] / (df["openInterest"] + 1)
    spread = (df["ask"] - df["bid"]).clip(lower=0)
    tem_cotacao = (df["ask"] > 0) & (df["bid"] >= 0) & (spread > 0)
    lado = np.where(
        tem_cotacao & (df["lastPrice"] >= df["ask"] - 0.25 * spread), "comprador",
        np.where(tem_cotacao & (df["lastPrice"] <= df["bid"] + 0.25 * spread), "vendedor", "indefinido"),
    )
    df["agressor"] = lado
    tipos = [(_DIRECAO.get((t, a), (f"{t.title()} — lado indefinido", 0.0))) for t, a in zip(df["tipo"], df["agressor"])]
    df["operacao"] = [x[0] for x in tipos]
    df["direcao"] = [x[1] for x in tipos]
    df["moneyness"] = np.where(df["tipo"] == "call", df["strike"] / preco_atual - 1, 1 - df["strike"] / preco_atual)
    df["dias_venc"] = (df["vencimento"] - pd.Timestamp.today().normalize()).dt.days

    limite_premio = df["premio"].quantile(0.90)
    incomum = df[(df["vol_oi"] > 1) & (df["volume"] >= 200) & (df["premio"] >= limite_premio)]
    incomum = incomum.sort_values("premio", ascending=False)

    vol_put, vol_call = df.loc[df.tipo == "put", "volume"].sum(), df.loc[df.tipo == "call", "volume"].sum()
    pr_put, pr_call = df.loc[df.tipo == "put", "premio"].sum(), df.loc[df.tipo == "call", "premio"].sum()
    premio_dir = float((df["premio"] * df["direcao"]).sum())
    premio_tot = float(df["premio"].sum())
    resumo = {
        "disponivel": True,
        "pregao": str(ultimo_dia.date()),
        "put_call_volume": float(vol_put / vol_call) if vol_call else np.nan,
        "put_call_premio": float(pr_put / pr_call) if pr_call else np.nan,
        "premio_total": premio_tot,
        "premio_direcional": premio_dir,
        "vies": premio_dir / premio_tot if premio_tot else 0.0,
        "n_incomuns": int(len(incomum)),
        "premio_incomum": float(incomum["premio"].sum()),
    }
    # guarda a foto do dia para formar histórico
    foto = pd.DataFrame([resumo]).set_index(pd.DatetimeIndex([ultimo_dia.tz_localize(None)]))
    historico = cache.acumular_serie(f"opcoes_{ticker}_historico", foto)
    colunas = ["tipo", "vencimento", "dias_venc", "strike", "moneyness", "lastPrice", "bid", "ask", "volume",
               "openInterest", "vol_oi", "premio", "agressor", "operacao", "impliedVolatility", "lastTradeDate"]
    return {**resumo, "incomuns": incomum[colunas].head(25).reset_index(drop=True), "historico": historico}
