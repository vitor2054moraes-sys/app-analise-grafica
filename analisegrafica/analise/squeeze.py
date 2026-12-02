"""Possibilidade de SHORT SQUEEZE e de LONG SQUEEZE — as condições de hoje, à mostra. (puro)

Short squeeze: muita gente vendida a descoberto (combustível) + preço/volume subindo contra ela (gatilho)
→ os vendidos são forçados a recomprar e empurram o preço ainda mais para cima.
Long squeeze: o espelho — muita gente comprada e esticada (alavancada) + o preço virando → vendas
forçadas em cascata.

Cada componente vira pontos de 0 a 1 por limiares FIXOS e públicos (abaixo), com peso; o índice é a
média ponderada × 100 (0–33 baixa, 34–66 moderada, 67–100 alta).
NÃO é probabilidade: não há histórico público e gratuito de posição vendida diária, aluguel de ações
nem de liquidações para medir com que frequência condições assim viraram squeeze. É a leitura das
condições que antecedem squeezes, com os números para conferir.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicadores import atr
from .rsi import rsi

NIVEIS = ((34, "baixa"), (67, "moderada"), (101, "alta"))


def _pts(x: float | None, zero: float, um: float) -> float | None:
    """0 em `zero`, 1 em `um` (linear, limitado). None se não houver dado."""
    if x is None or not np.isfinite(x):
        return None
    return float(np.clip((x - zero) / (um - zero), 0, 1))


def _lado(componentes: list[dict]) -> dict:
    usados = [c for c in componentes if c["pontos"] is not None]
    peso = sum(c["peso"] for c in usados)
    indice = round(100 * sum(c["pontos"] * c["peso"] for c in usados) / peso) if peso else None
    nivel = next(n for lim, n in NIVEIS if indice is not None and indice < lim) if indice is not None else None
    fortes = [c["nome"][:1].lower() + c["nome"][1:] for c in sorted(usados, key=lambda c: -c["pontos"] * c["peso"]) if c["pontos"] >= 0.5][:3]
    leitura = ("sem dados suficientes" if indice is None else
               f"condições {nivel}s ({indice}/100)" + (f"; pesam mais: {', '.join(fortes)}" if fortes else "; nenhum componente forte"))
    return {"indice": indice, "nivel": nivel, "componentes": componentes, "leitura": leitura,
            "cobertura": f"{len(usados)} de {len(componentes)} componentes com dado"}


def _c(nome: str, valor: str, pontos: float | None, peso: float, explica: str) -> dict:
    return {"nome": nome, "valor": valor, "pontos": pontos, "peso": peso, "explica": explica}


def _pct(x: float | None, casas: int = 1) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{x * 100:.{casas}f}%".replace(".", ",")


def _num(x: float | None, casas: int = 1) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{x:.{casas}f}".replace(".", ",")


def _tecnicos(d: pd.DataFrame) -> dict:
    c, h, lo, v = (d[k].astype(float) for k in ("close", "high", "low", "volume"))
    mm20, mm50 = c.rolling(20).mean(), c.rolling(50).mean()
    a14 = pd.Series(atr(h.to_numpy(), lo.to_numpy(), c.to_numpy(), 14), index=d.index)
    r20 = c.pct_change(20)
    hist = r20.iloc[-756:].dropna()  # ~3 anos de retornos de 20 pregões para o "incomum"
    z20 = float((r20.iloc[-1] - hist.mean()) / hist.std()) if len(hist) > 60 and hist.std() > 0 else None
    base = v.iloc[-55:-5]
    rvol = float(v.iloc[-5:].mean() / base.median()) if len(base) and base.median() > 0 else None
    return {"preco": float(c.iloc[-1]), "mm20": float(mm20.iloc[-1]), "mm50": float(mm50.iloc[-1]),
            "ext_atr": float((c.iloc[-1] - mm50.iloc[-1]) / a14.iloc[-1]) if a14.iloc[-1] > 0 else None,
            "rsi": float(rsi(c, 14).iloc[-1]), "ret20": float(r20.iloc[-1]), "z20": z20, "rvol": rvol,
            "na_maxima": bool(c.iloc[-1] >= 0.98 * h.iloc[-20:].max()), "ret7": float(c.pct_change(7).iloc[-1])}


def acao(d: pd.DataFrame, posicao: dict | None, finra: pd.DataFrame | None = None) -> dict:
    """d = diário OHLCV (fechados); posicao = short interest do Yahoo/FINRA; finra = vendas a descoberto diárias."""
    t = _tecnicos(d)
    p = posicao or {}
    pct = p.get("pct_float")
    dias = p.get("dias_para_zerar")
    cresc = (p["acoes_vendidas"] / p["mes_anterior"] - 1) if p.get("acoes_vendidas") and p.get("mes_anterior") else None
    razao_finra = None
    if finra is not None and len(finra):
        ult = finra.sort_values("data").tail(5)
        razao_finra = float(ult["vendido"].sum() / ult["total"].sum()) if ult["total"].sum() > 0 else None
    acima50 = t["preco"] > t["mm50"]
    gatilho_preco = _pts(t["ret20"], 0, 0.15)
    short = [
        _c("Vendidos sobre o float", _pct(pct), _pts(pct, 0.05, 0.20), 0.30,
           "parte das ações em circulação vendida a descoberto (5% = 0; 20% ou mais = máximo)"),
        _c("Dias para zerar", _num(dias), _pts(dias, 2, 8), 0.20,
           "posição vendida ÷ volume médio diário: quantos dias os vendidos levariam para recomprar"),
        _c("Posição vendida crescendo", _pct(cresc), _pts(cresc, 0, 0.30), 0.10, "contra o relatório anterior da FINRA"),
        _c("Preço subindo contra os vendidos", f"{_pct(t['ret20'])} em 20 pregões" + ("" if acima50 else " (abaixo da MM50)"),
           gatilho_preco if acima50 or gatilho_preco is None else gatilho_preco * 0.5, 0.20, "o gatilho: alta de 15% em 20 pregões = máximo"),
        _c("Volume acima do normal", f"{_num(t['rvol'], 2)}× (5 pregões)", _pts(t["rvol"], 1, 2.5), 0.10,
           "média de 5 pregões ÷ mediana dos 50 anteriores"),
        _c("Vendas a descoberto do dia (FINRA)", _pct(razao_finra), _pts(razao_finra, 0.45, 0.60), 0.10,
           "parte do volume diário vendida a descoberto, últimos 5 pregões (inclui formadores de mercado)"),
    ]
    longo = [
        _c("Esticado acima da MM50", f"{_num(t['ext_atr'])} ATR", _pts(t["ext_atr"], 1, 4), 0.30,
           "distância do preço até a média de 50 pregões, em ATR (4 ou mais = máximo)"),
        _c("RSI(14)", _num(t["rsi"], 0), _pts(t["rsi"], 60, 80), 0.20, "60 = 0; 80 ou mais = máximo"),
        _c("Alta incomum em 20 pregões", f"{_num(t['z20'])} desvios", _pts(t["z20"], 1, 2.5), 0.15,
           "retorno de 20 pregões contra os últimos 3 anos"),
        _c("Poucos vendidos (todo mundo comprado)", _pct(pct), _pts(-pct if pct is not None else None, -0.03, -0.01), 0.10,
           "menos de 1% do float vendido = máximo: não há vendido para amortecer a queda"),
        _c("Volume climático na máxima", f"{_num(t['rvol'], 2)}×" + (" na máxima de 20 pregões" if t["na_maxima"] else ""),
           _pts(t["rvol"], 1, 2.5) if t["na_maxima"] else 0.0, 0.10, "volume alto com o preço no topo (exaustão)"),
        _c("Preço já virou (abaixo da MM20)", f"{_num(t['preco'], 2)} × {_num(t['mm20'], 2)}", 1.0 if t["preco"] < t["mm20"] else 0.0,
           0.15, "o gatilho: perder a média de 20 pregões depois de esticado"),
    ]
    return {"tipo": "acao", "short": _lado(short), "long": _lado(longo),
            "dados": {"posicao_data": p.get("data"), "fonte_posicao": "Yahoo Finance / FINRA (quinzenal, ~2 semanas de atraso)"}}


def cripto(d: pd.DataFrame, fut: dict | None) -> dict:
    """Cripto: o combustível está no mercado futuro alavancado (financiamento, contratos, contas)."""
    t = _tecnicos(d)
    if not fut:
        vazio = [_c("Mercado futuro", "sem contrato perpétuo na Binance", None, 1.0, "")]
        return {"tipo": "cripto", "short": _lado(vazio), "long": _lado(list(vazio)), "dados": {}}
    f7 = float(fut["funding"].iloc[-21:].mean()) if len(fut["funding"]) else None  # 7 dias de 8 h
    oi = fut["contratos_usd"]
    oi7 = float(oi.iloc[-1] / oi.iloc[-8] - 1) if len(oi) >= 8 and oi.iloc[-8] > 0 else None
    ls = fut["compradas_vendidas"]
    pctl = float((ls <= ls.iloc[-1]).mean()) if len(ls) >= 10 else None
    subindo = t["ret7"] > 0
    oi_txt = f"{_pct(oi7)} em 7 dias, preço {_pct(t['ret7'])}"
    short = [
        _c("Financiamento negativo", f"{_pct(f7, 4)} por 8 h (média 7 dias)", _pts(-f7 if f7 is not None else None, 0, 0.0002), 0.35,
           "vendidos pagando os comprados para manter a posição: muita gente vendida (−0,02% por 8 h = máximo)"),
        _c("Contas vendidas acima do normal", f"{_num(ls.iloc[-1] if len(ls) else None, 2)} comprada(s) por vendida",
           None if pctl is None else 1 - pctl, 0.25, "proporção compradas ÷ vendidas no menor nível dos últimos 30 dias = máximo"),
        _c("Contratos crescendo com o preço caindo", oi_txt, _pts(oi7, 0, 0.15) if not subindo else 0.0, 0.25,
           "vendidos abrindo posição alavancada"),
        _c("Preço acima da MM20", f"{_num(t['preco'], 2)} × {_num(t['mm20'], 2)}", 1.0 if t["preco"] > t["mm20"] else 0.0, 0.15,
           "o gatilho: o preço subindo contra os vendidos"),
    ]
    longo = [
        _c("Financiamento positivo alto", f"{_pct(f7, 4)} por 8 h (média 7 dias)", _pts(f7, 0.0001, 0.0004), 0.35,
           "comprados pagando caro para manter a alavancagem (0,04% por 8 h = máximo; o neutro é 0,01%)"),
        _c("Contas compradas acima do normal", f"{_num(ls.iloc[-1] if len(ls) else None, 2)} comprada(s) por vendida", pctl, 0.25,
           "proporção compradas ÷ vendidas no maior nível dos últimos 30 dias = máximo"),
        _c("Contratos crescendo com o preço subindo", oi_txt, _pts(oi7, 0, 0.15) if subindo else 0.0, 0.25,
           "comprados abrindo posição alavancada"),
        _c("Preço abaixo da MM20", f"{_num(t['preco'], 2)} × {_num(t['mm20'], 2)}", 1.0 if t["preco"] < t["mm20"] else 0.0, 0.15,
           "o gatilho: o preço virando contra os comprados"),
    ]
    return {"tipo": "cripto", "short": _lado(short), "long": _lado(longo),
            "dados": {"par": fut["par"], "funding_atual": fut["funding_atual"], "fonte": "Binance (futuros perpétuos)"}}


NOTA = ("Não é probabilidade: não há histórico público e gratuito de posição vendida diária, aluguel de ações ou "
        "liquidações para medir com que frequência condições assim viraram squeeze. O índice resume as condições que "
        "costumam anteceder um squeeze, com limiares fixos e os números à mostra.")
