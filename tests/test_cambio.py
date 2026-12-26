"""Sessão 54: o fechamento diário do câmbio no dia certo (`dados/cambio.py`), em todos os lugares que leem o diário do Yahoo. Sem rede."""
import numpy as np
import pandas as pd
import pytest

from analisegrafica import cache
from analisegrafica.dados import barras_lote as bl, cambio, catalogo, precos, valor_mercado as vm


@pytest.fixture(autouse=True)
def cache_vazio(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE", tmp_path / "cache")


# uma semana de verdade inventada: o fim de cada dia, que é também o começo do seguinte. 30/11/2026 é segunda
DIAS = pd.to_datetime(["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"])
ABRE = np.array([5.50, 5.52, 5.56, 5.54, 5.60, 5.58, 5.65])
FIM = np.array([5.52, 5.56, 5.54, 5.60, 5.58, 5.65, 5.70])


def _cru(maiuscula=False):
    """Como o Yahoo entrega: "Close" quase igual à abertura (nunca exatamente)."""
    fecha = ABRE + 0.0002
    df = pd.DataFrame({"open": ABRE, "high": np.maximum(ABRE, FIM) + 0.01, "low": np.minimum(ABRE, FIM) - 0.01, "close": fecha, "volume": 0.0}, index=DIAS)
    return df.rename(columns=str.capitalize) if maiuscula else df


def test_cada_dia_fecha_onde_o_seguinte_abre_e_o_ultimo_no_preco_de_agora():
    assert cambio.corrigir(_cru(), 5.70)["close"].tolist() == pytest.approx(FIM)
    sem = cambio.corrigir(_cru())                                                                # sem o preço de agora, melhor faltar o dia
    assert sem.index[-1] == DIAS[-2] and sem["close"].tolist() == pytest.approx(FIM[:-1])
    assert cambio.corrigir(_cru().iloc[:0], 5.7).empty and cambio.corrigir(None) is None


def test_a_linha_do_fim_de_semana_fecha_a_sexta_e_sai():
    viva = pd.DataFrame({"open": 5.71, "high": 5.71, "low": 5.71, "close": 5.71, "volume": 0.0}, index=pd.to_datetime(["2026-12-12"]))   # sábado
    d = cambio.corrigir(pd.concat([_cru(), viva]), 5.71)
    assert d.index[-1] == DIAS[-1] and d["close"].iloc[-1] == 5.71
    assert (d["high"] >= d[["open", "close"]].max(axis=1)).all() and (d["low"] <= d[["open", "close"]].min(axis=1)).all()


def test_semana_e_mes_saem_do_diario_corrigido():
    d = cambio.corrigir(_cru(), 5.70)
    s = cambio.juntar(d, "1wk")
    assert s.index.strftime("%Y-%m-%d").tolist() == ["2026-11-30", "2026-12-07"] and s["close"].tolist() == pytest.approx([5.58, 5.70])
    assert s["open"].tolist() == [5.50, 5.58] and s["high"].iloc[0] == d["high"].iloc[:5].max()
    assert cambio.juntar(d, "1mo").index.strftime("%Y-%m-%d").tolist() == ["2026-11-01", "2026-12-01"]


class _Papel:
    """Um ativo do yfinance: guarda o que foi pedido e devolve o diário cru."""
    pedidos: list = []

    def __init__(self, ticker):
        self.ticker = ticker

    def history(self, **k):
        _Papel.pedidos.append((self.ticker, k["interval"]))
        d = _cru(maiuscula=True)
        return d.assign(Volume=100.0 if not self.ticker.endswith("=X") else 0.0).tz_localize("Europe/London")


def _agora(monkeypatch, preco=5.70):
    monkeypatch.setattr(cambio, "ultimos", lambda ts: {t: preco for t in ts})


def test_o_diario_e_o_grafico_corrigem_o_par_e_so_o_par(monkeypatch):
    monkeypatch.setattr(precos.yf, "Ticker", _Papel)
    _agora(monkeypatch)
    for ler in (lambda t: precos.diario(t, 1), lambda t: precos.historico_grafico(t, "1d"), lambda t: precos.barras(t, "1a")):
        assert ler("USDBRL=X")["close"].tolist() == pytest.approx(FIM)
        assert ler("NVDA")["close"].tolist() == pytest.approx(ABRE + 0.0002)
        assert ler("DX-Y.NYB")["close"].tolist() == pytest.approx(ABRE + 0.0002)              # o índice do dólar vem certo da fonte
    _Papel.pedidos = []
    for semanal in (precos.historico_grafico("USDBRL=X", "1wk"), precos.barras("USDBRL=X", "5a")):
        assert semanal["close"].tolist() == pytest.approx([5.58, 5.70])
    assert _Papel.pedidos == []                                                       # veio do diário guardado, sem pedir a semana ao Yahoo


def test_o_que_foi_guardado_antes_da_correcao_nao_e_usado(monkeypatch):
    monkeypatch.setattr(precos.yf, "Ticker", _Papel)
    _agora(monkeypatch)
    cache.gravar("diario_USDBRL=X_1y", _cru())
    cache.gravar("historico_USDBRL=X_1d", _cru())
    assert precos.diario("USDBRL=X", 1)["close"].iloc[0] == precos.historico_grafico("USDBRL=X", "1d")["close"].iloc[0] == pytest.approx(5.52)


def test_o_historico_emenda_sem_baixar_tudo_de_novo(monkeypatch):
    """O histórico guardado e o pedaço novo passam pela mesma correção: as barras em comum batem, e não há download inteiro."""
    longo = pd.DataFrame({"Open": np.linspace(5, 6, 60), "High": 6.1, "Low": 4.9, "Close": np.linspace(5, 6, 60), "Volume": 0.0},
                         index=pd.bdate_range("2026-09-01", periods=60, tz="Europe/London"))
    pedidos = []

    class Papel:
        def __init__(self, t): ...

        def history(self, **k):
            pedidos.append(k)
            return longo.loc[k["start"]:] if "start" in k else longo.iloc[:-3]
    monkeypatch.setattr(precos.yf, "Ticker", Papel)
    _agora(monkeypatch, 6.02)
    primeiro = precos.historico_grafico("USDBRL=X", "1d")
    monkeypatch.setattr(precos, "validade_diario", lambda *a, **k: -1)
    depois = precos.historico_grafico("USDBRL=X", "1d")
    assert [("start" in k) for k in pedidos] == [False, True] and len(depois) == len(primeiro) + 3
    assert depois["close"].iloc[-5:-1].tolist() == pytest.approx(longo["Open"].iloc[-4:].tolist()) and depois["close"].iloc[-1] == 6.02


def _lote(tickers, **k):
    return pd.concat({t: _cru(maiuscula=True) for t in tickers}, axis=1).swaplevel(axis=1)


def test_o_lote_corrige_os_pares_e_a_semana(monkeypatch):
    pedidos = []
    monkeypatch.setattr(bl.yf, "download", lambda ts, **k: pedidos.append(k["interval"]) or _lote(ts))
    _agora(monkeypatch)
    dia = bl.barras(["USDBRL=X", "DX-Y.NYB"], "1d")["close"]
    assert dia["USDBRL=X"].tolist() == pytest.approx(FIM) and dia["DX-Y.NYB"].tolist() == pytest.approx(ABRE + 0.0002)
    semana = bl.barras(["USDBRL=X", "DX-Y.NYB"], "1sem")["close"]
    assert semana["USDBRL=X"].tolist() == pytest.approx([5.58, 5.70]) and semana["DX-Y.NYB"].tolist() == pytest.approx([5.6002, 5.6502])
    acoes = bl.barras(["AAPL", "NVDA"], "1d")["close"]
    assert acoes["AAPL"].tolist() == pytest.approx(ABRE + 0.0002) and pedidos == ["1d", "1d", "1d"]


def test_carteira_mostra_o_preco_de_agora_e_a_variacao_de_hoje(monkeypatch):
    monkeypatch.setattr(catalogo.yf, "download", lambda ts, **k: pd.concat({t: _cru(maiuscula=True) for t in ts}, axis=1))
    _agora(monkeypatch)
    r = catalogo._baixar_cotacoes(["USDBRL=X", "NVDA"])
    assert r["USDBRL=X"]["preco"] == 5.70 and r["USDBRL=X"]["dia"] == pytest.approx(5.70 / 5.65 - 1)
    assert r["NVDA"]["preco"] == pytest.approx(5.6502)


def test_o_alerta_compara_com_o_fechamento_de_ontem(monkeypatch):
    monkeypatch.setattr(vm.yf, "download", lambda ts, **k: pd.concat({t: _cru(maiuscula=True) for t in ts}, axis=1))
    _agora(monkeypatch)
    vm._COT_DIA.clear()
    q = vm.cotacoes_diarias(["USDBRL=X"])["USDBRL=X"]
    vm._COT_DIA.clear()
    assert (q["data"], q["preco"], q["anterior"]) == ("2026-12-08", 5.70, 5.65)


def test_preco_de_agora_vem_das_velas_de_uma_hora_e_falha_sem_derrubar(monkeypatch):
    horas = pd.date_range("2026-12-08 09:00", periods=3, freq="h", tz="Europe/London")
    pedidos = []

    def baixar(ts, **k):
        pedidos.append(list(ts))
        return pd.concat({t: pd.DataFrame({"Close": [5.6, 5.7, np.nan]}, index=horas) for t in ts if t != "FORA=X"}, axis=1)
    monkeypatch.setattr(cambio.yf, "download", baixar)
    assert cambio.ultimos(["USDBRL=X", "FORA=X"]) == {"USDBRL=X": 5.7}
    assert cambio.ultimos(["USDBRL=X"]) == {"USDBRL=X": 5.7} and len(pedidos) == 1    # guardado por alguns minutos

    def fora(*a, **k):
        raise OSError("sem rede")
    monkeypatch.setattr(cambio.yf, "download", fora)
    assert cambio.ultimo("EURUSD=X") is None
