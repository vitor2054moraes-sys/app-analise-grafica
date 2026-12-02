"""Sessão 29: B3 no app ("coloque investimentos da B3 no app"). Fase 1 = ações, FIIs, ETFs e BDRs pelos tickers
".SA" do Yahoo: busca e tipo "Brasil (B3)", área Ativo no relógio de São Paulo (Ibovespa como referência), carteiras,
alertas com cotação própria e preço em R$. Sem internet: downloads trocados."""
import numpy as np
import pandas as pd
import pytest

from analisegrafica import alertas_email as ae
from analisegrafica import config
from analisegrafica.ativos import Ativo, classificar, fuso_da_bolsa
from analisegrafica.api import servicos, servicos_alertas as sa
from analisegrafica.dados import barras_lote as bl
from analisegrafica.dados import catalogo, eventos, precos, valor_mercado as vm


# ------------------------------------------------------------------ o ativo da B3
def test_ativo_da_b3_tem_fuso_referencia_e_moeda_proprios():
    a = classificar("PETR4.SA", "EQUITY")
    assert a.eh_b3 and a.classe == "acao"
    assert a.benchmark == "^BVSP" and a.fuso == "America/Sao_Paulo" and a.moeda == "R$"
    assert a.fechamento == (18, 10) and not a.tem_opcoes_listadas
    eua = classificar("AAPL", "EQUITY")
    assert not eua.eh_b3 and eua.benchmark == "SPY" and eua.fuso == "America/New_York" and eua.moeda == "US$"
    assert eua.tem_opcoes_listadas
    assert classificar("BOVA11.SA", "ETF").benchmark == "^BVSP"
    assert fuso_da_bolsa("BTC-USD") == "UTC" and fuso_da_bolsa("vale3.sa") == "America/Sao_Paulo"
    assert config.moeda("ITUB4.SA") == "R$" and config.moeda("NVDA") == "US$" and config.moeda("BTC-USD") == "US$"


def test_candle_da_b3_fecha_no_relogio_de_sao_paulo():
    a = Ativo("PETR4.SA", "acao")
    dia = pd.Timestamp("2026-12-01")
    sp = lambda h, m=0: pd.Timestamp(f"2026-12-01 {h:02d}:{m:02d}", tz="America/Sao_Paulo").tz_convert("UTC")  # noqa: E731
    assert servicos._periodo_aberto(dia, a, sp(17, 30))          # pregão (ou o leilão) ainda pode estar aberto
    assert not servicos._periodo_aberto(dia, a, sp(18, 20))
    # 16h30 de Nova York = 18h30 de São Paulo: a ação dos EUA já fechou, e a regra da B3 não muda a dos EUA
    assert not servicos._periodo_aberto(dia, Ativo("AAPL", "acao"), sp(18, 30))
    assert servicos._periodo_aberto(dia, Ativo("AAPL", "acao"), sp(17, 30))   # 15h30 em NY


def test_ultimo_fechamento_da_b3():
    antes = pd.Timestamp("2026-12-01 17:00", tz="America/Sao_Paulo").tz_convert("UTC")   # terça, pregão aberto
    depois = pd.Timestamp("2026-12-01 18:30", tz="America/Sao_Paulo").tz_convert("UTC")
    assert precos.ultimo_fechamento("PETR4.SA", antes) == pd.Timestamp("2026-11-30 18:10", tz="America/Sao_Paulo")
    assert precos.ultimo_fechamento("PETR4.SA", depois) == pd.Timestamp("2026-12-01 18:10", tz="America/Sao_Paulo")
    seg = pd.Timestamp("2026-11-30 09:00", tz="America/Sao_Paulo").tz_convert("UTC")     # segunda antes da abertura
    assert precos.ultimo_fechamento("VALE3.SA", seg) == pd.Timestamp("2026-11-27 18:10", tz="America/Sao_Paulo")


# ------------------------------------------------------------------ catálogo: o tipo "Brasil (B3)"
def test_tipo_b3_no_catalogo():
    assert catalogo.TIPOS["b3"] == "Brasil (B3)"
    lista = catalogo.maiores("b3", 20)
    assert len(lista) == 20 and all(i["ticker"].endswith(".SA") for i in lista)
    assert {i["subtipo"] for i in lista} == {"ação", "ETF", "FII"}
    assert len({t for t, _, _ in catalogo.B3}) == len(catalogo.B3)
    assert catalogo.tipo_do_perfil("HGLG11.SA", {"tipo": "EQUITY"}) == "b3"
    assert catalogo.tipo_do_perfil("BOVA11.SA", {"tipo": "ETF"}) == "b3"


def test_subtipo_da_b3_pelo_codigo_e_pelo_nome():
    s = catalogo.subtipo_b3
    assert s("PETR4.SA") == "ação" and s("VALE3.SA") == "ação" and s("BPAC11.SA", "EQUITY", "BTG Pactual Unit") == "ação"
    assert s("BOVA11.SA", "ETF", "iShares Ibovespa") == "ETF"
    assert s("HGLG11.SA", "EQUITY", "CSHG Logistica Fundo de Investimento Imobiliario") == "FII"
    assert s("MXRF11.SA", "EQUITY", "FII MAXI REN") == "FII"
    assert s("AAPL34.SA", "EQUITY", "Apple DRN") == "BDR" and s("NVDC34.SA") == "BDR" and s("BERK34.SA") == "BDR"


def test_busca_da_b3_traz_o_subtipo(monkeypatch, tmp_path):
    from analisegrafica import cache
    monkeypatch.setattr(cache, "CACHE", tmp_path)

    class Falso:
        def __init__(self, *a, **k):
            self.quotes = [{"symbol": "PETR4.SA", "quoteType": "EQUITY", "exchange": "SAO", "shortname": "PETROBRAS PN"},
                           {"symbol": "PBR", "quoteType": "EQUITY", "exchange": "NYQ", "shortname": "Petrobras ADR"},
                           {"symbol": "PETR4.MX", "quoteType": "EQUITY", "exchange": "MEX", "shortname": "Petrobras"}]

    monkeypatch.setattr(catalogo.yf, "Search", Falso)
    todos = catalogo.buscar("petrobras")
    assert [(i["ticker"], i["tipo"]) for i in todos] == [("PETR4.SA", "b3"), ("PBR", "acoes")]
    so_b3 = catalogo.buscar("petrobras", "b3")
    assert [i["ticker"] for i in so_b3] == ["PETR4.SA"] and so_b3[0]["subtipo"] == "ação"


# ------------------------------------------------------------------ cotações da B3 (alertas)
def _download_falso(chamadas):
    def baixar(tickers, **k):
        chamadas.append(list(tickers))
        idx = pd.to_datetime(["2026-11-27", "2026-11-30", "2026-12-01"])
        partes = {}
        for i, t in enumerate(tickers):
            base = 30.0 + i
            partes[t] = pd.DataFrame({"Open": [base, base + 1, base + 2], "High": [base + 1, base + 2, base + 4],
                                      "Low": [base - 1, base, base + 1], "Close": [base, base + 1.5, base + 3],
                                      "Volume": [1e6, 1e6, 5e5]}, index=idx)
        if "SEMDADO.SA" in tickers:
            partes["SEMDADO.SA"].loc[:, "Close"] = np.nan
        return pd.concat(partes, axis=1)
    return baixar


def test_cotacoes_b3_barra_de_hoje_e_fechamento_anterior(monkeypatch):
    chamadas = []
    monkeypatch.setattr(vm.yf, "download", _download_falso(chamadas))
    vm._COT_DIA.clear()
    q = vm.cotacoes_b3(["PETR4.SA", "VALE3.SA", "SEMDADO.SA"])
    assert set(q) == {"PETR4.SA", "VALE3.SA"}          # sem preço: fica de fora (aparece "sem cotação agora")
    assert q["PETR4.SA"] == {"data": "2026-12-01", "preco": 33.0, "anterior": 31.5, "minima": 31.0, "maxima": 34.0}
    # guardado por ativo: o segundo pedido não baixa de novo
    assert vm.cotacoes_b3(["PETR4.SA"]) == {"PETR4.SA": q["PETR4.SA"]} and len(chamadas) == 1
    vm._COT_DIA.clear()


def test_cotacoes_b3_com_a_fonte_fora(monkeypatch):
    def fora(*a, **k):
        raise RuntimeError("Yahoo fora")
    monkeypatch.setattr(vm.yf, "download", fora)
    vm._COT_DIA.clear()
    assert vm.cotacoes_b3(["PETR4.SA"]) == {}


def test_alertas_mandam_a_b3_para_a_cotacao_dela(monkeypatch):
    pedidos = {}
    monkeypatch.setattr(vm, "cotacoes_b3", lambda ts: pedidos.setdefault("b3", list(ts)) and {t: {"preco": 1.0} for t in ts})
    monkeypatch.setattr(vm, "cotacoes", lambda lote, ts: pedidos.setdefault(lote, list(ts)) and {t: {"preco": 2.0} for t in ts})
    out = sa._cotacoes(["PETR4.SA", "BTC-USD", "HGLG11.SA"])
    assert pedidos == {"b3": ["PETR4.SA", "HGLG11.SA"], "criptos": ["BTC-USD"]}
    assert out["PETR4.SA"] == {"preco": 1.0} and out["BTC-USD"] == {"preco": 2.0}
    assert sa._lote("petr4.sa") == "b3"


def test_email_do_alerta_da_b3_em_reais():
    a = {"ticker": "PETR4.SA", "como": "subiu_ate", "periodo": 1, "tipo": "preco", "media": 40.0, "preco": 40.25}
    assert ae.frase_alerta(a) == "PETR4.SA subiu até o seu preço-alvo de R$ 40,00 (preço R$ 40,25)"
    b = {"ticker": "VALE3.SA", "como": "tocou", "periodo": 21, "tipo": "simples", "media": 60.5, "preco": 60.4}
    assert "média R$ 60,50; preço R$ 60,40" in ae.frase_alerta(b)
    c = {**a, "ticker": "AAPL"}
    assert "US$ 40,00" in ae.frase_alerta(c)
    assert "R$ 12,30" in ae.frase_rastreador({"ticker": "ITUB4.SA", "nome": "x", "barra": "2026-12-01", "preco": 12.3})


# ------------------------------------------------------------------ rastreador: a B3 é um calendário à parte
def test_rastreador_nao_mistura_b3_com_nova_york():
    assert bl.calendario("PETR4.SA") == "b3" and bl.calendario("AAPL") == "eua" and bl.calendario("BTC-USD") == "cripto"
    with pytest.raises(ValueError, match="calendários diferentes"):
        bl.barras(["PETR4.SA", "AAPL"], "1d")


def test_quatro_horas_da_b3_no_pregao_de_sao_paulo():
    idx = pd.date_range("2026-12-01 10:00", periods=8, freq="h", tz="America/Sao_Paulo")   # 10h … 17h
    df = lambda v: pd.DataFrame({"PETR4.SA": v}, index=idx)  # noqa: E731
    lote = {"open": df(np.arange(8.0)), "high": df(np.arange(8.0) + 1), "low": df(np.arange(8.0) - 1),
            "close": df(np.arange(8.0) + 0.5), "volume": df(np.ones(8))}
    out = bl._quatro_horas(lote, cal="b3")
    inicios = [pd.Timestamp(t).tz_localize("UTC").tz_convert("America/Sao_Paulo").strftime("%H:%M") for t in out["close"].index]
    assert inicios == ["10:00", "14:00"]
    assert out["volume"]["PETR4.SA"].tolist() == [4.0, 4.0]
    assert out["open"]["PETR4.SA"].tolist() == [0.0, 4.0] and out["close"]["PETR4.SA"].tolist() == [3.5, 7.5]


# ------------------------------------------------------------------ eventos: a data é a do pregão de São Paulo
def test_dividendo_da_b3_cai_no_dia_certo(monkeypatch, tmp_path):
    from analisegrafica import cache
    monkeypatch.setattr(cache, "CACHE", tmp_path)

    class Ticker:
        def __init__(self, t):
            self.dividends = pd.Series([0.85], index=pd.DatetimeIndex([pd.Timestamp("2026-11-24", tz="America/Sao_Paulo")]))

    monkeypatch.setattr(eventos.yf, "Ticker", Ticker)
    s = eventos.dividendos(Ativo("PETR4.SA", "acao"))
    # em Nova York a meia-noite de São Paulo ainda é dia 23 — a data-ex tem de ficar no dia 24
    assert [d.date().isoformat() for d in s.index] == ["2026-11-24"]
    assert eventos._momento_ny(pd.Timestamp("2026-11-24 09:45"), b3=True) == "antes_abertura"
    assert eventos._momento_ny(pd.Timestamp("2026-11-24 09:45")) == "durante"
    assert eventos._momento_ny(pd.Timestamp("2026-11-24 17:30"), b3=True) == "apos_fechamento"


def test_proximos_eventos_da_b3_sem_calendario_da_nyse(monkeypatch):
    chamadas = []
    for nome in ("do_ativo", "fomc", "cpi", "feriados_nyse", "ipos"):
        monkeypatch.setattr(eventos, nome, lambda *a, _n=nome, **k: chamadas.append(_n) or [])
    monkeypatch.setattr(eventos, "vencimentos_opcoes", lambda *a, **k: chamadas.append("vencimentos") or [])
    eventos.proximos(Ativo("PETR4.SA", "acao"))
    assert sorted(chamadas) == ["cpi", "do_ativo", "fomc"]
    chamadas.clear()
    eventos.proximos(Ativo("AAPL", "acao"))
    assert "feriados_nyse" in chamadas and "vencimentos" in chamadas


# ------------------------------------------------------------------ API
def test_api_aceita_b3_na_busca_e_na_lista_mas_nao_no_valor_de_mercado(cli_cliente, monkeypatch):
    monkeypatch.setattr(catalogo, "cotacoes", lambda ts: {t: {"preco": 10.0} for t in ts})
    r = cli_cliente.get("/api/mercado/categoria/b3")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["nome"] == "Brasil (B3)" and "R$" in j["fonte"] and j["itens"][0]["ticker"] == "PETR4.SA"
    assert j["itens"][0]["subtipo"] == "ação" and j["itens"][0]["preco"] == 10.0
    assert cli_cliente.get("/api/mercado/valor", params={"tipo": "b3"}).status_code == 422   # fase 2
    assert cli_cliente.get("/api/mercado/categoria/tesouro").status_code == 422


def test_preco_alvo_nao_supoe_dolar():
    from analisegrafica.acesso import alertas as ac
    with pytest.raises(ValueError) as e:
        ac.validar_alvo("abc", "sobe")
    assert "US$" not in str(e.value)
    assert ac.validar_alvo("38,5".replace(",", "."), "cai") == (38.5, "cai")
