"""Sessão 30: moedas (câmbio) no app ("Adicione as moedas também"). Pares do Yahoo ("USDBRL=X"): 24 h nos dias úteis,
dia em UTC, índice do dólar (DXY) como referência, preço na moeda de COTAÇÃO (a segunda do par), 4 casas, e SEM volume na
fonte — o que depende de volume vira aviso, nunca número feito de zeros. Sem internet: downloads trocados."""
import numpy as np
import pandas as pd
import pytest

from analisegrafica import alertas_email as ae
from analisegrafica import cache, config
from analisegrafica.ativos import Ativo, casas_preco, classificar, moeda_cotacao, normalizar, par, sem_volume
from analisegrafica.api import servicos, servicos_alertas as sa
from analisegrafica.dados import barras_lote as bl
from analisegrafica.dados import catalogo, eventos, precos, valor_mercado as vm


# ------------------------------------------------------------------ o par
def test_par_de_moedas_tem_moeda_de_cotacao_fuso_e_referencia():
    a = classificar("USDBRL=X", "CURRENCY")
    assert a.classe == "cambio" and a.eh_cambio and a.sem_volume and not a.eh_b3 and not a.eh_cripto
    assert a.moeda == "R$" and a.fuso == "UTC" and a.benchmark == "DX-Y.NYB" and a.dias_ano == 260
    assert not a.tem_opcoes_listadas
    assert classificar("EURUSD=X").classe == "cambio"          # sem o tipo do Yahoo, pela forma do símbolo
    assert classificar("DX-Y.NYB").classe == "indice" and sem_volume("DX-Y.NYB")
    assert [moeda_cotacao(t) for t in ("USDBRL=X", "EURUSD=X", "USDJPY=X", "EURBRL=X", "BRL=X", "DX-Y.NYB", "^BVSP")] == \
        ["R$", "US$", "¥", "R$", "R$", "", ""]
    assert par("BRL=X") == ("USD", "BRL") and par("eurusd=x") == ("EUR", "USD") and par("PETR4.SA") is None
    assert config.moeda("GBPUSD=X") == "US$" and config.moeda("NVDA") == "US$" and config.moeda("VALE3.SA") == "R$"


def test_casas_do_cambio():
    assert casas_preco("USDBRL=X") == 4 and casas_preco("EURUSD=X") == 4
    assert casas_preco("USDJPY=X") == 3                          # cotado em iene
    assert casas_preco("JPYBRL=X") == 6 and casas_preco("ARSBRL=X") == 6   # a moeda-base vale centavos
    assert casas_preco("NVDA", 182.5) == 2 and casas_preco("SHIB-USD", 0.00001) == 6


def test_normalizar_aceita_o_par_sem_o_sufixo():
    assert normalizar("usdbrl") == "USDBRL=X" and normalizar(" EURUSD ") == "EURUSD=X" and normalizar("USDBRL=X") == "USDBRL=X"
    assert normalizar("AAPL") == "AAPL" and normalizar("GOOGLX") == "GOOGLX"   # 6 letras que não são duas moedas: fica


# ------------------------------------------------------------------ preços: o câmbio não tem volume na fonte
def test_barras_do_cambio_ficam_mesmo_com_volume_zero():
    idx = pd.date_range("2026-11-30", periods=3, freq="D")
    bruto = pd.DataFrame({"Open": [5.5, 5.6, 5.55], "High": [5.6, 5.7, 5.6], "Low": [5.4, 5.5, 5.5], "Close": [5.55, 5.65, 5.58],
                          "Volume": [0, 0, 0]}, index=idx)
    assert len(precos._padronizar(bruto, "USDBRL=X")) == 3
    assert len(precos._padronizar(bruto, "DX-Y.NYB")) == 3
    assert len(precos._padronizar(bruto, "NVDA")) == 0            # ação sem negócio: a barra continua saindo


def test_dia_do_cambio_fecha_em_utc():
    agora = pd.Timestamp("2026-12-02 15:00", tz="UTC")
    assert precos.ultimo_fechamento("USDBRL=X", agora) == pd.Timestamp("2026-12-02", tz="UTC")
    a = Ativo("EURUSD=X", "cambio")
    assert servicos._periodo_aberto(pd.Timestamp("2026-12-02"), a, agora)
    assert not servicos._periodo_aberto(pd.Timestamp("2026-12-01"), a, agora)


# ------------------------------------------------------------------ catálogo
def test_tipo_moedas_no_catalogo_e_na_busca():
    assert catalogo.TIPOS["moedas"] == "Moedas"
    lista = catalogo.maiores("moedas", 20)
    assert lista[0]["ticker"] == "USDBRL=X" and len(lista) == len(catalogo.MOEDAS) == 16
    assert all(sem_volume(i["ticker"]) for i in lista) and "CNYBRL=X" not in {i["ticker"] for i in lista}
    c = catalogo.classe_da_busca
    assert c({"quoteType": "CURRENCY", "symbol": "USDBRL=X", "exchange": "CCY"}) == "moedas"
    assert c({"quoteType": "CURRENCY", "symbol": "USD", "exchange": "CCY"}) is None
    assert catalogo.tipo_do_perfil("EURUSD=X", {"tipo": "CURRENCY"}) == "moedas"
    assert catalogo.tipo_do_perfil("DX-Y.NYB", {"tipo": "INDEX"}) == "moedas"


# ------------------------------------------------------------------ cotações dos alertas
def test_cotacao_do_cambio_pelo_download_diario(monkeypatch, tmp_path):
    chamadas = []
    monkeypatch.setattr(cache, "CACHE", tmp_path)

    def baixar(tickers, **k):
        chamadas.append((list(tickers), k["interval"]))
        if k["interval"] == "60m":                               # sessão 54: o preço de agora do câmbio vem das velas de 1 hora
            return pd.concat({t: pd.DataFrame({"Close": [5.59, 5.6012]}, index=pd.date_range("2026-12-02 14:00", periods=2, freq="h", tz="UTC"))
                              for t in tickers}, axis=1)
        idx = pd.to_datetime(["2026-11-30", "2026-12-01", "2026-12-02"])
        return pd.concat({t: pd.DataFrame({"Open": [5.5, 5.52, 5.56], "High": [5.55, 5.6, 5.62], "Low": [5.45, 5.5, 5.54],
                                           "Close": [5.5, 5.52, 5.56], "Volume": [0, 0, 0]}, index=idx) for t in tickers}, axis=1)

    monkeypatch.setattr(vm.yf, "download", baixar)
    vm._COT_DIA.clear()
    pedidos = {}
    monkeypatch.setattr(vm, "cotacoes", lambda lote, ts: pedidos.setdefault(lote, list(ts)) and {})
    out = sa._cotacoes(["USDBRL=X", "EURUSD=X", "NVDA"])
    assert sa._lote("usdbrl=x") == "moedas" and sa._lote("DX-Y.NYB") == "moedas"
    assert chamadas == [(["USDBRL=X", "EURUSD=X"], "1d"), (["USDBRL=X", "EURUSD=X"], "60m")] and "moedas" not in pedidos
    assert out["USDBRL=X"] == {"data": "2026-12-02", "preco": 5.6012, "anterior": 5.56, "minima": 5.54, "maxima": 5.62}
    vm._COT_DIA.clear()


def test_email_do_alerta_de_cambio_com_a_moeda_e_as_casas_certas():
    a = {"ticker": "USDBRL=X", "como": "subiu_ate", "periodo": 1, "tipo": "preco", "media": 5.6, "preco": 5.6123}
    assert ae.frase_alerta(a) == "USDBRL=X subiu até o seu preço-alvo de R$ 5,6000 (preço R$ 5,6123)"
    b = {**a, "ticker": "EURUSD=X", "media": 1.09, "preco": 1.0912}
    assert "preço-alvo de US$ 1,0900 (preço US$ 1,0912)" in ae.frase_alerta(b)
    c = {**a, "ticker": "JPYBRL=X", "media": 0.035, "preco": 0.03512}
    assert "R$ 0,035000 (preço R$ 0,035120)" in ae.frase_alerta(c)
    d = {**a, "ticker": "DX-Y.NYB", "media": 105.0, "preco": 105.2}
    assert "pts 105,00" in ae.frase_alerta(d)


# ------------------------------------------------------------------ o que depende de volume vira aviso
@pytest.mark.parametrize("rota", ["capital", "liquidez", "liquidez/mapa?periodo=1m", "regioes", "regioes/estudo", "squeeze"])
def test_sem_volume_no_cambio_vira_aviso_claro(cli_cliente, monkeypatch, rota):
    monkeypatch.setattr(servicos.precos, "perfil", lambda t: {"tipo": "CURRENCY", "nome": "USD/BRL"})
    idx = pd.bdate_range("2016-01-01", periods=2600)
    diario = pd.DataFrame({"open": 5.0, "high": 5.1, "low": 4.9, "close": np.linspace(4, 5.6, len(idx)), "volume": 0.0}, index=idx)
    monkeypatch.setattr(servicos.precos, "diario", lambda t, anos=5: diario)
    r = cli_cliente.get(f"/api/ativos/USDBRL=X/{rota}", headers={"X-Analise-App": "1"})
    assert r.status_code == 422, r.text
    assert "câmbio" in r.json()["erro"] and "não se aplica" in r.json()["erro"]


def test_eventos_do_cambio_sem_balanco_dividendo_nem_bolsa_dos_eua(monkeypatch):
    chamadas = []
    for nome in ("fomc", "cpi", "feriados_nyse", "ipos"):
        monkeypatch.setattr(eventos, nome, lambda *a, _n=nome, **k: chamadas.append(_n) or [])
    monkeypatch.setattr(eventos, "vencimentos_opcoes", lambda *a, **k: chamadas.append("vencimentos") or [])
    monkeypatch.setattr(eventos.yf, "Ticker", lambda t: pytest.fail("o câmbio não tem balanço nem dividendo para buscar"))
    a = Ativo("USDBRL=X", "cambio")
    eventos.proximos(a)
    assert sorted(chamadas) == ["cpi", "fomc"]
    assert eventos.historico_balancos(a) == [] and eventos.dividendos(a).empty


# ------------------------------------------------------------------ rastreador
def test_rastreador_tem_o_calendario_do_cambio():
    assert bl.calendario("USDBRL=X") == "cambio" and bl.calendario("DX-Y.NYB") == "cambio"
    with pytest.raises(ValueError, match="calendários diferentes"):
        bl.barras(["USDBRL=X", "PETR4.SA"], "1d")
    idx = pd.date_range("2026-12-01 00:00", periods=8, freq="h", tz="UTC")
    df = lambda v: pd.DataFrame({"EURUSD=X": v}, index=idx)  # noqa: E731
    lote = {"open": df(np.arange(8.0)), "high": df(np.arange(8.0) + 1), "low": df(np.arange(8.0) - 1),
            "close": df(np.arange(8.0) + 0.5), "volume": df(np.zeros(8))}
    out = bl._quatro_horas(lote, cal="cambio")
    assert [t.strftime("%H:%M") for t in out["close"].index] == ["00:00", "04:00"]


def test_api_lista_as_moedas(cli_cliente, monkeypatch):
    monkeypatch.setattr(catalogo, "cotacoes", lambda ts: {t: {"preco": 1.0} for t in ts})
    j = cli_cliente.get("/api/mercado/categoria/moedas").json()
    assert j["nome"] == "Moedas" and j["itens"][0]["ticker"] == "USDBRL=X" and "câmbio" in j["fonte"]
    assert cli_cliente.get("/api/mercado/valor", params={"tipo": "moedas"}).status_code == 422
