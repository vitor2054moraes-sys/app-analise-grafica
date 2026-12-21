"""Topos e fundos iguais — regiões candidatas de stops (sessão 18). Sem internet."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import criar_conta, logar
from analisegrafica.analise import topos_fundos_iguais as tf
from analisegrafica.analise.indicadores import atr
from analisegrafica.api import servicos as s
from analisegrafica.api import servicos_liquidez as sl
from analisegrafica.api.app import criar_app


def _passeio(n=2600, semente=3) -> pd.DataFrame:
    rng = np.random.default_rng(semente)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.018, n)))
    o = np.r_[c[0], c[:-1]]
    amp = np.abs(rng.normal(0, 0.01, n)) * c
    idx = pd.bdate_range("2016-01-04", periods=n)
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + amp, "low": np.minimum(o, c) - amp, "close": c,
                         "volume": 1e6}, index=idx)


def _varrer(altas, janela=100):
    h = np.array(altas, float)
    return tf.varrer(h, h - 1, np.ones(len(h)), janela)   # ATR fixo = 1 → iguais a até 0,5


# ------------------------------------------------------------------ peças puras
def test_topos_iguais_formam_quando_o_segundo_para_abaixo_e_saem_no_primeiro_toque():
    altas = [5, 6, 7, 10, 7, 6, 5, 6, 7, 9.8, 7, 6, 5, 6, 7, 8, 9, 10.5, 9, 8]
    tocados, de_pe = _varrer(altas)
    iguais = [nv for nv in tocados if nv.tipo == "topos" and nv.iguais]
    assert len(iguais) == 1
    nv = iguais[0]
    assert nv.pivos == [(3, 10.0), (9, 9.8)] and nv.nivel == 10.0 and nv.outro == 9.8
    assert nv.formado == 9 + tf.PIVO_K and nv.tocado == 17                   # conhecido 2 pregões depois do 2º topo
    assert not any(x.tipo == "topos" and x.iguais for x in de_pe)          # tocado: sai da lista


def test_segundo_topo_acima_toca_o_primeiro_e_nao_forma_par():
    altas = [5, 6, 7, 10, 7, 6, 5, 6, 7, 10.2, 7, 6, 5, 6, 5]
    tocados, de_pe = _varrer(altas)
    assert [(nv.nivel, nv.tocado, nv.iguais) for nv in tocados if nv.tipo == "topos"] == [(10.0, 9, False)]
    assert [(nv.nivel, nv.iguais) for nv in de_pe if nv.tipo == "topos"] == [(10.2, False)]


def test_pivo_colado_no_anterior_e_o_mesmo_movimento():
    altas = [5, 6, 7, 10, 8, 9, 9.9, 8, 7, 6, 5, 4]                        # topos a 3 pregões (< MIN_SEP)
    _, de_pe = _varrer(altas)
    assert [(nv.nivel, len(nv.pivos)) for nv in de_pe if nv.tipo == "topos"] == [(10.0, 1)]


def test_nivel_vence_depois_da_janela_sem_toque():
    altas = [5, 6, 7, 10, 7, 6, 5, 6, 7, 9.8, 7, 6] + [5] * 30
    _, de_pe = _varrer(altas, janela=10)
    assert not [nv for nv in de_pe if nv.tipo == "topos"]


def test_nao_olha_o_futuro():
    df = _passeio(1500)
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(h, l, c, 14)
    todos, _ = tf.varrer(h, l, a, 126)
    corte = 900
    h2, l2 = h.copy(), l.copy()
    h2[corte:] *= 1.5          # muda só o futuro
    l2[corte:] *= 0.5
    antes, _ = tf.varrer(h2, l2, a, 126)
    assert [(x.tipo, x.nivel, x.tocado) for x in todos if x.tocado < corte] == \
           [(x.tipo, x.nivel, x.tocado) for x in antes if x.tocado < corte]


def test_desfecho_ate_agora():
    c = np.array([100, 99.5, 98.0, 97.0])
    assert tf.desfecho_ate_agora(c, 0, 100.0, "topos", 1.0) == "reagiu"        # chegou por baixo e voltou 1 ATR
    assert tf.desfecho_ate_agora(np.array([100, 101.5]), 0, 100.0, "topos", 1.0) == "atravessou"
    assert tf.desfecho_ate_agora(np.array([97.2, 97.5, 96.5]), 0, 97.0, "fundos", 1.0) == "em_aberto"  # faltam pregões
    assert tf.desfecho_ate_agora(np.r_[100, np.full(25, 100.2)], 0, 100.0, "topos", 1.0) == "sem_desfecho"
    assert tf.desfecho_ate_agora(np.array([96.0, 98.5]), 0, 97.0, "fundos", 1.0) == "atravessou"


# ------------------------------------------------------------------ o teste contra o acaso
def test_passeio_aleatorio_nao_tem_vantagem():
    e = tf.estudo(_passeio(), 126)
    assert len(e["testes"]) == 4 and e["n_testes"] <= 4
    assert set(e["referencias"]) == {"topos|qualquer", "topos|isolado", "fundos|qualquer", "fundos|isolado"}
    assert all(t["veredito"] != "vantagem" for t in e["testes"])
    assert all(t["n"] >= 0 and t["veredito"] in ("vantagem", "sem_vantagem", "poucos") for t in e["testes"])


def test_acha_efeito_plantado():
    """Depois de cada chegada a topos iguais o preço cai 7% no pregão seguinte: o teste tem de ver "reagiu mais"."""
    df = _passeio(4000, semente=11)
    o, h, l, c = (df[k].to_numpy(float).copy() for k in ("open", "high", "low", "close"))
    feitos: set[int] = set()
    while True:
        toc, _ = tf.varrer(h, l, atr(h, l, c, 14), 126)
        prox = [nv.tocado for nv in toc if nv.tipo == "topos" and nv.iguais and nv.tocado not in feitos
                and nv.tocado < len(c) - 25]
        if not prox:
            break
        t = min(prox)                  # o que vem antes não muda: a mudança começa no pregão seguinte
        feitos.add(t)
        for x in (o, h, l, c):
            x[t + 1:] *= 0.93
    plantado = pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": 1e6}, index=df.index)
    e = tf.estudo(plantado, 126)
    t = next(x for x in e["testes"] if x["tipo"] == "topos" and x["referencia"] == "qualquer")
    assert t["n"] >= tf.MIN_EVENTOS and t["p_reagiu"] > 0.9
    assert t["veredito"] == "vantagem" and "reagiu MAIS" in t["motivo"]


# ------------------------------------------------------------------ API
@pytest.fixture
def diario_fixo(monkeypatch):
    d = _passeio(1200)
    monkeypatch.setattr(s, "_diario", lambda t: d)
    monkeypatch.setattr(s, "ativo", lambda texto: s.classificar(texto.upper(), "EQUITY"))
    sl.topos_fundos_iguais.limpar()
    sl.topos_fundos_iguais_estudo.limpar()
    yield d
    sl.topos_fundos_iguais.limpar()
    sl.topos_fundos_iguais_estudo.limpar()


def test_rotas_dos_topos_e_fundos_iguais(diario_fixo):
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/ativos/TESTE/iguais", params={"meses": 12})
    assert r.status_code == 200
    j = r.json()
    assert j["janela_barras"] == 252 and "CANDIDATAS" in j["nota"] and "não diz o que fazer" in j["nota"]
    for x in j["de_pe"] + j["tocados"]:
        assert x["tipo"] in ("topos", "fundos") and x["n_pivos"] >= 2 and len(x["pivos"]) == x["n_pivos"]
        assert all(isinstance(p["ts"], int) and p["data"] for p in x["pivos"]) and x["de"] <= x["nivel"] + 1e-9 <= x["ate"] + 2e-9
    assert all(x["desfecho"] in ("reagiu", "atravessou", "em_aberto", "sem_desfecho") for x in j["tocados"])
    assert c.get("/api/ativos/TESTE/iguais", params={"meses": 5}).status_code == 422
    e = c.get("/api/ativos/TESTE/iguais/estudo", params={"meses": 6}).json()
    assert len(e["testes"]) == 4 and e["janela_barras"] == 126 and e["inicio"] and e["fim"]
    assert TestClient(criar_app(aquecer=False)).get("/api/ativos/TESTE/iguais").status_code == 401   # sem login
