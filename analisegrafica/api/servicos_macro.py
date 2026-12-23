"""Tendência macro (sessão 23): junta Yahoo (índices, juros, dólar, commodities, cripto), FRED (juro básico, curvas,
spread de crédito) e DefiLlama (estoque de stablecoins) e mede a tendência de cada um (`analise/tendencia_macro`).

Falha isolada (princípio 6): uma fonte fora deixa só os itens DELA com aviso; o resto aparece.
"""
from __future__ import annotations

import pandas as pd

from ..analise import tendencia_macro as tm
from ..dados import barras_lote as bl, bcb, fred, stablecoins
from .servicos import limpo, memo_ttl

NOTA = ("Tendência = onde o valor está em relação à média e para onde a média aponta (alta: acima e subindo; baixa: abaixo "
        "e caindo; transição: o resto). Médias de 21, 56 e 200 barras diárias. Descreve o caminho até hoje; não prevê nem "
        "recomenda. Juros, curvas e spread estão em % ao ano; a variação deles é em pontos percentuais (p.p.).")


def _yahoo() -> tuple[dict[str, pd.Series], str | None]:
    out, erros = {}, []
    # um lote por calendário (o DXY é "câmbio" desde a sessão 30: junto das bolsas, o lote inteiro era recusado)
    grupos: dict[str, list[str]] = {}
    for t in tm.TICKERS_YAHOO:
        grupos.setdefault(bl.calendario(t), []).append(t)
    for grupo in grupos.values():
        try:
            c = bl.barras(grupo, "1d")["close"]
            out.update({t: c[t] for t in c.columns})
        except Exception as e:  # noqa: BLE001 — Yahoo fora: só os itens daquele lote ficam sem dado
            erros.append(str(e))
    return out, ("Yahoo: " + "; ".join(erros)) if erros else None


def _fred() -> tuple[dict[str, pd.Series], str | None]:
    out, erros = {}, []
    for c in tm.CODIGOS_FRED:
        try:
            out[c] = fred.serie(c)
        except Exception as e:  # noqa: BLE001
            erros.append(f"{c}: {e}")
    return out, ("FRED: " + "; ".join(erros)) if erros else None


def _bcb() -> tuple[dict[str, pd.Series], str | None]:
    out, erros = {}, []
    for c in tm.CODIGOS_BCB:
        try:
            out[c] = bcb.serie(c)
        except Exception as e:  # noqa: BLE001
            erros.append(f"{c}: {e}")
    return out, ("BCB: " + "; ".join(erros)) if erros else None


@memo_ttl(1800, velho_max=12 * 3600)
def tendencia_macro() -> dict:
    yh, erro_y = _yahoo()
    fr, erro_f = _fred()
    bc, erro_b = _bcb()
    try:
        st, erro_s = stablecoins.total(), None
    except Exception as e:  # noqa: BLE001
        st, erro_s = None, f"DefiLlama: {e}"
    itens = []
    for grupo, id_, nome, fonte, codigo, unidade, risco, oque in tm.CATALOGO:
        s = None
        if fonte == "yahoo":
            s = yh.get(codigo)
        elif fonte == "fred":
            s = fr.get(codigo)
        elif fonte == "bcb":
            s = bc.get(codigo)
        elif fonte == "defillama":
            s = st
        elif fonte == "razao":
            a, b = (yh.get(x) for x in codigo.split("/"))
            if a is not None and b is not None:
                s = (a / b * 1000).replace([float("inf"), -float("inf")], float("nan"))
        base = {"id": id_, "grupo": grupo, "nome": nome, "fonte": fonte, "codigo": codigo, "unidade": unidade,
                "risco": risco, "oque": oque}
        itens.append({**base, **(tm.medir(s, unidade) if s is not None else {"ok": False, "motivo": "fonte fora agora"})})
    datas = [it["data"] for it in itens if it.get("ok")]
    return limpo({"itens": itens, "leitura": tm.leitura(itens), "avisos": [x for x in (erro_y, erro_f, erro_b, erro_s) if x],
                  "ate": max(datas) if datas else None, "nota": NOTA,
                  "fonte": "Yahoo Finance (índices, títulos, dólar, futuros, cripto), FRED (Fed Funds, curvas, spread ICE BofA "
                           "high yield), Banco Central do Brasil (meta Selic, SGS) e DefiLlama (stablecoins)"})
