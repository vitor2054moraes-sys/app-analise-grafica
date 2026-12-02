"""Setups (sessão 05): linguagem das regras, execução barra a barra, nada olha o futuro,
venda espelhada, teste contra o acaso e anatomia (sazonalidade). Sem internet."""
import numpy as np
import pandas as pd
import pytest

from analisegrafica.analise import anatomia, backtest as bt, regras, setups


def _passeio(n=2600, semente=7, deriva=0.0003, vol=0.015, inicio="2016-01-04"):
    rng = np.random.default_rng(semente)
    r = rng.normal(deriva, vol, n)
    c = 100 * np.exp(np.cumsum(r))
    o = c * np.exp(rng.normal(0, vol / 3, n))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, vol / 2, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, vol / 2, n)))
    idx = pd.bdate_range(inicio, periods=n)
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": 1e6}, index=idx)


def _barras(linhas):
    """[(o,h,l,c), ...] → DataFrame diário."""
    idx = pd.bdate_range("2024-01-01", periods=len(linhas))
    return pd.DataFrame(linhas, columns=["open", "high", "low", "close"], index=idx).assign(volume=1.0)


# ------------------------------------------------------------------ linguagem
def test_linguagem_aceita_e_recusa():
    assert regras.condicao("mme(9) cruza acima de mme(21)").op == "cruza_acima"
    assert regras.condicao("MME(9) vira para cima").op == "vira_cima"
    assert regras.condicao("bb_inf(20, 2) > fechamento").a.args == (20, 2)
    assert regras.condicao("padrão pfr").padrao == "pfr"
    assert regras.condicao("sempre").tipo == "sempre"
    for ruim in ("__import__('os').system('x') > 1", "foo(3) > 1", "ifr(999) < 10", "ifr(2) <", "padrao xyz",
                 "mms(10)[9999] > 1"):
        with pytest.raises(regras.ErroRegra):
            regras.condicao(ruim)


def test_spec_invalida_explica():
    with pytest.raises(regras.ErroRegra, match="saída"):
        bt.validar_spec({"condicoes": ["ifr(2) < 10"]})
    with pytest.raises(regras.ErroRegra, match="stop"):
        bt.validar_spec({"condicoes": ["sempre"], "alvo": {"tipo": "r", "mult": 2}})
    for s in setups.CATALOGO:
        bt.validar_spec(s["spec"])  # o catálogo inteiro é válido


def test_espelho_da_venda():
    df = _passeio(400)
    compra, venda = regras.Precos.de(df, "compra"), regras.Precos.de(df, "venda")
    ok = lambda a, b: np.allclose(a, b, equal_nan=True)
    assert ok(venda.serie("ifr(2)"), 100 - compra.serie("ifr(2)"))
    assert ok(venda.serie("estoc(14)"), 100 - compra.serie("estoc(14)"))
    assert ok(venda.serie("williams(10)"), -100 - compra.serie("williams(10)"))
    assert ok(venda.serie("bb_sup(20,2)"), -compra.serie("bb_inf(20,2)"))
    assert ok(venda.serie("max(20)"), -compra.serie("min(20)"))
    assert ok(venda.serie("hilo_dir(8)"), -compra.serie("hilo_dir(8)"))
    assert ok(venda.serie("atr(14)"), compra.serie("atr(14)"))
    assert (venda.avaliar("padrao pfr") == _pfr_de_venda(df)).all()


def _pfr_de_venda(df):
    h, c = df["high"].to_numpy(), df["close"].to_numpy()
    h1, h2, c1 = np.r_[np.nan, h[:-1]], np.r_[np.nan, np.nan, h[:-2]], np.r_[np.nan, c[:-1]]
    with np.errstate(invalid="ignore"):
        return (h > h1) & (h > h2) & (c < c1) & ~np.isnan(h2)


# ------------------------------------------------------------------ execução
def test_stop_de_entrada_gap_e_pessimismo():
    spec = bt.validar_spec({"condicoes": ["padrao inside_bar"], "entrada": {"tipo": "stop", "nivel": "maxima"},
                            "stop": {"tipo": "nivel", "nivel": "minima"}, "alvo": {"tipo": "pct", "valor": 5}})
    # 1: mãe, 2: inside bar (sinal; entrada 10,5 / stop 9,5), 3: rompe e bate stop E alvo no mesmo candle
    df = _barras([(10, 11, 9, 10), (10, 11, 9, 10), (10, 10.5, 9.5, 10), (10, 11.2, 9.0, 10)])
    op = bt.simular(df, spec, custo=0)["operacoes"][0]
    assert (op.preco_entrada, op.preco_saida, op.motivo) == (10.5, 9.5, "stop")  # pessimista
    # gap: abre acima do nível → compra na abertura; alvo 5% acima da entrada real
    df = _barras([(10, 11, 9, 10), (10, 11, 9, 10), (10, 10.5, 9.5, 10), (11, 11.4, 10.8, 11.2),
                  (11.2, 11.6, 11.1, 11.5)])
    op = bt.simular(df, spec, custo=0)["operacoes"][0]
    assert op.preco_entrada == 11 and op.motivo == "alvo" and op.preco_saida == pytest.approx(11.55)


def test_saida_por_sinal_na_abertura_seguinte_e_por_tempo_no_fechamento():
    df = _barras([(10, 10, 10, 10), (10, 11, 9, 9), (9.5, 12, 9, 11), (12, 13, 11, 12), (13, 14, 12, 13)])
    spec = bt.validar_spec({"condicoes": ["fechamento < fechamento[1]"], "saida": ["fechamento > fechamento[1]"]})
    op = bt.simular(df, spec, custo=0)["operacoes"][0]
    assert (op.entrada_i, op.preco_entrada, op.saida_i, op.preco_saida, op.motivo) == (2, 9.5, 3, 12, "sinal")
    spec = bt.validar_spec({"condicoes": ["fechamento < fechamento[1]"], "max_barras": 2})
    op = bt.simular(df, spec, custo=0)["operacoes"][0]
    assert (op.saida_i, op.preco_saida, op.motivo, op.barras) == (3, 12, "tempo", 2)


def test_gap_alem_do_stop_cancela_a_entrada():
    # sinal no candle 2 (stop na mínima 9,5); o candle 3 abre em 9,0, já abaixo do stop: não entra
    df = _barras([(10, 10, 10, 10), (10, 10.2, 9.8, 10), (10, 10.1, 9.5, 9.6), (9.0, 9.4, 8.8, 9.2),
                  (9.2, 9.3, 9.0, 9.1)])
    spec = bt.validar_spec({"condicoes": ["fechamento < fechamento[1]"], "stop": {"tipo": "nivel", "nivel": "minima"},
                            "alvo": {"tipo": "r", "mult": 2}})
    r = bt.simular(df, spec, custo=0)
    assert all(o.entrada_i != 3 for o in r["operacoes"])
    assert r["aberta"]["entrada_i"] == 4  # o candle 3 dá sinal novo; a entrada válida é no 4 (abre acima do stop 8,8)


def test_custo_de_ida_e_volta():
    df = _barras([(10, 10, 10, 10), (10, 11, 9, 9), (10, 12, 9, 11), (11, 13, 11, 12), (12, 14, 12, 13)])
    spec = bt.validar_spec({"condicoes": ["fechamento < fechamento[1]"], "max_barras": 2})
    op = bt.simular(df, spec, custo=0.001)["operacoes"][0]
    assert op.retorno == pytest.approx(0.2)
    assert op.liquido == pytest.approx(0.999 ** 2 * 1.2 - 1)


def test_venda_espelhada_ganha_quando_cai():
    # na venda, "fechamento > fechamento[1]" é o espelho: dispara quando o fechamento CAI
    df = _barras([(10, 10, 10, 10), (10, 10.2, 9.6, 9.8), (10, 10.1, 9, 9.2), (9, 9.1, 8, 8.1)])
    spec = bt.validar_spec({"condicoes": ["fechamento > fechamento[1]"], "max_barras": 2})
    op = bt.simular(df, spec, "venda", custo=0)["operacoes"][0]
    assert op.preco_entrada == 10 and op.preco_saida == pytest.approx(8.1)
    assert op.retorno == pytest.approx(0.19)  # (10 − 8,1) / 10


def test_backtest_nao_olha_o_futuro():
    df = _passeio(900)
    corte = 600
    for s in setups.CATALOGO:
        spec = bt.validar_spec(s["spec"])
        for lado in setups.LADOS:
            curto = bt.simular(df.iloc[:corte], spec, lado, 0.0005)["operacoes"]
            longo = bt.simular(df, spec, lado, 0.0005)["operacoes"]
            fechadas = [o for o in longo if o.saida_i < corte - 1]
            assert curto[: len(fechadas)] == fechadas, f"{s['id']} {lado} mudou com dados futuros"


# ------------------------------------------------------------------ contra o acaso
def test_passeio_aleatorio_nao_tem_vantagem():
    df, i0 = setups.janela(_passeio(), 9)
    r = setups.avaliar_todos(df, i0, 0.0005)
    assert r["n_testes"] == 2 * len(setups.CATALOGO)
    assert [ln["chave"] for ln in r["linhas"] if ln["veredito"] == "vantagem"] == []


def test_vantagem_plantada_e_detectada():
    df = _passeio(2600, semente=3, deriva=0.0)
    c = df["close"].to_numpy().copy()
    rng = np.random.default_rng(1)
    r = np.diff(np.log(c), prepend=np.log(c[0]))
    for i in range(20, len(r) - 3, 12):  # queda forte seguida de 2 dias de alta: o IFR(2) despenca e o preço volta
        r[i] = -0.05
        r[i + 1] = r[i + 2] = 0.02 + rng.normal(0, 0.002)
    c = 100 * np.exp(np.cumsum(r))
    df = df.assign(close=c, open=np.r_[c[0], c[:-1]], high=np.maximum(np.r_[c[0], c[:-1]], c) * 1.002,
                   low=np.minimum(np.r_[c[0], c[:-1]], c) * 0.998)
    plantado = {"id": "plantado", "nome": "plantado", "autor": "teste", "familia": "reversao",
                "spec": {"condicoes": ["ifr(2) < 5"], "max_barras": 2}}
    d, i0 = setups.janela(df, 9)
    res = setups.avaliar_todos(d, i0, 0.0005, especiais=[plantado] + setups.CATALOGO[:5])
    ln = next(x for x in res["linhas"] if x["chave"] == "plantado:compra")
    assert ln["veredito"] == "vantagem", ln["motivo"]
    assert ln["teste"]["q_valor"] < 0.01 and ln["teste"]["estavel"]


def test_veredito_exige_ganhar_dinheiro():
    assert bt.veredito(10, 0.001, True, 0.01)[0] == "poucas"
    assert bt.veredito(100, 0.001, True, 0.01)[0] == "vantagem"
    cod, motivo = bt.veredito(100, 0.001, True, -0.002)
    assert cod == "sem_vantagem" and "perde dinheiro" in motivo
    assert bt.veredito(100, 0.001, False, 0.01)[0] == "sem_vantagem"
    # média positiva mas acumulado negativo (arrasto da volatilidade): não é vantagem
    assert bt.veredito(100, 0.001, True, 0.0007, -0.25)[0] == "sem_vantagem"
    assert "teste único" in bt.veredito(100, 0.001, True, 0.01, 0.5, corrigido=False)[1]


def test_armado_para_o_proximo_candle():
    df = _barras([(10, 11, 9, 10)] * 3 + [(10, 10.5, 9.5, 10)])  # último candle é inside bar
    r = setups.avaliar_todos(df, 0, 0.0, especiais=[setups.POR_ID["inside_bar"]])
    h = setups.hoje(r["linhas"], r["resultados"], df.index)
    a = next(x for x in h["armados"] if x["lado"] == "compra")
    assert (a["tipo"], a["nivel"], a["stop"], a["alvo"]) == ("stop", 10.5, 9.5, pytest.approx(12.5))


# ------------------------------------------------------------------ anatomia
def test_anatomia_calibrada_no_acaso_e_acha_padrao_plantado():
    # no acaso, "algum mês/dia em destaque" deve ser raro (a correção controla a taxa em ~10%)
    falsos = 0
    for semente in range(40):
        a = anatomia.analisar(_passeio(2600, semente=semente), cripto=False)
        falsos += bool(a["meses"]["destaques"] or a["dias"]["destaques"])
    assert falsos <= 6, f"{falsos}/40 passeios aleatórios com destaque"
    assert {ln["rotulo"] for ln in a["dias"]["linhas"]} == {"seg", "ter", "qua", "qui", "sex"}
    df = _passeio(2600, semente=11)
    c = df["close"].to_numpy().copy()
    r = np.diff(np.log(c), prepend=np.log(c[0]))
    r[df.index.dayofweek == 0] += 0.004  # segundas sobem mais
    df = df.assign(close=100 * np.exp(np.cumsum(r)))
    dias = anatomia.analisar(df, cripto=False)["dias"]
    seg = next(ln for ln in dias["linhas"] if ln["rotulo"] == "seg")
    assert "seg" in dias["destaques"] and seg["diferenca"] > 0 and seg["q_valor"] < 0.01
