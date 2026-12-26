"""Sessão 49 — geopolítica (GPR), inflação e juro real, mapa de relações e as fórmulas prontas novas. Sem internet."""
import io

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import criar_conta, logar
from analisegrafica.analise import formula as fm, geopolitica, inflacao, mapa_relacoes, rastreador
from analisegrafica.api import servicos as s, servicos_mundo as smu
from analisegrafica.api.app import criar_app
from analisegrafica.dados import barras_lote as bl, bcb, fred, gpr, precos


def _gpr(n=4200, fim="2026-12-21"):
    dias = pd.date_range(end=fim, periods=n)
    v = 100 + 10 * np.sin(np.arange(n) / 90)
    return pd.DataFrame({"indice": v, "ameacas": v + 5, "atos": v - 5}, index=dias)


# ------------------------------------------------------------------ GPR
def test_ler_arquivo_do_stata():
    df = pd.DataFrame({"DAY": ["20261220", "20261221", "lixo"], "GPRD": [94.1, 214.8, 1.0], "GPRD_ACT": [37.5, 285.6, 1.0],
                       "GPRD_THREAT": [140.8, 208.4, 1.0]})
    b = io.BytesIO()
    df.to_stata(b, write_index=False)
    lido = gpr._ler(b.getvalue())
    assert list(lido.columns) == ["indice", "ameacas", "atos"] and len(lido) == 2      # a data inválida saiu
    assert lido.loc["2026-12-21", "atos"] == pytest.approx(285.6)
    b = io.BytesIO()
    df.drop(columns="GPRD_ACT").to_stata(b, write_index=False)
    with pytest.raises(ValueError, match="GPRD_ACT"):
        gpr._ler(b.getvalue())


def test_resumo_geopolitico_usa_media_e_so_o_passado():
    df = _gpr()
    df.iloc[-30:] += 200                                         # um mês inteiro muito acima
    r = geopolitica.resumo(df)
    assert r["percentil"] == 100 and r["faixa"] == "muito_alto"
    assert r["media30"] == pytest.approx(df["indice"].iloc[-30:].mean())
    assert r["picos"][-1]["data"] == "2026-12-21" and len(r["picos"]) == 5
    dias = pd.to_datetime([p["data"] for p in r["picos"]])
    assert (np.diff(dias) >= np.timedelta64(geopolitica.DISTANCIA_PICOS, "D")).all()
    assert r["serie"][-1][0] == "2026-12-21"
    # cortar o futuro não muda o que se sabia num dia
    ate = df.loc[:"2025-06-30"]
    assert geopolitica.resumo(ate)["percentil"] == geopolitica.resumo(_gpr().loc[:"2025-06-30"])["percentil"]
    assert geopolitica.resumo(df.iloc[:100]) == {"ok": False, "motivo": "histórico curto"}


# ------------------------------------------------------------------ inflação
def _meses(valores, inicio="2024-01-01"):
    return pd.Series(np.asarray(valores, dtype=float), index=pd.date_range(inicio, periods=len(valores), freq="MS"))


def test_acumulado_e_produto_e_nao_soma():
    a = inflacao.acumulado_12m(_meses([1.0] * 13))
    assert len(a) == 2 and a.iloc[-1] == pytest.approx((1.01 ** 12 - 1) * 100)          # 12,68 e não 12
    furo = _meses([1.0] * 13).drop(pd.Timestamp("2024-06-01"))
    assert inflacao.acumulado_12m(furo).empty                                         # mês faltando: não inventa


def test_indice_com_mes_faltando():
    i = _meses(100 * 1.002 ** np.arange(26))
    i.loc["2024-10-01"] = np.nan
    r = inflacao.indice_12m(i)
    assert pd.Period("2025-10") not in r.index and pd.Period("2025-11") in r.index
    assert r.iloc[-1] == pytest.approx((1.002 ** 12 - 1) * 100)


def test_juro_real():
    assert inflacao.juro_real(15.0, 5.0) == pytest.approx(9.5238, abs=1e-4)
    assert inflacao.juro_real(None, 5.0) is None and inflacao.juro_real(15.0, None) is None


# ------------------------------------------------------------------ mapa de relações
def _fech(n=300):
    rng = np.random.default_rng(7)
    comum, outro = rng.normal(0, 0.01, n), rng.normal(0, 0.01, n)
    ret = {"AAA": comum + rng.normal(0, 0.002, n), "ZZZ": outro, "BBB": comum + rng.normal(0, 0.002, n), "CON": -comum}
    return pd.DataFrame({k: 100 * np.cumprod(1 + v) for k, v in ret.items()}, index=pd.bdate_range("2025-01-02", periods=n))


def test_mapa_agrupa_quem_anda_junto():
    r = mapa_relacoes.calcular(_fech(), "1a")
    assert r["ok"] and r["dias"] == 252 and sorted(r["grupos"][0]) == ["AAA", "BBB"] and len(r["grupos"]) == 1
    assert len(r["espinha"]) == 3 and {r["espinha"][0]["a"], r["espinha"][0]["b"]} == {"AAA", "BBB"}
    assert r["opostos"][0]["r"] < -0.9 and "CON" in (r["opostos"][0]["a"], r["opostos"][0]["b"])
    m = np.array(r["matriz"])
    assert np.allclose(m, m.T) and np.allclose(np.diag(m), 1)
    i, j = r["ativos"].index("AAA"), r["ativos"].index("BBB")
    assert abs(i - j) == 1                                                             # parecidos lado a lado
    assert r["limiar_ruido"] == pytest.approx(2 / np.sqrt(252))


def test_mapa_casos_dificeis():
    f = _fech()
    f["IGUAL"] = f["AAA"]                          # par idêntico: a árvore não perde o ativo
    f["PARADO"] = 10.0                             # preço que não se mexe
    f["NOVO"] = np.nan
    f.loc[f.index[-10:], "NOVO"] = 5.0
    r = mapa_relacoes.calcular(f, "6m")
    assert set(r["fora"]) == {"PARADO", "NOVO"} and len(r["espinha"]) == len(r["ativos"]) - 1 == 4
    assert mapa_relacoes.calcular(f[["AAA"]], "1a")["motivo"] == "poucos_ativos"
    assert mapa_relacoes.calcular(_fech(45).iloc[:42].iloc[:41], "1a")["ok"]
    assert not mapa_relacoes.calcular(_fech(30), "1a")["ok"]


# ------------------------------------------------------------------ rotas
@pytest.fixture
def cliente(monkeypatch):
    smu.risco_geopolitico.limpar()
    smu.inflacao_juro_real.limpar()
    criar_conta("cliente", email="cliente@example.com")
    yield logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    smu.risco_geopolitico.limpar()
    smu.inflacao_juro_real.limpar()


def test_rotas_do_mundo_com_uma_fonte_fora(cliente, monkeypatch):
    monkeypatch.setattr(gpr, "diario", _gpr)
    monkeypatch.setattr(bcb, "serie", lambda c: _meses([15.0] * 36) if c == "432" else _meses([0.4] * 36))
    monkeypatch.setattr(fred, "serie", lambda c: (_ for _ in ()).throw(RuntimeError("fora do ar")))
    g = cliente.get("/api/mercado/geopolitica").json()
    assert g["ok"] and "Caldara" in g["credito"]
    j = cliente.get("/api/mercado/inflacao").json()
    por = {i["id"]: i for i in j["itens"]}
    assert por["ipca"]["doze"] == pytest.approx((1.004 ** 12 - 1) * 100) and not por["cpi"]["ok"]
    assert j["juros"][0]["real"] == pytest.approx(inflacao.juro_real(15.0, por["ipca"]["doze"]))
    assert j["juros"][1]["real"] is None and any("CPI" in a for a in j["avisos"])
    for rota in ("/api/mercado/geopolitica", "/api/mercado/inflacao"):
        assert TestClient(criar_app(aquecer=False)).get(rota).status_code == 401


def test_relacoes_so_para_o_dono(cliente, monkeypatch):
    f = _fech()
    monkeypatch.setattr(precos, "historico_grafico", lambda t, i: pd.DataFrame({"close": f[t]}))
    monkeypatch.setattr(s, "so_fechados", lambda df, a, agora=None: df)
    app = {"X-Analise-App": "1"}
    cid = cliente.post("/api/carteiras", json={"nome": "Teste"}, headers=app).json()["id"]
    assert cliente.get(f"/api/carteiras/{cid}/relacoes").json()["motivo"] == "poucos_ativos"
    from analisegrafica.acesso import carteira as ac
    uid = cliente.get("/api/auth/estado").json()["usuario"]["id"]
    for t in ("AAA", "BBB", "ZZZ"):
        ac.adicionar(uid, cid, t)
    r = cliente.get(f"/api/carteiras/{cid}/relacoes?periodo=6m").json()
    assert r["ok"] and r["dias"] == 126 and sorted(r["ativos"]) == ["AAA", "BBB", "ZZZ"]
    assert cliente.get(f"/api/carteiras/{cid}/relacoes?periodo=9z").status_code == 422
    criar_conta("cliente", email="outra@example.com")
    outra = logar(TestClient(criar_app(aquecer=False)), "outra@example.com")
    assert outra.get(f"/api/carteiras/{cid}/relacoes").status_code == 404


# ------------------------------------------------------------------ rastreador
def test_formulas_prontas_compilam_e_nao_olham_o_futuro():
    n = 420
    rng = np.random.default_rng(3)
    c = pd.DataFrame({t: 50 * np.cumprod(1 + rng.normal(0.001, 0.008, n)) for t in ("AAA", "BBB")}, index=pd.bdate_range("2025-01-02", periods=n))
    v = pd.DataFrame(1e6, index=c.index, columns=c.columns)
    novas = [p for p in rastreador.PRONTOS if p["id"] in ("momento_12_1", "canal_55", "tendencia_perto_da_maxima", "calma_em_alta")]
    assert len(novas) == 4 and len({p["id"] for p in rastreador.PRONTOS}) == len(rastreador.PRONTOS)
    for p in novas:
        f = fm.compilar(p["formula"])
        cheio = fm.avaliar(f, fm.Dados(c, c * 1.01, c * 0.99, c, v))
        corte = fm.avaliar(f, fm.Dados(*(x.iloc[:400] for x in (c, c * 1.01, c * 0.99, c, v))))
        pd.testing.assert_frame_equal(cheio.iloc[:400], corte)
        assert cheio.to_numpy().any(), p["id"]


def test_dia_furado_na_fonte_nao_apaga_as_medias():
    """O caso de 23/12/2026: 1 de 5 ativos trouxe o pregão que a fonte não tinha para os outros."""
    c = pd.DataFrame({t: np.linspace(100, 160, 260) for t in "ABCDE"}, index=pd.bdate_range("2025-12-26", periods=260))
    c.iloc[:100, 0] = np.nan                                       # A é novo: poucos preços no começo não é furo
    furado = c.copy()
    furado.iloc[-2, 1:] = np.nan
    lote = lambda x: {k: x.copy() for k in bl.CAMPOS}              # noqa: E731
    f = fm.compilar("fechamento > mm(fechamento, 50)")
    ver = lambda l: int(fm.avaliar(f, fm.Dados(*(l[k] for k in bl.CAMPOS))).iloc[-1].sum())   # noqa: E731
    assert ver(lote(furado)) == 1                                  # antes: só quem tinha o dia passava
    limpo = bl.sem_barras_furadas(lote(furado))
    assert ver(limpo) == 5 and len(limpo["close"]) == 259 and len(limpo["volume"]) == 259
    assert len(bl.sem_barras_furadas(lote(c))["close"]) == 260
    dois = {k: v[["A", "B"]] for k, v in lote(furado).items()}
    assert len(bl.sem_barras_furadas(dois)["close"]) == 260        # com 1 ou 2 ativos não há maioria para comparar


def test_cambio_entra_no_dia_certo():
    """O "fechamento" diário de um par =X no Yahoo é o do começo do dia: sem corrigir, a relação some (dados/cambio.py)."""
    from analisegrafica.dados import cambio
    f = _fech()["AAA"]
    f = f[f.index.weekday < 5]
    cru = pd.DataFrame({"open": f.shift(1).bfill(), "close": f.shift(1).bfill()}).assign(high=f * 1.01, low=f * 0.98, volume=0)    # como a fonte entrega
    fora = pd.DataFrame({"ETF": f, "PAR": cru["close"]}).dropna()
    assert abs(mapa_relacoes.calcular(fora, "1a")["espinha"][0]["r"]) < 0.2
    certo = pd.DataFrame({"ETF": f, "PAR": cambio.corrigir(cru, float(f.iloc[-1]))["close"]})
    assert mapa_relacoes.calcular(certo, "1a")["espinha"][0]["r"] == pytest.approx(1)
