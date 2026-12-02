"""Gestão de risco da operação (sessão 21): toque do stop, alvo × stop numa entrada qualquer, gaps e a rota. Sem internet."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import criar_conta, logar
from analisegrafica.analise import gestao_risco as gr
from analisegrafica.api import servicos as s
from analisegrafica.api.app import criar_app


def _passeio(n=3000, semente=5, deriva=0.0):
    rng = np.random.default_rng(semente)
    c = 100 * np.exp(np.cumsum(rng.normal(deriva, 0.012, n)))
    o = np.r_[c[0], c[:-1]]
    amp = np.abs(rng.normal(0, 0.006, n)) * c
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + amp, "low": np.minimum(o, c) - amp, "close": c,
                         "volume": 1e6}, index=pd.bdate_range("2014-01-02", periods=n))


def test_mesmo_pregao_conta_o_stop_e_sem_desfecho_fica_no_meio():
    c = np.full(40, 100.0)
    h, l, a = c + 1, c - 1, np.full(40, 2.0)
    h[1], l[1] = 110.0, 90.0                       # o pregão seguinte bate alvo E stop: sem saber a ordem → stop
    r = gr.alvo_e_stop(c, h, l, a, "compra", 1.0, 1.0, horizonte=5)
    assert r["n"] == 35 and r["stop"] == pytest.approx(1 / 35) and r["alvo"] == 0.0
    assert r["nenhum"] == pytest.approx(34 / 35) and r["expectativa_r"] == pytest.approx(-1 / 35)


def test_toque_do_stop_cresce_com_os_dias_e_cai_com_a_distancia():
    d = _passeio()
    o, h, l, c = (d[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    from analisegrafica.analise.indicadores import atr
    t = gr.toque_do_stop(c, h, l, atr(h, l, c, 14), "compra")
    for k in ("0.5", "1", "2"):
        assert t[k]["1"] <= t[k]["5"] <= t[k]["20"]
    assert t["0.5"]["20"] > t["1"]["20"] > t["3"]["20"]


def test_entrada_qualquer_num_passeio_sem_deriva_tem_expectativa_perto_de_zero():
    m = gr.medir(_passeio(deriva=0.0), False)
    for lado in ("compra", "venda"):
        x = m["lados"][lado]["alvos"]["1"]
        assert abs(x["1"]["alvo"] - x["1"]["stop"]) < 0.08          # alvo e stop iguais: meio a meio
        assert x["1"]["alvo"] > x["2"]["alvo"] > x["3"]["alvo"]       # alvo mais longe = acerta menos
        assert abs(x["1"]["expectativa_r"]) < 0.12
    assert m["atr"] > 0 and m["volume_dia_mediana"] > 0 and m["stops_atr"] == list(gr.STOPS_ATR)


def test_gap_que_pula_o_stop():
    c = np.full(30, 100.0)
    o, a = c.copy(), np.full(30, 2.0)
    o[10] = 94.0                                     # abriu 3 ATR abaixo do fechamento anterior
    g = gr.gaps(o, c, a)
    assert g["pulou_stop"]["1"]["compra"] == pytest.approx(1 / 29) and g["pulou_stop"]["3"]["compra"] == pytest.approx(1 / 29)
    assert g["pulou_stop"]["1"]["venda"] == 0.0 and g["maior_baixa"] == pytest.approx(-3.0)


@pytest.fixture
def diario_fixo(monkeypatch):
    d = _passeio(1200)
    monkeypatch.setattr(s, "_diario", lambda t: d)
    monkeypatch.setattr(s, "ativo", lambda texto: s.classificar(texto.upper(), "EQUITY"))
    s.gestao_risco.limpar()
    yield d
    s.gestao_risco.limpar()


def test_rota_da_gestao_de_risco(diario_fixo):
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/ativos/TESTE/gestao-risco")
    assert r.status_code == 200, r.text
    j = r.json()
    assert set(j["lados"]) == {"compra", "venda"} and j["atr"] > 0 and "navegador" in j["nota"]
    assert set(j["lados"]["compra"]["alvos"]) == {f"{k:g}" for k in gr.STOPS_ATR} == {"0.5", "1", "1.5", "2", "3"}
    assert TestClient(criar_app(aquecer=False)).get("/api/ativos/TESTE/gestao-risco").status_code == 401


def test_gap_alem_do_stop_perde_mais_que_1R():
    """Revisão ECC (sessão 22): abriu além do stop → sai na abertura, como no backtest (antes contava −1 R)."""
    c = np.full(40, 100.0)
    h, l, a, o = c + 1, c - 1, np.full(40, 2.0), c.copy()
    o[1], l[1], h[1] = 94.0, 93.0, 95.0              # entrada a 100, stop 98: o pregão seguinte ABRE a 94 (−3 R)
    r = gr.alvo_e_stop(c, h, l, a, "compra", 1.0, 1.0, horizonte=5, o=o)
    assert r["pior_r"] == pytest.approx(-3.0) and r["stop_com_gap"] == pytest.approx(1 / 35)
    assert gr.alvo_e_stop(c, h, l, a, "compra", 1.0, 1.0, horizonte=5)["pior_r"] == pytest.approx(-1.0)   # sem aberturas
