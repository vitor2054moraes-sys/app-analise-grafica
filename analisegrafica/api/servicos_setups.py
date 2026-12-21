"""Setups e backtest (sessão 5).

Arquivo próprio (e não mais linhas em `servicos.py`, que a revisão do ECC apontou como grande demais — achado 4.4).

- `setups`/`setup_detalhe`: o catálogo de setups avaliado contra a taxa-base, com a correção dos testes juntos;
- `setup_testar`: o laboratório de um modelo do usuário (um teste só, com aviso na tela);
- `setups_catalogo`: o catálogo público + o vocabulário da linguagem de regras.

`_periodo_aberto`/`so_fechados` (ler o sinal só no FECHAMENTO) ficam no `servicos`: são compartilhados por liquidez e
medo e conferidos nos testes. Os ajudantes do núcleo (`ativo`, `_diario`, `so_fechados`, `_tempos`) são chamados por
`servicos.X` de propósito, para o monkeypatch dos testes continuar valendo aqui.
"""
from __future__ import annotations

import pandas as pd

from ..analise import backtest as bt, regras, setups as an_setups
from ..ativos import Ativo
from . import servicos
from .servicos import limpo, memo_ttl

ESCALAS_SETUP = ("diario", "semanal")
ANOS_SETUP = (2, 5, 10)
REGRAS_EXECUCAO = [
    "O sinal é lido no fechamento do candle; a ordem vale a partir do candle seguinte.",
    "Entrada 'stop' compra quando a máxima passa o nível (com gap, na abertura); 'abertura' compra na abertura.",
    "Stop e alvo: gap além do nível executa na abertura; se os dois cabem no mesmo candle, conta o stop.",
    "Saída por sinal: na abertura seguinte. Saída por tempo: no fechamento da barra N.",
    "Uma operação por vez, 100% do capital, sem alavancagem; custo descontado na entrada e na saída.",
    "Venda = a mesma regra no preço espelhado (ex.: 'IFR(2) < 10' vira IFR(2) > 90).",
    "Vantagem só se bater a taxa-base (corrigido pelos testes juntos), nas duas metades e com lucro após custos.",
]


def _parametros_setup(a: Ativo, escala: str, anos: int, custo: float | None) -> tuple[str, int, float]:
    if escala not in ESCALAS_SETUP:
        raise ValueError(f"escala deve ser uma de {ESCALAS_SETUP}")
    if int(anos) not in ANOS_SETUP:
        raise ValueError(f"anos deve ser um de {ANOS_SETUP}")
    c = servicos.custo_padrao(a) if custo is None else float(custo)
    if not 0 <= c <= 2:
        raise ValueError("custo por lado: 0% a 2%")
    return escala, int(anos), round(c, 4)


def _ohlc_setup(a: Ativo, escala: str, anos: int) -> tuple[pd.DataFrame, int]:
    dia = servicos.so_fechados(servicos._diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    df = servicos.so_fechados(an_setups.reamostrar(dia, escala, a.eh_cripto), a)
    d, i0 = an_setups.janela(df, anos)
    if len(d) - i0 < 30:
        raise ValueError("histórico curto demais para esse período")
    return d, i0


@memo_ttl(900)
def _setups_avaliados(t: str, escala: str, anos: int, custo: float) -> dict:
    a = servicos.ativo(t)
    d, i0 = _ohlc_setup(a, escala, anos)
    r = an_setups.avaliar_todos(d, i0, custo / 100)
    return {"df": d, "inicio": i0, **r}


def _periodo_testado(d: pd.DataFrame, i0: int) -> dict:
    return {"de": d.index[i0].strftime("%Y-%m-%d"), "ate": d.index[-1].strftime("%Y-%m-%d"), "barras": len(d) - i0}


def setups(texto: str, escala: str = "diario", anos: int = 10, custo: float | None = None) -> dict:
    a = servicos.ativo(texto)
    escala, anos, custo = _parametros_setup(a, escala, anos, custo)
    r = _setups_avaliados(a.ticker, escala, anos, custo)
    d, i0 = r["df"], r["inicio"]
    bh = bt.buy_and_hold(d, i0)
    return limpo({
        "ticker": a.ticker, "escala": escala, "anos": anos, "custo": custo, "custo_padrao": servicos.custo_padrao(a),
        "periodo": _periodo_testado(d, i0), "n_testes": r["n_testes"], "linhas": r["linhas"],
        "buy_and_hold": {k: v for k, v in bh.items() if k != "curva"},
        "hoje": an_setups.hoje(r["linhas"], r["resultados"], d.index),
        "regras_execucao": REGRAS_EXECUCAO,
    })


def _detalhe(a: Ativo, d: pd.DataFrame, i0: int, res: dict, linha: dict, escala: str) -> dict:
    t = servicos._tempos(d.index, False)
    bh = bt.buy_and_hold(d, i0)
    curva = res["curva"][i0:]
    ops = [bt.operacao_dict(o, d.index) | {"t_entrada": t[o.entrada_i], "t_saida": t[o.saida_i]}
           for o in res["operacoes"]]
    aberta = res["aberta"]
    if aberta:
        aberta = {**aberta, "desde": d.index[aberta["entrada_i"]].strftime("%Y-%m-%d"), "t_entrada": t[aberta["entrada_i"]]}
    return limpo({
        "ticker": a.ticker, "escala": escala, "linha": linha, "periodo": _periodo_testado(d, i0),
        "buy_and_hold": {k: v for k, v in bh.items() if k != "curva"},
        "curva": [{"time": t[i0 + k], "setup": float(v), "buy_and_hold": float(b)}
                  for k, (v, b) in enumerate(zip(curva, bh["curva"]))],
        "velas": [{"time": t[i], "open": float(o), "high": float(h), "low": float(lo), "close": float(c)}
                  for i, (o, h, lo, c) in enumerate(zip(d["open"], d["high"], d["low"], d["close"])) if i >= i0],
        "operacoes": ops, "aberta": aberta,
    })


def setup_detalhe(texto: str, id_: str, lado: str, escala: str = "diario", anos: int = 10,
                  custo: float | None = None) -> dict:
    a = servicos.ativo(texto)
    if id_ not in an_setups.POR_ID:
        raise LookupError(f"setup desconhecido: {id_}")
    if lado not in an_setups.LADOS:
        raise ValueError("lado deve ser 'compra' ou 'venda'")
    escala, anos, custo = _parametros_setup(a, escala, anos, custo)
    r = _setups_avaliados(a.ticker, escala, anos, custo)
    chave = f"{id_}:{lado}"
    linha = next(ln for ln in r["linhas"] if ln["chave"] == chave)
    s = an_setups.POR_ID[id_]
    out = _detalhe(a, r["df"], r["inicio"], r["resultados"][chave], linha, escala)
    out["setup"] = {k: s[k] for k in ("id", "nome", "autor", "familia", "descricao", "spec")}
    out["custo"], out["anos"], out["n_testes"] = custo, anos, r["n_testes"]
    return out


def setup_testar(texto: str, spec: dict, lado: str, escala: str = "diario", anos: int = 10,
                 custo: float | None = None) -> dict:
    """Laboratório: um modelo do usuário. Um teste só — sem correção, com aviso na tela."""
    a = servicos.ativo(texto)
    if lado not in an_setups.LADOS:
        raise ValueError("lado deve ser 'compra' ou 'venda'")
    escala, anos, custo = _parametros_setup(a, escala, anos, custo)
    spec = bt.validar_spec(spec)
    d, i0 = _ohlc_setup(a, escala, anos)
    res = bt.simular(d, spec, lado, custo / 100, i0)
    m = bt.metricas(res, d.index)
    teste = bt.teste_acaso(res, d, lado)
    teste["q_valor"] = teste["p_valor"]
    veredito, motivo = bt.veredito(m["operacoes"], teste["p_valor"], teste["estavel"], m["expectativa"],
                                   m["retorno_total"], corrigido=False)
    linha = {"chave": f"laboratorio:{lado}", "id": "laboratorio", "nome": "Meu modelo", "autor": "você",
             "familia": "", "lado": lado, **m, "teste": teste, "veredito": veredito, "motivo": motivo}
    out = _detalhe(a, d, i0, res, linha, escala)
    out["setup"] = {"id": "laboratorio", "nome": "Meu modelo", "autor": "você", "familia": "", "descricao": "",
                    "spec": spec}
    out["custo"], out["anos"], out["n_testes"] = custo, anos, 1
    return out


def setups_catalogo() -> dict:
    return limpo({"setups": an_setups.catalogo_publico(), "familias": an_setups.FAMILIAS,
                  "vocabulario": regras.vocabulario(), "regras_execucao": REGRAS_EXECUCAO,
                  "escalas": ESCALAS_SETUP, "anos": ANOS_SETUP})
