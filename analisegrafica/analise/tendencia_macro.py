"""Tendência macro (sessão 23) — puro: em que tendência está cada peça grande do mercado.

Pedido do usuário: "rastreador de tendência macro como do TradingView". A plataforma não tem um produto com esse
nome; o que existe lá são painéis da comunidade que juntam bolsa, juros, dólar, crédito e commodities numa leitura de
"apetite a risco". Esta é a NOSSA versão, com as médias que o usuário já usa (21, 56 e 200):

- Tendência num horizonte = onde o valor está em relação à média E para onde a média aponta:
  alta = acima da média e média subindo; baixa = abaixo e caindo; senão, transição.
  Inclinação = média de hoje × média de k barras atrás (k = 5, 14 e 50 para 21, 56 e 200).
- "Desde" = há quantas barras o estado de LONGO prazo é o mesmo.
- Leitura do conjunto: cada item tem um lado (`risco`): +1 quando subir costuma acompanhar apetite a risco (bolsa,
  cobre/ouro, bitcoin, estoque de stablecoins), −1 quando acompanha aversão (VIX, spread de crédito, dólar), 0 quando
  é ambíguo (juros, ouro, petróleo). A leitura só CONTA os itens; não é previsão nem recomendação.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZONTES = {"curto": (21, 5), "medio": (56, 14), "longo": (200, 50)}
PONTOS_MINI = 60

# grupo, id, nome, fonte, código, unidade ("nivel" ou "taxa" = em %, variação em p.p.), lado no risco, o que é
CATALOGO = [
    ("Bolsa", "spx", "S&P 500", "yahoo", "^GSPC", "nivel", +1, "as 500 maiores empresas dos EUA"),
    ("Bolsa", "ndx", "Nasdaq 100", "yahoo", "^NDX", "nivel", +1, "as 100 maiores da Nasdaq (tecnologia pesa muito)"),
    ("Bolsa", "rut", "Russell 2000", "yahoo", "^RUT", "nivel", +1, "empresas pequenas dos EUA — sentem antes o crédito caro"),
    ("Bolsa", "rsp", "S&P 500 peso igual", "yahoo", "RSP", "nivel", +1, "cada empresa com o mesmo peso: mostra se a alta é larga ou só das gigantes"),
    ("Bolsa", "efa", "Países desenvolvidos (fora EUA)", "yahoo", "EFA", "nivel", +1, "Europa, Japão, Austrália… (ETF)"),
    ("Bolsa", "eem", "Emergentes", "yahoo", "EEM", "nivel", +1, "China, Índia, Taiwan, Brasil… (ETF)"),
    ("Juros", "dff", "Juro básico dos EUA (Fed Funds)", "fred", "DFF", "taxa", 0, "a taxa que o Fed controla"),
    ("Juros", "selic", "Juro básico do Brasil (meta Selic)", "bcb", "432", "taxa", 0, "a taxa que o Copom controla (análoga ao Fed Funds)"),
    ("Juros", "irx", "Título de 3 meses", "yahoo", "^IRX", "taxa", 0, "juro curto do Tesouro americano"),
    ("Juros", "tnx", "Título de 10 anos", "yahoo", "^TNX", "taxa", 0, "juro longo: referência de financiamento e de valuation"),
    ("Juros", "tyx", "Título de 30 anos", "yahoo", "^TYX", "taxa", 0, "juro muito longo"),
    ("Juros", "curva_10_2", "Curva 10 anos − 2 anos", "fred", "T10Y2Y", "taxa", 0, "negativa = curva invertida (juro curto acima do longo)"),
    ("Juros", "curva_10_3m", "Curva 10 anos − 3 meses", "fred", "T10Y3M", "taxa", 0, "a versão da curva que o próprio Fed acompanha"),
    ("Crédito e medo", "hy", "Spread de crédito high yield", "fred", "BAMLH0A0HYM2", "taxa", -1, "prêmio que empresas arriscadas pagam acima do Tesouro"),
    ("Crédito e medo", "vix", "VIX", "yahoo", "^VIX", "nivel", -1, "volatilidade implícita do S&P 500 (o “índice do medo”)"),
    ("Dólar e commodities", "dxy", "Dólar (DXY)", "yahoo", "DX-Y.NYB", "nivel", -1, "dólar contra as moedas fortes; dólar forte aperta o resto do mundo"),
    ("Dólar e commodities", "ouro", "Ouro", "yahoo", "GC=F", "nivel", 0, "proteção; sobe com medo e com juro real caindo"),
    ("Dólar e commodities", "petroleo", "Petróleo (WTI)", "yahoo", "CL=F", "nivel", 0, "energia: pesa na inflação"),
    ("Dólar e commodities", "cobre", "Cobre", "yahoo", "HG=F", "nivel", +1, "metal industrial: acompanha a atividade"),
    ("Dólar e commodities", "cobre_ouro", "Cobre ÷ ouro", "razao", "HG=F/GC=F", "nivel", +1, "atividade contra proteção (cobre em US$/libra ÷ ouro em US$/onça, × 1.000)"),
    ("Energia, grãos e frete", "brent", "Petróleo (Brent)", "yahoo", "BZ=F", "nivel", 0, "a referência de preço fora dos EUA, inclusive para o Brasil"),
    ("Energia, grãos e frete", "gas", "Gás natural", "yahoo", "NG=F", "nivel", 0, "aquecimento e eletricidade nos EUA; muito sensível ao clima"),
    ("Energia, grãos e frete", "prata", "Prata", "yahoo", "SI=F", "nivel", 0, "metade proteção, metade metal industrial"),
    ("Energia, grãos e frete", "soja", "Soja", "yahoo", "ZS=F", "nivel", 0, "o maior produto de exportação do agro brasileiro (Chicago)"),
    ("Energia, grãos e frete", "milho", "Milho", "yahoo", "ZC=F", "nivel", 0, "ração e etanol (Chicago)"),
    ("Energia, grãos e frete", "cafe", "Café arábica", "yahoo", "KC=F", "nivel", 0, "o Brasil é o maior produtor (Nova York)"),
    ("Energia, grãos e frete", "acucar", "Açúcar", "yahoo", "SB=F", "nivel", 0, "disputa a cana com o etanol (Nova York)"),
    ("Energia, grãos e frete", "frete", "Frete marítimo a granel", "yahoo", "BDRY", "nivel", 0, "ETF de contratos futuros de frete de minério, carvão e grãos: um termômetro do comércio por mar"),
    ("Cripto", "btc", "Bitcoin", "yahoo", "BTC-USD", "nivel", +1, "a maior cripto"),
    ("Cripto", "eth", "Ethereum", "yahoo", "ETH-USD", "nivel", +1, "a segunda maior"),
    ("Cripto", "stable", "Estoque de stablecoins", "defillama", "total", "nivel", +1, "dólares digitais em circulação: dinheiro pronto para entrar no cripto"),
]
TICKERS_YAHOO = sorted({c[4] for c in CATALOGO if c[3] == "yahoo"} | {"HG=F", "GC=F"})
CODIGOS_FRED = sorted({c[4] for c in CATALOGO if c[3] == "fred"})
CODIGOS_BCB = sorted({c[4] for c in CATALOGO if c[3] == "bcb"})


def _estado(v: float, mm: float, incl: float) -> str:
    if not (np.isfinite(v) and np.isfinite(mm) and np.isfinite(incl)):
        return "sem_dado"
    if v > mm and incl > 0:
        return "alta"
    if v < mm and incl < 0:
        return "baixa"
    return "transicao"


def _estados_longo(s: pd.Series) -> pd.Series:
    n, k = HORIZONTES["longo"]
    mm = s.rolling(n, min_periods=n).mean()
    incl = mm - mm.shift(k)
    alta = (s > mm) & (incl > 0)
    baixa = (s < mm) & (incl < 0)
    est = pd.Series(np.where(alta, "alta", np.where(baixa, "baixa", "transicao")), index=s.index)
    return est.where(incl.notna(), "sem_dado")


def _variacao(s: pd.Series, barras: int, taxa: bool) -> float | None:
    if len(s) <= barras:
        return None
    a, b = float(s.iloc[-1 - barras]), float(s.iloc[-1])
    if taxa:
        return b - a                       # pontos percentuais
    return (b / a - 1) * 100 if a > 0 else None


def medir(s: pd.Series, unidade: str) -> dict:
    """Tudo o que a tela mostra de UMA série diária (sem buracos: NaN fora)."""
    s = s.dropna()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    if len(s) < 30:
        return {"ok": False, "motivo": "histórico curto"}
    taxa = unidade == "taxa"
    v = float(s.iloc[-1])
    out = {"ok": True, "ultimo": v, "data": s.index[-1].strftime("%Y-%m-%d"), "taxa": taxa,
           "var_1m": _variacao(s, 21, taxa), "var_3m": _variacao(s, 63, taxa), "var_1a": _variacao(s, 252, taxa)}
    for nome, (n, k) in HORIZONTES.items():
        mm = s.rolling(n, min_periods=n).mean()
        m, incl = float(mm.iloc[-1]), float(mm.iloc[-1] - mm.iloc[-1 - k]) if len(mm) > k else float("nan")
        out[nome] = _estado(v, m, incl)
        out[f"mm_{n}"] = m if np.isfinite(m) else None
    mm200 = out.get("mm_200")
    out["dist_mm200"] = None if mm200 is None else ((v - mm200) if taxa else ((v / mm200 - 1) * 100 if mm200 > 0 else None))
    est = _estados_longo(s)
    if est.iloc[-1] != "sem_dado":
        mudou = np.flatnonzero(est.to_numpy() != est.iloc[-1])
        inicio = mudou[-1] + 1 if len(mudou) else 0
        out["desde"] = s.index[inicio].strftime("%Y-%m-%d")
        out["barras_no_estado"] = int(len(s) - inicio)
    # mini gráfico: o último ano, ~60 pontos, com a média de 200
    ano = s.iloc[-260:]
    mm_ano = s.rolling(200, min_periods=200).mean().iloc[-260:]
    passo = max(1, len(ano) // PONTOS_MINI)
    sel = list(range(len(ano) - 1, -1, -passo))[::-1]
    out["mini"] = [[ano.index[i].strftime("%Y-%m-%d"), float(ano.iloc[i]),
                    float(mm_ano.iloc[i]) if np.isfinite(mm_ano.iloc[i]) else None] for i in sel]
    return out


def leitura(itens: list[dict]) -> dict:
    """Conta os itens de lado definido pelo estado de LONGO prazo (não é previsão nem recomendação)."""
    apetite, aversao, transicao = [], [], []
    for it in itens:
        if not it.get("ok") or not it.get("risco"):
            continue
        e = it.get("longo")
        if e == "transicao":
            transicao.append(it["nome"])
        elif e in ("alta", "baixa"):
            lado = it["risco"] * (1 if e == "alta" else -1)
            (apetite if lado > 0 else aversao).append(it["nome"])
    total = len(apetite) + len(aversao) + len(transicao)
    if not total:
        return {"total": 0, "texto": "sem dados para a leitura do conjunto."}
    if len(apetite) >= 2 * max(1, len(aversao)) and len(apetite) > total / 2:
        texto = "A maioria das peças está do lado de APETITE A RISCO (bolsa, crédito, dólar e cripto apontando para o mesmo lado)."
    elif len(aversao) >= 2 * max(1, len(apetite)) and len(aversao) > total / 2:
        texto = "A maioria das peças está do lado de AVERSÃO A RISCO."
    else:
        texto = "Quadro MISTO: as peças não apontam para o mesmo lado."
    return {"total": total, "apetite": apetite, "aversao": aversao, "transicao": transicao, "texto": texto}
