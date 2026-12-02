"""Catálogo de setups clássicos e avaliação de todos sobre um ativo.

As regras são as PÚBLICAS de cada autor (livros e artigos conhecidos), escritas na
linguagem de `regras`. Cada setup roda dos dois lados (compra e venda espelhada) e
o conjunto inteiro passa pela correção de Benjamini-Hochberg: testar 40+ variações
num ativo e ficar com a "melhor" sem corrigir é o jeito mais curto de se enganar.

Aplicado a ações dos EUA e cripto, sem empresas da B3.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import backtest as bt
from . import regras

FAMILIAS = {
    "tendencia": "Seguir tendência",
    "rompimento": "Rompimento",
    "reversao": "Reversão / sobrevenda",
    "candle": "Padrão de candle",
}

CATALOGO: list[dict] = [
    # ------------------------------------------------------------ seguir tendência
    {"id": "larry_91", "nome": "9.1", "autor": "Larry Williams", "familia": "tendencia",
     "descricao": "A MME de 9 vira para cima: compra no rompimento da máxima do candle da virada (a ordem acompanha "
                  "o candle seguinte enquanto a média sobe), stop na mínima, sai quando a média vira para baixo.",
     "spec": {"condicoes": ["mme(9) vira_cima"],
              "entrada": {"tipo": "stop", "nivel": "maxima", "manter": ["mme(9) sobe"]},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "saida": ["mme(9) vira_baixo"]}},
    {"id": "larry_92", "nome": "9.2", "autor": "Larry Williams", "familia": "tendencia",
     "descricao": "Com a MME de 9 subindo, um candle fecha abaixo da mínima do anterior: compra no rompimento da "
                  "máxima dele, stop na mínima, sai quando a média vira para baixo.",
     "spec": {"condicoes": ["mme(9) sobe", "fechamento < minima[1]"],
              "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "saida": ["mme(9) vira_baixo"]}},
    {"id": "larry_93", "nome": "9.3", "autor": "Larry Williams", "familia": "tendencia",
     "descricao": "Com a MME de 9 subindo, dois fechamentos seguidos em queda: compra no rompimento da máxima, "
                  "stop na mínima, sai quando a média vira para baixo.",
     "spec": {"condicoes": ["mme(9) sobe", "fechamento < fechamento[1]", "fechamento[1] < fechamento[2]"],
              "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "saida": ["mme(9) vira_baixo"]}},
    {"id": "cruz_9_21", "nome": "Cruzamento de médias 9 × 21", "autor": "clássico", "familia": "tendencia",
     "descricao": "A MME de 9 cruza para cima a de 21: compra na abertura seguinte; sai no cruzamento contrário.",
     "spec": {"condicoes": ["mme(9) cruza_acima mme(21)"], "saida": ["mme(9) cruza_abaixo mme(21)"]}},
    {"id": "cruz_50_200", "nome": "Cruz dourada 50 × 200", "autor": "clássico", "familia": "tendencia",
     "descricao": "A média simples de 50 cruza para cima a de 200: compra; sai no cruzamento contrário. "
                  "Poucos sinais por década — o veredito costuma ser 'poucas operações'.",
     "spec": {"condicoes": ["mms(50) cruza_acima mms(200)"], "saida": ["mms(50) cruza_abaixo mms(200)"]}},
    {"id": "macd_zero", "nome": "MACD histograma cruzando o zero", "autor": "Gerald Appel", "familia": "tendencia",
     "descricao": "O histograma do MACD (12, 26, 9) passa de negativo para positivo: compra; sai quando volta a "
                  "ficar negativo.",
     "spec": {"condicoes": ["macd_hist cruza_acima 0"], "saida": ["macd_hist cruza_abaixo 0"]}},
    {"id": "hilo", "nome": "HiLo Activator", "autor": "Robert Krausz", "familia": "tendencia",
     "descricao": "O HiLo de 8 vira para alta (fechamento acima da média das máximas): compra; sai quando vira "
                  "para baixa.",
     "spec": {"condicoes": ["hilo_dir(8) cruza_acima 0"], "saida": ["hilo_dir(8) cruza_abaixo 0"]}},
    {"id": "ponto_continuo", "nome": "Ponto contínuo", "autor": "clássico", "familia": "tendencia",
     "descricao": "Com a MME de 21 subindo, o candle toca a média e fecha acima dela: compra no rompimento da "
                  "máxima, stop na mínima, alvo de 2× o risco.",
     "spec": {"condicoes": ["mme(21) sobe", "minima <= mme(21)", "fechamento > mme(21)"],
              "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "alvo": {"tipo": "r", "mult": 2}}},
    # ------------------------------------------------------------ rompimento
    {"id": "donchian_20", "nome": "Rompimento de 20 dias", "autor": "Richard Donchian / Tartarugas (sistema 1)",
     "familia": "rompimento",
     "descricao": "Fecha acima da maior máxima das 20 barras anteriores: compra; sai ao fechar abaixo da menor "
                  "mínima das 10 anteriores.",
     "spec": {"condicoes": ["fechamento > max(20)[1]"], "saida": ["fechamento < min(10)[1]"]}},
    {"id": "tartaruga_55", "nome": "Canal de 55 dias", "autor": "Tartarugas (sistema 2) / Van K. Tharp",
     "familia": "rompimento",
     "descricao": "Fecha acima da maior máxima das 55 barras anteriores: compra, stop de 2 ATR; sai ao fechar "
                  "abaixo da menor mínima das 20 anteriores.",
     "spec": {"condicoes": ["fechamento > max(55)[1]"], "stop": {"tipo": "atr", "mult": 2, "n": 20},
              "saida": ["fechamento < min(20)[1]"]}},
    {"id": "rompe_4_stop_13", "nome": "Rompimento de 4 barras, stop na mínima de 13", "autor": "clássico",
     "familia": "rompimento",
     "descricao": "Ordem de compra sempre na maior máxima das últimas 4 barras; o stop sobe junto com a menor "
                  "mínima das últimas 13. Só sai pelo stop.",
     "spec": {"condicoes": ["sempre"], "entrada": {"tipo": "stop", "nivel": "max(4)"},
              "stop": {"tipo": "nivel", "nivel": "min(13)", "movel": True}}},
    {"id": "rompe_10_alvo_5", "nome": "Máxima de 10 barras, alvo de 5%", "autor": "clássico", "familia": "rompimento",
     "descricao": "Compra no rompimento da maior máxima das últimas 10 barras, stop curto na mínima do candle de "
                  "sinal, alvo de 5%.",
     "spec": {"condicoes": ["sempre"], "entrada": {"tipo": "stop", "nivel": "max(10)"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "alvo": {"tipo": "pct", "valor": 5}}},
    # ------------------------------------------------------------ reversão / sobrevenda
    {"id": "ifr2_connors", "nome": "IFR 2 acima da média de 200", "autor": "Larry Connors", "familia": "reversao",
     "descricao": "Em tendência de alta (fechamento acima da MMS 200), o IFR de 2 fecha abaixo de 10: compra na "
                  "abertura; sai ao fechar acima da MMS de 5.",
     "spec": {"condicoes": ["fechamento > mms(200)", "ifr(2) < 10"], "saida": ["fechamento > mms(5)"]}},
    {"id": "ifr2_max2", "nome": "IFR 2 com alvo na máxima de 2 barras", "autor": "variação popular",
     "familia": "reversao",
     "descricao": "IFR de 2 abaixo de 25: compra na abertura; vende na maior máxima das 2 barras anteriores ou "
                  "após 7 barras.",
     "spec": {"condicoes": ["ifr(2) < 25"], "alvo": {"tipo": "nivel", "nivel": "max(2)"}, "max_barras": 7}},
    {"id": "duplo_7", "nome": "Duplo 7", "autor": "Larry Connors", "familia": "reversao",
     "descricao": "Acima da MMS 200, fecha na mínima de 7 fechamentos: compra; sai ao fechar na máxima de 7.",
     "spec": {"condicoes": ["fechamento > mms(200)", "fechamento <= fmin(7)"], "saida": ["fechamento >= fmax(7)"]}},
    {"id": "ifr14_30", "nome": "IFR 14 saindo da sobrevenda", "autor": "Welles Wilder", "familia": "reversao",
     "descricao": "O IFR de 14 cruza 30 para cima: compra; sai acima de 70 ou após 20 barras.",
     "spec": {"condicoes": ["ifr(14) cruza_acima 30"], "saida": ["ifr(14) > 70"], "max_barras": 20}},
    {"id": "bollinger", "nome": "Fecha abaixo da Bollinger, sai na média", "autor": "John Bollinger",
     "familia": "reversao",
     "descricao": "Fecha abaixo da banda inferior (20, 2 desvios): compra; sai ao fechar acima da média de 20.",
     "spec": {"condicoes": ["fechamento < bb_inf(20,2)"], "saida": ["fechamento > mms(20)"]}},
    {"id": "estocastico", "nome": "Estocástico lento virando abaixo de 20", "autor": "George Lane",
     "familia": "reversao",
     "descricao": "%K lento (14) cruza o %D para cima com o %D abaixo de 20: compra; sai com %K acima de 80 ou "
                  "após 15 barras.",
     "spec": {"condicoes": ["estoc(14) cruza_acima estoc_d(14)", "estoc_d(14) < 20"], "saida": ["estoc(14) > 80"],
              "max_barras": 15}},
    {"id": "williams_r", "nome": "Williams %R sobrevendido", "autor": "Larry Williams", "familia": "reversao",
     "descricao": "%R de 10 abaixo de −80: compra; sai acima de −20 ou após 10 barras.",
     "spec": {"condicoes": ["williams(10) < -80"], "saida": ["williams(10) > -20"], "max_barras": 10}},
    # ------------------------------------------------------------ padrões de candle
    {"id": "setup_123", "nome": "123", "autor": "clássico", "familia": "candle",
     "descricao": "Três candles com o do meio fazendo a mínima mais baixa: compra no rompimento da máxima do "
                  "terceiro, stop na mínima do candle do meio, alvo de 2× o risco.",
     "spec": {"condicoes": ["padrao 123"], "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima[1]"}, "alvo": {"tipo": "r", "mult": 2}}},
    {"id": "pfr", "nome": "PFR — preço de fechamento de reversão", "autor": "clássico", "familia": "candle",
     "descricao": "Mínima abaixo das duas anteriores e fechamento acima do anterior: compra no rompimento da "
                  "máxima, stop na mínima, alvo de 2× o risco.",
     "spec": {"condicoes": ["padrao pfr"], "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "alvo": {"tipo": "r", "mult": 2}}},
    {"id": "inside_bar", "nome": "Inside bar, alvo de 2× a amplitude", "autor": "clássico", "familia": "candle",
     "descricao": "Candle dentro do anterior: compra no rompimento da máxima dele, stop na mínima, alvo de 200% "
                  "da amplitude do candle.",
     "spec": {"condicoes": ["padrao inside_bar"], "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "alvo": {"tipo": "amplitude", "mult": 2}}},
    {"id": "key_reversal", "nome": "Key reversal", "autor": "clássico", "familia": "candle",
     "descricao": "Faz mínima nova e fecha acima da máxima anterior: compra na abertura, stop na mínima, alvo de "
                  "2× o risco.",
     "spec": {"condicoes": ["padrao key_reversal"], "stop": {"tipo": "nivel", "nivel": "minima"},
              "alvo": {"tipo": "r", "mult": 2}}},
    {"id": "martelo_200", "nome": "Martelo acima da média de 200", "autor": "clássico", "familia": "candle",
     "descricao": "Martelo (sombra inferior ≥ 2× o corpo) com o fechamento acima da MMS 200: compra no rompimento "
                  "da máxima, stop na mínima, alvo de 2× o risco.",
     "spec": {"condicoes": ["padrao martelo", "fechamento > mms(200)"], "entrada": {"tipo": "stop", "nivel": "maxima"},
              "stop": {"tipo": "nivel", "nivel": "minima"}, "alvo": {"tipo": "r", "mult": 2}}},
]
POR_ID = {s["id"]: s for s in CATALOGO}
LADOS = ("compra", "venda")
AQUECIMENTO = 260  # barras antes do período testado, para as médias longas existirem


def catalogo_publico() -> list[dict]:
    return [{k: s[k] for k in ("id", "nome", "autor", "familia", "descricao", "spec")} for s in CATALOGO]


def reamostrar(df: pd.DataFrame, escala: str, cripto: bool) -> pd.DataFrame:
    if escala == "diario":
        return df
    regra = "W-SUN" if cripto else "W-FRI"
    return df.resample(regra).agg({"open": "first", "high": "max", "low": "min", "close": "last",
                                   "volume": "sum"}).dropna()


def janela(df: pd.DataFrame, anos: int) -> tuple[pd.DataFrame, int]:
    """Recorta os últimos `anos` + aquecimento; devolve (df, índice onde o teste começa)."""
    corte = df.index[-1] - pd.DateOffset(years=anos)
    inicio = int(np.searchsorted(df.index.values, np.datetime64(corte)))
    a = max(0, inicio - AQUECIMENTO)
    return df.iloc[a:], inicio - a


def avaliar_todos(df: pd.DataFrame, inicio: int, custo: float, especiais: list[dict] | None = None) -> dict:
    """Roda o catálogo nos dois lados, aplica o teste contra o acaso e a correção BH."""
    itens = especiais or CATALOGO
    precos = {lado: regras.Precos.de(df, lado) for lado in LADOS}
    linhas, resultados, pvals = [], {}, {}
    for s in itens:
        spec = bt.validar_spec(s["spec"])
        for lado in LADOS:
            res = bt.simular(df, spec, lado, custo, inicio, precos[lado])
            m = bt.metricas(res, df.index)
            t = bt.teste_acaso(res, df, lado)
            chave = f"{s['id']}:{lado}"
            pvals[chave] = t["p_valor"] if m["operacoes"] >= bt.MIN_POR_METADE else 1.0
            resultados[chave] = res
            linhas.append({"chave": chave, "id": s["id"], "nome": s["nome"], "autor": s["autor"],
                           "familia": s["familia"], "lado": lado, **m, "teste": t})
    q = bt.benjamini_hochberg(pvals)
    for ln in linhas:
        ln["teste"]["q_valor"] = q[ln["chave"]]
        ln["veredito"], ln["motivo"] = bt.veredito(ln["operacoes"], q[ln["chave"]], ln["teste"]["estavel"],
                                                   ln["expectativa"], ln["retorno_total"])
    return {"linhas": linhas, "resultados": resultados, "n_testes": len(pvals)}


def hoje(linhas: list[dict], resultados: dict, indice: pd.DatetimeIndex) -> dict:
    """O que está armado para a próxima barra e o que está em operação agora."""
    por = {ln["chave"]: ln for ln in linhas}
    armados, abertas = [], []
    for chave, res in resultados.items():
        ln = por[chave]
        base = {"chave": chave, "id": ln["id"], "nome": ln["nome"], "lado": ln["lado"], "veredito": ln["veredito"]}
        if res["armado"] and res["armado"]["sinal_i"] == len(indice) - 1:
            a = res["armado"]
            armados.append({**base, **{k: a[k] for k in ("tipo", "nivel", "stop", "alvo", "referencia")}})
        if res["aberta"]:
            a = res["aberta"]
            abertas.append({**base, "desde": indice[a["entrada_i"]].strftime("%Y-%m-%d"),
                            **{k: a[k] for k in ("preco_entrada", "stop", "alvo", "retorno", "barras", "sair_na_abertura")}})
    ordem = {"vantagem": 0, "sem_vantagem": 1, "poucas": 2}
    armados.sort(key=lambda x: (ordem[x["veredito"]], x["nome"]))
    abertas.sort(key=lambda x: (ordem[x["veredito"]], x["nome"]))
    return {"data_sinal": indice[-1].strftime("%Y-%m-%d"), "armados": armados, "em_operacao": abertas}
