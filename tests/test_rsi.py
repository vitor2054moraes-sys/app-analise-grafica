"""RSI com configuração fácil (sessão 08). Sem internet."""
import numpy as np
import pandas as pd
import pytest

from analisegrafica.analise import rsi as m

# exemplo clássico da StockCharts ("Relative Strength Index (RSI)", planilha de 14 períodos). A planilha usa
# fechamentos com 4 casas; arredondados a 2 casas o RSI muda na 2ª casa decimal (70,46 em vez de 70,53).
STOCKCHARTS = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826, 45.8931,
               46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328, 46.4116, 46.2222, 45.6439, 46.2122, 46.2521,
               45.7137, 46.4515, 45.7835, 45.3548, 44.0288, 44.1783, 44.2181, 44.5672, 43.4205, 42.6628, 43.1314]
ESPERADO = [70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93, 63.26, 56.06, 62.38, 54.71, 50.42, 39.99, 41.46,
            41.87, 45.46, 37.30, 33.08, 37.77]


def _serie(valores, inicio="2025-01-01"):
    return pd.Series(valores, index=pd.bdate_range(inicio, periods=len(valores)), dtype=float)


def test_igual_ao_exemplo_da_stockcharts_e_ao_tradingview():
    r = m.rsi(_serie(STOCKCHARTS), 14)
    assert r.iloc[:14].isna().all()
    np.testing.assert_allclose(r.iloc[14:].to_numpy(), ESPERADO, atol=0.01)


def test_bordas_parado_so_alta_so_queda():
    assert m.rsi(_serie([10.0] * 30), 14).dropna().eq(50).all()
    assert m.rsi(_serie(np.arange(1, 31)), 14).dropna().eq(100).all()
    assert m.rsi(_serie(np.arange(31, 1, -1)), 14).dropna().eq(0).all()


def test_buraco_no_meio_recomeca_sem_inventar_preco():
    x = list(np.linspace(10, 20, 30)) + [np.nan] + list(np.linspace(20, 10, 30))
    r = m.rsi(_serie(x), 5)
    assert np.isnan(r.iloc[30]) and r.iloc[31:36].isna().all()  # 5 barras para recomeçar
    assert r.iloc[36] == 0 and r.iloc[29] == 100


def test_cruzamentos_feitos_a_mao():
    r = _serie([50, 35, 29, 25, 31, 50, 71, 75, 69, 50])
    tipos = [(e["tipo"], e["data"][:10]) for e in m.cruzamentos(r, 70, 30)]
    d = [x.strftime("%Y-%m-%d") for x in r.index]
    assert tipos == [("entrou_sobrevenda", d[2]), ("saiu_sobrevenda", d[4]), ("entrou_sobrecompra", d[6]),
                     ("saiu_sobrecompra", d[8])]


def _duas_quedas():
    """Queda forte até um fundo; repique; queda LENTA até um fundo mais baixo → divergência de alta."""
    p = [100.0] * 10
    p += list(np.linspace(100, 80, 6)[1:])       # queda forte: RSI bem baixo no 1º fundo
    p += list(np.linspace(80, 92, 12)[1:])       # repique
    p += list(np.linspace(92, 78, 25)[1:])       # queda lenta e longa: fundo mais baixo, RSI mais alto
    p += list(np.linspace(78, 90, 15)[1:])
    return _serie(p)


def test_divergencia_de_alta_detectada():
    c = _duas_quedas()
    r = m.rsi(c, 14)
    divs = m.divergencias(c, r, k=5)
    alta = [d for d in divs if d["tipo"] == "alta"]
    assert alta, divs
    d = alta[-1]
    assert d["preco_2"] < d["preco_1"] and d["rsi_2"] > d["rsi_1"]
    # só é conhecida k barras depois do 2º fundo
    assert pd.Timestamp(d["confirmada_em"]) == c.index[c.index.get_loc(pd.Timestamp(d["data_2"])) + 5]


def test_divergencias_nao_olham_o_futuro():
    rng = np.random.default_rng(11)
    c = _serie(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 700))))
    completo = m.divergencias(c, m.rsi(c, 14))
    for corte in (250, 400, 699):
        parcial = c.iloc[:corte + 1]
        ate = m.divergencias(parcial, m.rsi(parcial, 14))
        limite = parcial.index[-1].isoformat()
        assert ate == [d for d in completo if d["confirmada_em"] <= limite]


def test_sem_sobreposicao():
    assert m._sem_sobreposicao(np.array([10, 12, 14, 15, 30]), 5) == [10, 15, 30]


def test_passeio_aleatorio_quase_nunca_tem_vantagem():
    """Calibração: sem efeito nenhum, a correção (BH a 10%) deve segurar os falsos positivos."""
    com_vantagem = 0
    for semente in range(40):
        rng = np.random.default_rng(1000 + semente)
        c = _serie(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, 1500))))
        e = m.analisar(c, 14, 70, 30)["estudo"]
        com_vantagem += any(s["veredito"] == "vantagem" for s in e["sinais"])
    assert com_vantagem <= 6, com_vantagem  # ≤ 15% das sementes com algum falso positivo


def test_efeito_plantado_aparece():
    """Ciclos: queda forte (entra em sobrevenda no meio dela) seguida SEMPRE de alta forte por 25 barras."""
    rng = np.random.default_rng(5)
    r = []
    for _ in range(45):
        r += list(rng.normal(-0.03, 0.005, 6))   # derruba o RSI
        r += list(rng.normal(0.012, 0.005, 25))  # e sobe forte depois
        r += list(rng.normal(0.0, 0.01, 30))     # ruído
    c = _serie(100 * np.exp(np.cumsum(r)))
    e = m.analisar(c, 14, 70, 30, horizontes=(10, 20))["estudo"]
    ver = {(x["sinal"], x["horizonte"]): x for x in e["sinais"]}
    for chave in (("entrou_sobrevenda", 20), ("saiu_sobrevenda", 10)):
        s = ver[chave]
        assert s["n"] >= 30 and s["excesso"] > 0.05 and s["q"] < 1e-4 and s["veredito"] == "vantagem", chave
    # em 10 barras a entrada ainda pega o resto da queda: o estudo NÃO inventa vantagem ali
    assert ver[("entrou_sobrevenda", 10)]["veredito"] == "sem_vantagem"


def test_estudo_compara_com_a_taxa_base_e_explica():
    rng = np.random.default_rng(3)
    c = _serie(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 900))))
    e = m.analisar(c)["estudo"]
    assert set(e["base"]) == {"5", "10", "20"} and len(e["sinais"]) == 18
    assert all(s["veredito"] in ("vantagem", "sem_vantagem", "poucos") and s["motivo"] for s in e["sinais"])
    poucos = [s for s in e["sinais"] if s["n"] < m.MIN_EVENTOS]
    assert all(s["veredito"] == "poucos" for s in poucos)


def test_atual_e_leitura_sem_recomendacao():
    c = _serie(list(np.linspace(100, 140, 40)))
    a = m.analisar(c)["atual"]
    assert a["zona"] == "sobrecompra" and a["valor"] == 100 and a["barras_na_zona"] >= 20
    texto = a["leitura"].lower()
    assert "sobrecompra" in texto and "compre" not in texto and "venda" not in texto


@pytest.mark.parametrize("n,sc,sv", [(1, 70, 30), (51, 70, 30), (14, 40, 30), (14, 70, 60), (14, 70, 70), (14.5, 70, 30)])
def test_configuracao_invalida(n, sc, sv):
    with pytest.raises(ValueError):
        m.validar_config(n, sc, sv)


def test_presets_validos():
    for p in m.PRESETS:
        assert m.validar_config(p["n"], p["sobrecompra"], p["sobrevenda"])


def test_rota_rsi(monkeypatch):
    from fastapi.testclient import TestClient

    from conftest import criar_conta, logar
    from analisegrafica import ativos
    from analisegrafica.api import servicos
    from analisegrafica.api.app import criar_app

    rng = np.random.default_rng(9)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.02, 2600)))
    idx = pd.bdate_range("2015-01-02", periods=2600)
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)
    monkeypatch.setattr(servicos, "ativo", lambda t: ativos.classificar("TST", "EQUITY"))
    monkeypatch.setattr(servicos, "_diario", lambda t: df)
    servicos.rsi_ativo.limpar()
    criar_conta("cliente", email="cliente@example.com")
    cli = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = cli.get("/api/ativos/TST/rsi?periodo=1a&n=14&sobrecompra=70&sobrevenda=30")
    assert r.status_code == 200
    d = r.json()
    assert d["config"] == {"n": 14, "sobrecompra": 70, "sobrevenda": 30} and len(d["presets"]) == 5
    assert 240 <= len(d["velas"]) <= 262 and d["rsi"] and d["velas"][-1]["time"] == d["rsi"][-1]["time"]
    assert d["custo"] == pytest.approx(0.001) and len(d["estudo"]["sinais"]) == 18 and d["atual"]["leitura"]
    assert cli.get("/api/ativos/TST/rsi?n=14&sobrecompra=50&sobrevenda=50").status_code == 422  # sv tem de ser < sc
    assert cli.get("/api/ativos/TST/rsi?n=1").status_code == 422
    assert cli.get("/api/ativos/TST/rsi?periodo=1d").status_code == 422
