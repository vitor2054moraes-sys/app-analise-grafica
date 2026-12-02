"""Valor de mercado por setor (sessão 06): lista, variação no período e soma por setor. Sem internet."""
import numpy as np
import pandas as pd
import pytest

from conftest import APP
from analisegrafica.analise import valor_mercado as an
from analisegrafica.dados import valor_mercado as dd


def _linha(sym, nome, cap, setor="Technology"):
    return {"symbol": sym, "name": nome, "marketCap": str(cap), "lastsale": "$10.00", "sector": setor,
            "industry": "X", "country": "United States"}


def test_lista_une_classes_e_tira_warrant_e_preferencial(monkeypatch):
    linhas = [
        _linha("GOOGL", "Alphabet Inc. Class A Common Stock", 3.6e12),
        _linha("GOOG", "Alphabet Inc. Class C Capital Stock", 3.6e12),
        _linha("BRK/B", "Berkshire Hathaway Inc. Class B Common Stock", 1.3e12, "Finance"),
        _linha("BRK/A", "Berkshire Hathaway Inc. Class A Common Stock", 1.3e12, "Finance"),
        _linha("OXY.WS", "Occidental Petroleum Corporation Warrants", 5e10, "Energy"),
        _linha("HBANP", "Huntington Bancshares Incorporated Depositary Shares Each Representing a 1/40th Interest "
                        "in a Share of Series I Preferred Stock", 2.5e10, "Finance"),
        _linha("XOM", "Exxon Mobil Corporation Common Stock", 5e11, "Energy"),
        _linha("ZZZ", "Empresa sem valor", "", ""),
    ]
    monkeypatch.setattr(dd.cache, "memo", lambda chave, horas, f: {"linhas": linhas, "sessao": "2026-11-20"})
    df = dd.lista(10)
    assert df["ticker"].tolist() == ["GOOGL", "BRK-B", "XOM"]


def _fech():
    idx = pd.bdate_range("2025-01-02", periods=300)
    return pd.DataFrame({
        "SOBE": np.linspace(100, 150, 300),     # +50%
        "CAI": np.linspace(100, 80, 300),       # −20%
        "NOVA": [np.nan] * 200 + list(np.linspace(10, 12, 100)),  # estreou no meio
    }, index=idx)


def test_variacao_do_periodo_e_quem_estreou_depois():
    f = _fech()
    v, ini, fim = an.variacoes(f, "1d")
    assert v["SOBE"] == pytest.approx(150 / f["SOBE"].iloc[-2] - 1) and fim == f.index[-1]
    v, ini, fim = an.variacoes(f, "1a")
    assert ini <= fim - pd.DateOffset(years=1)
    assert v["SOBE"] > 0 > v["CAI"] and np.isnan(v["NOVA"])     # sem preço no início: fica de fora
    v, ini, _ = an.variacoes(f, "10a")
    assert ini is None and v.isna().all()                        # histórico curto demais


def test_soma_por_setor_pondera_pelo_valor_e_nao_pela_media():
    lista = pd.DataFrame([
        {"ticker": "GRANDE", "nome": "Grande", "setor": "Technology", "industria": "", "pais": "", "valor_mercado": 900.0},
        {"ticker": "PEQ", "nome": "Pequena", "setor": "Technology", "industria": "", "pais": "", "valor_mercado": 100.0},
        {"ticker": "PETRO", "nome": "Petro", "setor": "Energy", "industria": "", "pais": "", "valor_mercado": 50.0},
    ])
    var = pd.Series({"GRANDE": -0.10, "PEQ": 1.00, "PETRO": np.nan})
    r = an.por_setor(lista, var)
    tec = r["setores"][0]
    assert tec["nome"] == "Tecnologia" and [a["ticker"] for a in tec["acoes"]] == ["PEQ", "GRANDE"]
    inicio = 900 / 0.9 + 100 / 2.0
    assert tec["variacao"] == pytest.approx(1000 / inicio - 1)  # ≈ −4,8%, não a média (+45%)
    assert tec["variacao_usd"] == pytest.approx(1000 - inicio)
    assert (tec["sobem"], tec["caem"]) == (1, 1)
    ene = r["setores"][1]
    assert ene["variacao"] is None and ene["sem_dado"] == 1 and r["total"]["sem_dado"] == 1


def test_api_valor_de_mercado_para_cliente(cli_cliente, monkeypatch):
    from analisegrafica.api import servicos

    lista = pd.DataFrame([{"ticker": "SOBE", "nome": "Sobe", "setor": "Technology", "industria": "", "pais": "",
                           "valor_mercado": 150.0}, {"ticker": "CAI", "nome": "Cai", "setor": "Energy", "industria": "",
                                                     "pais": "", "valor_mercado": 80.0}])
    monkeypatch.setattr(dd, "lista", lambda n=500: lista)
    monkeypatch.setattr(dd, "fechamentos_e_fatores", lambda t, longo, lote=None: (_fech()[["SOBE", "CAI"]], None))
    servicos.valor_mercado.limpar()
    r = cli_cliente.get("/api/mercado/valor?periodo=1a")
    assert r.status_code == 200
    d = r.json()
    assert {s["nome"] for s in d["setores"]} == {"Tecnologia", "Energia"} and "número de ações de hoje" in d["nota"]
    assert cli_cliente.get("/api/mercado/valor?periodo=2a").status_code == 422
    servicos.valor_mercado.limpar()


# ------------------------------------------------------------------ por tipo de ativo (sessão 11) e "Outros" (sessão 12)
def _lista_screener():
    return pd.DataFrame([
        {"ticker": "BIG", "nome": "Big Tech", "setor": "Technology", "industria": "Computer Software", "pais": "", "valor_mercado": 900.0, "var_1d": 0.01},
        {"ticker": "PLDX", "nome": "Galpões", "setor": "Real Estate", "industria": "Real Estate Investment Trusts", "pais": "", "valor_mercado": 300.0, "var_1d": 0.0},
        {"ticker": "OIL", "nome": "Petróleo", "setor": "Energy", "industria": "Oil", "pais": "", "valor_mercado": 200.0, "var_1d": -0.02},
        {"ticker": "NOVO", "nome": "REIT sem perfil", "setor": "Real Estate", "industria": "Real Estate Investment Trusts", "pais": "", "valor_mercado": 50.0, "var_1d": 0.0},
    ])


def test_acoes_e_reits_ficam_separados_e_reit_usa_o_subtipo(monkeypatch):
    from analisegrafica.dados import catalogo, precos

    monkeypatch.setattr(dd, "lista", lambda n=500: _lista_screener())
    monkeypatch.setattr(precos, "perfil", lambda t: {"industria": "REIT - Industrial"} if t == "PLDX" else None)
    u = catalogo.universo_valor("acoes")
    assert list(u["detalhe"]["ticker"]) == ["BIG", "OIL"] and u["outros"].empty
    reits = catalogo.universo_valor("reits")["detalhe"]
    assert dict(zip(reits["ticker"], reits["setor"])) == {"PLDX": "Industrial (galpões)", "NOVO": "Subtipo não informado"}


def test_o_resto_das_acoes_vai_para_outros_e_nao_some(monkeypatch):
    from analisegrafica.dados import catalogo

    monkeypatch.setattr(dd, "lista", lambda n=500: _lista_screener())
    monkeypatch.setitem(catalogo.N_VALOR, "acoes", 1)
    u = catalogo.universo_valor("acoes")
    assert list(u["detalhe"]["ticker"]) == ["BIG"] and list(u["outros"]["ticker"]) == ["OIL"]
    assert u["precificar"] == ["OIL"] and u["outros"]["var_1d"].iloc[0] == -0.02


def test_etfs_e_renda_fixa_vem_do_mesmo_universo_e_se_separam_pelo_nome(monkeypatch):
    from analisegrafica.dados import catalogo, precos

    universo = [{"ticker": f"E{i}", "nome": f"Equity Fund {i}", "valor": 1000.0 - i, "var_1d": 0.01, "var_1a": 0.1} for i in range(23)]
    universo += [{"ticker": "TLT", "nome": "iShares 20+ Year Treasury Bond ETF", "valor": 500.0, "var_1d": 0.0, "var_1a": -0.05},
                 {"ticker": "JPST", "nome": "JPMorgan Ultra-Short Income ETF", "valor": 400.0, "var_1d": 0.0, "var_1a": 0.0}]
    monkeypatch.setattr(catalogo, "_universo_etf", lambda: universo)
    monkeypatch.setattr(precos, "tamanho", lambda t: {"valor": 1.0, "campo": "totalAssets", "categoria": "Large Blend"})
    etfs = catalogo.universo_valor("etfs")
    assert len(etfs["detalhe"]) == 20 and list(etfs["outros"]["ticker"]) == ["E20", "E21", "E22"]
    assert set(etfs["detalhe"]["setor"]) == {"Ações EUA: índice amplo"}            # categoria do Yahoo → grupo
    rf = catalogo.universo_valor("renda_fixa")
    assert list(rf["detalhe"]["ticker"]) == ["TLT", "JPST"] and rf["outros"].empty
    assert rf["detalhe"].set_index("ticker").loc["TLT", "setor"] == "Tesouro longo"   # lista fixa vence a categoria


def test_screener_fora_cai_para_a_lista_fixa_e_avisa_quem_ficou_de_fora(monkeypatch):
    from analisegrafica.dados import catalogo, precos

    def falha():
        raise RuntimeError("screener fora")

    monkeypatch.setattr(catalogo, "_universo_etf", falha)
    monkeypatch.setattr(precos, "tamanho", lambda t: None if t == "TLT" else {"valor": 10.0, "campo": "totalAssets", "categoria": "C"})
    u = catalogo.universo_valor("renda_fixa")
    assert u["fora"] == ["TLT"] and u["outros"].empty and "lista fixa" in u["universo"]
    assert u["detalhe"].set_index("ticker").loc["SGOV", "setor"] == "Caixa (até 1 ano)"


def test_stablecoins_e_moedas_embrulhadas_ficam_fora():
    from analisegrafica.dados import catalogo

    assert catalogo.representa_outra("USDT", "Tether", 1.0)
    assert catalogo.representa_outra("DAI", "Dai", 0.999)
    assert catalogo.representa_outra("WBTC", "Wrapped Bitcoin", 90000.0)
    assert catalogo.representa_outra("STETH", "Lido Staked ETH", 3000.0)
    assert not catalogo.representa_outra("BTC", "Bitcoin", 90000.0)
    assert not catalogo.representa_outra("XRP", "XRP", 1.01)          # perto de US$ 1, mas não é dólar
    # sessão 23: dólar que rende e derivados com nome próprio (vistos no Rastreador em 26/11/2026)
    refs = {"BTC": 60433.0, "ETH": 1690.0, "SOL": 140.0}
    assert catalogo.representa_outra("SYRUPUSDC", "syrupUSDC", 1.20, refs)
    assert catalogo.representa_outra("AETHWETH", "Aave Ethereum WETH", 1696.0, refs)
    assert catalogo.representa_outra("UNIBTC", "Universal BTC", 60917.0, refs)
    assert catalogo.representa_outra("TETH", "Treehouse ETH", 1800.0, refs)
    assert not catalogo.representa_outra("ETH", "Ethereum", 1690.0, refs)       # a própria moeda fica
    assert not catalogo.representa_outra("ETHFI", "ether.fi", 0.9, refs)        # tem ETH no nome, mas não vale um ETH
    assert not catalogo.representa_outra("BCH", "Bitcoin Cash", 300.0, refs)
    assert catalogo.representa_outra("U39120", "United Stables", 0.9992, refs)


def test_todo_ativo_das_listas_fixas_tem_grupo():
    from analisegrafica.dados import catalogo

    for lista, grupos in ((catalogo.CRIPTOS, catalogo.GRUPO_CRIPTO), (catalogo.ETFS, catalogo.GRUPO_ETF),
                          (catalogo.RENDA_FIXA, catalogo.GRUPO_RENDA_FIXA)):
        assert {t for t, _ in lista} == set(grupos)  # ninguém cai em "Outros" e nenhum grupo sobra


def test_api_valor_por_tipo_com_outros(cli_cliente, monkeypatch):
    from analisegrafica.api import servicos
    from analisegrafica.dados import catalogo

    det = pd.DataFrame([{"ticker": "SOBE", "nome": "Sobe", "setor": "Pagamentos", "industria": "", "pais": "", "valor_mercado": 150.0},
                        {"ticker": "CAI", "nome": "Cai", "setor": "Memecoins", "industria": "", "pais": "", "valor_mercado": 80.0}])
    out = pd.DataFrame([{"ticker": "NOVA", "nome": "Nova", "setor": "", "industria": "", "pais": "", "valor_mercado": 30.0,
                         "var_1d": np.nan, "var_1a": np.nan},
                        {"ticker": "SEMP", "nome": "Sem preço", "setor": "", "industria": "", "pais": "", "valor_mercado": 10.0,
                         "var_1d": np.nan, "var_1a": np.nan}])
    monkeypatch.setattr(catalogo, "universo_valor", lambda tipo: {"detalhe": det, "outros": out, "precificar": ["NOVA"],
                                                                   "fora": ["XYZ-USD"], "universo": "teste"})
    monkeypatch.setattr(dd, "fechamentos_e_fatores", lambda t, longo, lote=None: (_fech()[[x for x in t if x in _fech().columns]], None))
    servicos.valor_mercado.limpar()
    d = cli_cliente.get("/api/mercado/valor?periodo=1m&tipo=criptos").json()
    assert d["tipo"] == "criptos" and d["agrupado_por"] == "categoria" and d["fora"] == ["XYZ-USD"] and "XYZ-USD" in d["nota"]
    bloco = next(s for s in d["setores"] if s.get("outros"))
    assert bloco["n"] == 2 and bloco["valor_mercado"] == 40 and bloco["acoes"] == []
    assert bloco["cobertura"] == pytest.approx(30 / 40)                  # SEMP só entra no valor
    assert d["total"]["valor_mercado"] == pytest.approx(150 + 80 + 30 + 10)  # "Outros" NÃO some do total
    v = an.variacoes(_fech()[["SOBE", "CAI", "NOVA"]], "1m")[0]           # soma dos valores, não média das %
    assert d["total"]["variacao"] == pytest.approx(
        (150 + 80 + 30) / (150 / (1 + v["SOBE"]) + 80 / (1 + v["CAI"]) + 30 / (1 + v["NOVA"])) - 1)
    o = cli_cliente.get("/api/mercado/valor/outros?periodo=1m&tipo=criptos").json()
    assert [x["ticker"] for x in o["itens"]] == ["NOVA", "SEMP"] and o["itens"][1]["variacao"] is None
    assert cli_cliente.get("/api/mercado/valor?periodo=1a&tipo=b3").status_code == 422
    servicos.valor_mercado.limpar()


def test_base_de_fechamentos_incremental(monkeypatch):
    """Sessões 11 e 14: um lote por vez; quem está em dia sai do disco; quem venceu baixa só as últimas barras
    (emendadas e conferidas); quem teve o passado mudado (desdobramento) ou é novo baixa a janela inteira."""
    guardado = {}
    monkeypatch.setattr(dd.cache, "ler", lambda chave, horas=None: guardado.get(chave))
    monkeypatch.setattr(dd.cache, "gravar", lambda chave, obj: guardado.__setitem__(chave, obj))
    monkeypatch.setattr(dd.time, "sleep", lambda s: None)
    relogio = {"t": 1_000_000.0}
    monkeypatch.setattr(dd.time, "time", lambda: relogio["t"])
    dias = pd.bdate_range("2025-01-01", periods=300)
    serie = {t: pd.Series(np.linspace(10, 20, 300) * (k + 1), index=dias) for k, t in enumerate("ABCD")}
    pedidos = []

    def baixar(tickers, longo, inicio=None):
        pedidos.append((sorted(tickers), inicio is not None))
        ate = dias[-1] if relogio["t"] > 1_000_000 else dias[-20]       # o "hoje" anda
        idx = dias[(dias <= ate) & ((dias >= inicio) if inicio is not None else True)]
        return pd.DataFrame({t: serie[t].loc[idx] for t in tickers}, index=idx), pd.DataFrame()

    monkeypatch.setattr(dd, "_baixar_lote", baixar)
    c = dd.fechamentos(["A", "B"], longo=False)
    assert pedidos == [(["A", "B"], False)] and c.index[-1] == dias[-20]
    dd.fechamentos(["A", "B"], longo=False)
    assert len(pedidos) == 1                                             # em dia: nada baixado
    relogio["t"] += 5 * 3600                                             # venceu (4 h)
    serie["B"] = serie["B"] * 2                                          # B teve "desdobramento": o passado mudou
    c = dd.fechamentos(["A", "B", "C"], longo=False)
    assert pedidos[1] == (["A", "B"], True)                              # só o pedaço novo dos vencidos
    assert sorted(pedidos[2][0]) == ["B", "C"] and pedidos[2][1] is False  # B (passado mudou) e C (novo): inteiros
    assert c.index[-1] == dias[-1] and c.loc[c.index[0], "B"] == pytest.approx(serie["B"].loc[c.index[0]])  # B inteiro, já dobrado
    assert c["A"].equals(serie["A"].loc[c.index])                        # A emendado sem buraco nem duplicata


def test_base_de_fechamentos_tudo_vazio_vira_erro(monkeypatch):
    monkeypatch.setattr(dd.cache, "ler", lambda chave, horas=None: None)
    monkeypatch.setattr(dd.cache, "gravar", lambda chave, obj: None)
    monkeypatch.setattr(dd.time, "sleep", lambda s: None)
    monkeypatch.setattr(dd, "_baixar_lote", lambda t, longo, inicio=None: (pd.DataFrame(), pd.DataFrame()))
    with pytest.raises(dd.FonteIndisponivel):
        dd.fechamentos(["A", "B"], longo=False)


def test_fonte_fora_vira_503_com_mensagem(cli_cliente, monkeypatch):
    """Sessão 12: sem internet o lote vinha vazio e a tela recebia um 500 genérico."""
    from analisegrafica.api import servicos

    monkeypatch.setattr(dd, "lista", lambda n=500: pd.DataFrame([{"ticker": "SOBE", "nome": "Sobe", "setor": "Technology",
                                                                   "industria": "", "pais": "", "valor_mercado": 1.0}]))
    monkeypatch.setattr(dd, "_baixar_lote", lambda t, longo: (pd.DataFrame(), pd.DataFrame()))
    monkeypatch.setattr(dd.cache, "ler", lambda chave, horas=None: None)
    monkeypatch.setattr(dd.time, "sleep", lambda s: None)
    servicos.valor_mercado.limpar()
    r = cli_cliente.get("/api/mercado/valor?periodo=1d&tipo=acoes")
    assert r.status_code == 503 and "tente de novo" in r.json()["erro"]
    servicos.valor_mercado.limpar()


def test_data_do_screener_vem_do_proprio_screener(monkeypatch):
    """Sessão 15: o screener da Nasdaq é de FIM DE DIA (às 19h de NY do dia 24 ainda trazia o dia 23). A data vem do
    "as of" dele, lido antes e depois do download; se mudou no meio, fica sem data e a variação dele não é usada.
    Até a sessão 14 a data vinha do relógio e rotulava o pregão anterior como o de hoje."""
    assert dd._data_asof("Last price as of Nov 23, 2026") == "2026-11-23"
    assert dd._data_asof("Last price as of Sept. 5, 2027") == "2027-09-05"
    assert dd._data_asof("sem data") is None and dd._data_asof(None) is None
    asof = iter(["Nov 23, 2026", "Nov 23, 2026", "Nov 23, 2026", "Nov 24, 2026"])

    class Resposta:
        def __init__(self, j):
            self.j = j

        def raise_for_status(self):
            pass

        def json(self):
            return self.j

    def get(url, params=None, **kw):
        if params.get("download"):
            return Resposta({"data": {"rows": [_linha("XOM", "Exxon Mobil Corporation Common Stock", 5e11, "Energy")
                                               | {"pctchange": "1.5%"}]}})
        return Resposta({"data": {"asof": "Last price as of " + next(asof)}})

    monkeypatch.setattr(dd.http, "get", get)
    monkeypatch.setattr(dd.cache, "memo", lambda chave, horas, f: f())
    df = dd.lista(10)
    assert df.loc[0, "data_1d"] == "2026-11-23" and df.loc[0, "var_1d"] == pytest.approx(0.015)
    assert dd.lista(10).loc[0, "data_1d"] is None                        # trocou de pregão no meio do download


def test_pregao_anterior_pula_fim_de_semana_e_feriado_da_bolsa():
    ant = lambda d: (pd.Timestamp(d) - dd.PREGAO).strftime("%Y-%m-%d")  # noqa: E731
    assert ant("2026-11-24") == "2026-11-23" and ant("2026-11-23") == "2026-11-20"
    assert ant("2026-11-27") == "2026-11-25"      # dia seguinte ao de Ação de Graças
    assert ant("2026-04-06") == "2026-04-02"      # Sexta-feira Santa: a bolsa fecha (não é feriado federal)
    assert ant("2026-07-06") == "2026-07-02"      # 4 de julho no sábado: fecha na sexta, dia 3
    assert ant("2027-06-21") == "2027-06-17"      # Juneteenth no sábado: fecha na sexta, dia 18
    assert ant("2026-10-13") == "2026-10-12"      # Columbus Day: feriado federal, mas a bolsa abre


def _cot(sym, preco, anterior, data="2026-11-24"):
    hora = pd.Timestamp(f"{data} 15:00", tz="America/New_York").timestamp()
    return {"symbol": sym, "regularMarketPrice": preco, "regularMarketPreviousClose": anterior,
            "regularMarketTime": int(hora)}


def test_cotacoes_em_lote_pedem_so_as_paginas_necessarias(monkeypatch):
    monkeypatch.setattr(dd, "POR_PAGINA", 2)
    paginas = [[_cot("A", 10, 9), _cot("B", 20, 19)], [_cot("C", 30, 29), {"symbol": "SEMPRECO"}], [_cot("E", 5, 5)]]
    pedidos = []

    def pagina(lote, inicio):
        pedidos.append(inicio)
        return paginas[inicio // 2] if inicio // 2 < len(paginas) else []

    monkeypatch.setattr(dd, "_pagina", pagina)
    relogio = {"t": 1e9}
    monkeypatch.setattr(dd.time, "time", lambda: relogio["t"])
    assert set(dd.cotacoes("acoes", ["A"])) == {"A"} and pedidos == [0]
    assert dd.cotacoes("acoes", ["A", "C"])["C"] == {"data": "2026-11-24", "preco": 30.0, "anterior": 29.0,
                                                    "minima": None, "maxima": None}
    assert pedidos == [0, 2]
    assert dd.cotacoes("acoes", ["SEMPRECO"]) == {} and pedidos == [0, 2]      # já veio (sem preço): não pede de novo
    assert set(dd.cotacoes("acoes")) == {"A", "B", "C", "E"} and pedidos == [0, 2, 4]   # a 3ª página veio incompleta
    assert dd.cotacoes("acoes", ["XX"]) == {} and pedidos == [0, 2, 4]          # a lista acabou: não insiste
    assert dd.variacao_do_dia("acoes", "2026-11-24")["A"] == pytest.approx(10 / 9 - 1)
    relogio["t"] += dd.COTACOES_TTL_S + 1

    def fora(lote, inicio):
        raise RuntimeError("fonte fora")

    monkeypatch.setattr(dd, "_pagina", fora)
    assert dd.cotacoes("acoes", ["A"]) == {}                                   # fonte fora: segue pelo download


def test_barra_do_dia_pela_cotacao_em_lote_e_conferencia_pelo_download(monkeypatch):
    """Sessão 15: a cotação vira a barra do dia SÓ se encadeia (pregão anterior e fechamento anterior batem); quem não
    encadeia segue pelo download (a cada 4 h); em até 7 dias o download troca a barra da cotação pelo fechamento
    oficial — e isso não conta como "passado mudou" (não baixa a janela inteira)."""
    guardado = {}
    monkeypatch.setattr(dd.cache, "ler", lambda chave, horas=None: guardado.get(chave))
    monkeypatch.setattr(dd.cache, "gravar", lambda chave, obj: guardado.__setitem__(chave, obj))
    monkeypatch.setattr(dd.time, "sleep", lambda s: None)
    t0 = pd.Timestamp("2026-11-24 13:00", tz="UTC").timestamp()
    relogio = {"t": t0}
    monkeypatch.setattr(dd.time, "time", lambda: relogio["t"])
    dias = pd.bdate_range(end="2026-11-24", periods=280)
    serie = {t: pd.Series(np.linspace(10, 20, 280) * (k + 1), index=dias) for k, t in enumerate("ABCD")}
    serie["C"].loc["2026-11-23"] = np.nan                       # C ficou sem a barra de ontem (buraco)
    ate = {"d": pd.Timestamp("2026-11-23")}
    pedidos = []

    def baixar(tickers, longo, inicio=None):
        pedidos.append((sorted(tickers), inicio is not None))
        idx = dias[(dias <= ate["d"]) & ((dias >= inicio) if inicio is not None else True)]
        return pd.DataFrame({t: serie[t].loc[idx] for t in tickers}, index=idx), pd.DataFrame()

    monkeypatch.setattr(dd, "_baixar_lote", baixar)
    ontem = {t: serie[t].loc["2026-11-23"] for t in "ABD"}
    oficial_a = serie["A"].loc["2026-11-24"]
    monkeypatch.setattr(dd, "_pagina", lambda lote, inicio: [] if inicio else [
        _cot("A", oficial_a * 1.01, ontem["A"]),                # encadeia (preço do meio do pregão: 1% fora do fechamento)
        _cot("B", 99.0, ontem["B"] / 2),                        # "desdobramento": o fechamento anterior não bate
        _cot("C", 50.0, 40.0)])                                 # C: buraco na base; D: sem cotação
    dd.fechamentos(list("ABCD"), longo=False, lote="acoes")
    assert pedidos == [(list("ABCD"), False)]                   # base nova: janela inteira pelo download
    relogio["t"] = t0 + 15 * 60                                 # 15 min depois
    c = dd.fechamentos(list("ABCD"), longo=False, lote="acoes")
    assert len(pedidos) == 1                                    # nenhum download: A pela cotação; B, C, D ainda em dia
    hoje = pd.Timestamp("2026-11-24")
    assert c.loc[hoje, "A"] == pytest.approx(oficial_a * 1.01) and c.loc[hoje, ["B", "C", "D"]].isna().all()
    assert guardado["fech_base_13m"]["provisorio"] == {"A": "2026-11-24"}
    relogio["t"] = t0 + 5 * 3600                                # 5 h: B, C e D venceram (4 h); A segue pela cotação
    ate["d"] = hoje
    dd.fechamentos(list("ABCD"), longo=False, lote="acoes")
    assert pedidos[1:] == [(["B", "C", "D"], True)]             # só o pedaço novo, e só de quem não encadeou
    relogio["t"] = t0 + 8 * 86400                               # 8 dias: hora de conferir a barra da cotação de A
    c = dd.fechamentos(list("ABCD"), longo=False, lote="acoes")
    assert pedidos[2] == (list("ABCD"), True) and len(pedidos) == 3   # A conferido pelo pedaço novo, sem janela inteira
    assert c.loc[hoje, "A"] == pytest.approx(oficial_a) and guardado["fech_base_13m"]["provisorio"] == {}


def test_screener_so_entra_se_for_do_mesmo_pregao(cli_cliente, monkeypatch):
    from analisegrafica.api import servicos
    from analisegrafica.dados import catalogo

    fim = _fech().index[-1].strftime("%Y-%m-%d")
    det = pd.DataFrame([{"ticker": "SOBE", "nome": "Sobe", "setor": "Technology", "industria": "", "pais": "", "valor_mercado": 100.0}])
    out = pd.DataFrame([
        {"ticker": "MESMO", "nome": "Mesmo pregão", "setor": "", "industria": "", "pais": "", "valor_mercado": 10.0,
         "var_1d": 0.05, "var_1a": np.nan, "data_1d": fim},
        {"ticker": "VELHO", "nome": "Pregão anterior", "setor": "", "industria": "", "pais": "", "valor_mercado": 10.0,
         "var_1d": 0.05, "var_1a": np.nan, "data_1d": "2001-01-01"},
        {"ticker": "COTA", "nome": "Pela cotação em lote", "setor": "", "industria": "", "pais": "", "valor_mercado": 10.0,
         "var_1d": np.nan, "var_1a": np.nan, "data_1d": None},
    ])
    monkeypatch.setattr(catalogo, "universo_valor", lambda tipo: {"detalhe": det, "outros": out, "precificar": [],
                                                                   "fora": [], "universo": "teste"})
    monkeypatch.setattr(dd, "fechamentos_e_fatores", lambda t, longo, lote=None: (_fech()[["SOBE"]], None))
    lotes = []

    def do_dia(lote, data):
        lotes.append(lote)
        return pd.Series({"COTA": 0.02, "VELHO": 0.09}) if data == fim else pd.Series(dtype=float)

    monkeypatch.setattr(dd, "variacao_do_dia", do_dia)
    servicos.valor_mercado.limpar()
    o = cli_cliente.get("/api/mercado/valor/outros?periodo=1d&tipo=acoes").json()
    var = {i["ticker"]: i["variacao"] for i in o["itens"]}
    # VELHO: a cotação em lote do mesmo pregão vale mais que o screener de fim de dia de outro pregão
    assert var == {"MESMO": pytest.approx(0.05), "VELHO": pytest.approx(0.09), "COTA": pytest.approx(0.02)}
    assert o["grupo"]["cobertura"] == pytest.approx(1.0) and lotes == ["acoes"]
    servicos.valor_mercado.limpar()


def test_emendar_historico_confere_o_passado():
    from analisegrafica.dados import precos

    idx = pd.bdate_range("2026-01-01", periods=30)
    velho = pd.DataFrame({"close": np.arange(30.0) + 100}, index=idx)
    novo = pd.DataFrame({"close": np.arange(25.0, 35.0) + 100}, index=pd.bdate_range(idx[25], periods=10))
    junto = precos.emendar_historico(velho, novo)
    assert len(junto) == 35 and junto.index.is_unique and junto["close"].iloc[-1] == 134
    ajustado = novo.copy()
    ajustado["close"] *= 0.99                       # um dividendo reajustou o passado: não emenda
    assert precos.emendar_historico(velho, ajustado) is None


# ------------------------------------------------------------------ sessão 15: retorno total (dividendos e juros)
def _com_dividendo():
    """Preço 100 que cai para 98 na data ex de um dividendo de 2 (dia 20): o investidor não perdeu nada."""
    idx = pd.bdate_range("2026-01-05", periods=40)
    fech = pd.DataFrame({"PAGA": [100.0] * 20 + [98.0] * 20, "NAOPAGA": np.linspace(50, 55, 40)}, index=idx)
    fator = pd.DataFrame({"PAGA": [0.98] * 20 + [1.0] * 20, "NAOPAGA": [1.0] * 40}, index=idx)   # Adj Close ÷ Close
    return fech, fator


def test_retorno_total_soma_o_dividendo_ao_preco():
    fech, fator = _com_dividendo()
    var = an.variacoes(fech, "1m")[0]
    rt = an.retornos_totais(fech, fator, "1m")
    assert var["PAGA"] == pytest.approx(-0.02) and rt["PAGA"] == pytest.approx(0.0)      # a queda era o dividendo
    assert rt["NAOPAGA"] == pytest.approx(var["NAOPAGA"])                                 # sem dividendo: igual ao preço
    assert an.retornos_totais(fech, None, "1m").isna().all()                              # sem fator: sem dado (cripto)
    lista = pd.DataFrame([{"ticker": "PAGA", "nome": "Paga", "setor": "Real Estate", "industria": "", "pais": "",
                           "valor_mercado": 98.0},
                          {"ticker": "NAOPAGA", "nome": "Não paga", "setor": "Real Estate", "industria": "", "pais": "",
                           "valor_mercado": 55.0}])
    r = an.por_setor(lista, var, rt)
    s = r["setores"][0]
    ini = {"PAGA": 98 / (1 + var["PAGA"]), "NAOPAGA": 55 / (1 + var["NAOPAGA"])}         # pesos: valor no início
    esperado = (ini["PAGA"] * (1 + rt["PAGA"]) + ini["NAOPAGA"] * (1 + rt["NAOPAGA"])) / sum(ini.values()) - 1
    assert s["retorno_total"] == pytest.approx(esperado) and r["total"]["retorno_total"] == pytest.approx(esperado)
    assert s["retorno_total"] > s["variacao"] and s["retorno_total_cobertura"] == pytest.approx(1.0)
    assert {a["ticker"]: a["retorno_total"] for a in s["acoes"]}["PAGA"] == pytest.approx(0.0)
    o = an.outros(lista, var, None)
    assert o["grupo"]["retorno_total"] is None and o["itens"][0]["retorno_total"] is None


def test_dividendo_novo_reescala_o_fator_do_passado():
    """O ajuste do Yahoo é relativo à última data: um dividendo novo multiplica todo o passado pelo mesmo número."""
    idx = pd.bdate_range("2026-01-05", periods=30)
    velho = pd.DataFrame({"X": 1.0}, index=idx[:20])                       # baixado antes do dividendo
    novo = pd.DataFrame({"X": [0.97] * 7 + [1.0] * 6}, index=idx[17:])     # pedaço novo: data ex no 8º dia dele
    f = dd._emendar_fator(velho, novo)
    assert list(f.index) == list(idx) and f.loc[idx[0], "X"] == pytest.approx(0.97)   # passado reescalado
    assert f.loc[idx[-1], "X"] == pytest.approx(1.0)


def test_base_guarda_o_fator_e_a_base_antiga_ganha_aos_poucos(monkeypatch):
    guardado = {}
    monkeypatch.setattr(dd.cache, "ler", lambda chave, horas=None: guardado.get(chave))
    monkeypatch.setattr(dd.cache, "gravar", lambda chave, obj: guardado.__setitem__(chave, obj))
    monkeypatch.setattr(dd.time, "sleep", lambda s: None)
    relogio = {"t": pd.Timestamp("2026-11-24 13:00", tz="UTC").timestamp()}
    monkeypatch.setattr(dd.time, "time", lambda: relogio["t"])
    dias = pd.bdate_range(end="2026-11-20", periods=250)
    pedidos = []

    def baixar(tickers, longo, inicio=None):
        pedidos.append((sorted(tickers), inicio is not None))
        idx = dias[(dias >= inicio)] if inicio is not None else dias
        c = pd.DataFrame({t: np.linspace(10, 20, len(dias))[-len(idx):] for t in tickers}, index=idx)
        fator = pd.DataFrame({t: 0.99 for t in tickers}, index=idx).where(pd.Series(idx < dias[-30], index=idx), 1.0, axis=0)
        return c, fator

    monkeypatch.setattr(dd, "_baixar_lote", baixar)
    # base de antes da sessão 15: preços sem fator de dividendo
    guardado["fech_base_13m"] = {"df": pd.DataFrame({t: np.linspace(10, 20, 250) for t in "ABC"}, index=dias),
                                 "quando": {t: relogio["t"] for t in "ABC"}}
    monkeypatch.setattr(dd, "MIGRAR_FATOR_POR_VEZ", 2)
    c, f = dd.fechamentos_e_fatores(list("ABC"), longo=False)
    assert pedidos == [(["A", "B"], False)]                                # 2 por vez, janela inteira
    assert f["A"].iloc[0] == pytest.approx(0.99) and f["C"].isna().all() and f.index.equals(c.index)
    c, f = dd.fechamentos_e_fatores(list("ABC"), longo=False)
    assert pedidos[1] == (["C"], False) and f["C"].iloc[-1] == pytest.approx(1.0)
    dd.fechamentos(list("ABC"), longo=False)
    assert len(pedidos) == 2                                               # todos com fator: nada mais a migrar
    assert set(guardado["fech_base_13m"]["fator"].columns) == {"A", "B", "C"}


def test_api_mostra_retorno_total_e_cripto_fica_sem(cli_cliente, monkeypatch):
    from analisegrafica.api import servicos
    from analisegrafica.dados import catalogo

    fech, fator = _com_dividendo()

    def fechamentos(t, longo, lote=None):
        c = fech[[x for x in t if x in fech.columns]].copy()
        return c, fator.reindex(columns=c.columns)

    det = pd.DataFrame([{"ticker": "PAGA", "nome": "Paga", "setor": "Real Estate", "industria": "", "pais": "",
                         "valor_mercado": 98.0}])
    monkeypatch.setattr(catalogo, "universo_valor", lambda tipo: {"detalhe": det, "outros": pd.DataFrame(columns=catalogo.COLUNAS_OUTROS),
                                                                   "precificar": [], "fora": [], "universo": "teste"})
    monkeypatch.setattr(dd, "fechamentos_e_fatores", fechamentos)
    servicos.valor_mercado.limpar()
    d = cli_cliente.get("/api/mercado/valor?periodo=1m&tipo=reits").json()
    assert d["com_retorno_total"] is True and d["total"]["variacao"] == pytest.approx(-0.02)
    assert d["total"]["retorno_total"] == pytest.approx(0.0) and "RETORNO TOTAL" in d["nota"]
    assert d["setores"][0]["acoes"][0]["retorno_total"] == pytest.approx(0.0)
    d = cli_cliente.get("/api/mercado/valor?periodo=1m&tipo=criptos").json()
    assert d["com_retorno_total"] is False and d["total"]["retorno_total"] is None
    servicos.valor_mercado.limpar()


def test_retorno_total_do_grupo_mede_os_mesmos_ativos_da_variacao():
    """Quem ainda não tem o ajuste de dividendos entra só com o preço (piso): antes, o "com dividendos" podia sair
    ABAIXO do preço só por ser medido sobre outro conjunto (visto na tela: −2,24% contra −2,22%)."""
    lista = pd.DataFrame([{"ticker": t, "nome": t, "setor": "X", "industria": "", "pais": "", "valor_mercado": v}
                          for t, v in (("COM", 50.0), ("SEM", 50.0))])
    var = pd.Series({"COM": 0.0, "SEM": -0.10})
    rt = pd.Series({"COM": 0.01, "SEM": np.nan})                          # SEM: base ainda sem o ajuste
    t = an.por_setor(lista, var, rt)["total"]
    assert t["retorno_total"] >= t["variacao"] and t["retorno_total_cobertura"] == pytest.approx(0.5)
    ini = {"COM": 50.0, "SEM": 50 / 0.9}
    assert t["retorno_total"] == pytest.approx((ini["COM"] * 1.01 + ini["SEM"] * 0.9) / sum(ini.values()) - 1)


def test_sem_barra_hoje_e_sem_dado_nao_zero():
    """Revisão ECC (sessão 22): o Yahoo não devolveu a barra de hoje de um ativo → NaN (sem dado), não 0,00%."""
    import numpy as np
    import pandas as pd

    from analisegrafica.analise import valor_mercado as avm
    idx = pd.bdate_range("2026-11-02", periods=5)
    f = pd.DataFrame({"A": [10, 11, 12, 13, 14.0], "B": [20, 21, 22, 23, np.nan]}, index=idx)
    v, ini, fim = avm.variacoes(f, "1d")
    assert v["A"] == pytest.approx(14 / 13 - 1) and np.isnan(v["B"])
