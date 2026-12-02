"""Movimentos parecidos (sessão 19): busca em outros ativos, sem olhar o futuro, sem repetir o mesmo caso e com
validação fora da amostra. Sem internet."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import criar_conta, logar
from analisegrafica.analise import analogos as an
from analisegrafica.api import servicos as s
from analisegrafica.api.app import criar_app


def _serie(c: np.ndarray, inicio="2012-01-02", unidade="ns") -> pd.DataFrame:
    idx = pd.bdate_range(inicio, periods=len(c)).as_unit(unidade)
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.004, "low": np.minimum(o, c) * 0.996, "close": c,
                         "volume": 1e6}, index=idx)


def _passeio(n=1500, semente=1) -> np.ndarray:
    return 100 * np.exp(np.cumsum(np.random.default_rng(semente).normal(0.0002, 0.012, n)))


MARCA = np.r_[np.linspace(0, -0.25, 20), np.linspace(-0.25, 0.10, 20)]   # queda forte e recuperação: um "V" raro


def _com_marca(c: np.ndarray, fim: int) -> np.ndarray:
    """Põe o "V" nas 40 barras que terminam em `fim` (o resto da série anda junto)."""
    c = c.copy()
    ini = fim - 39
    alvo = c[ini - 1] * np.exp(MARCA)
    c[fim + 1:] *= alvo[-1] / c[fim]
    c[ini:fim + 1] = alvo
    return c


def test_acha_o_mesmo_movimento_em_outro_ativo_e_nao_olha_o_futuro():
    a = _serie(_com_marca(_passeio(semente=2), 700))
    b = _serie(_passeio(semente=3))
    q = _serie(_com_marca(_passeio(1000, semente=4), 999), inicio="2015-06-01")
    base = an.montar({"A": a, "B": b})
    x = an.consulta(q)
    hoje = int(q.index[-1].value)
    esc = an.buscar(base, x, hoje + 1)
    i, d = esc[0]
    assert base.tickers[base.serie[i]] == "A" and abs(int(base.T[i]) - 700) <= 2 and d < esc[-1][1]
    # nada cujo desfecho só se soube depois do limite
    limite = int(a.index[600].value)
    assert all(base.fim[j] < limite for j, _ in an.buscar(base, x, limite))
    assert all(base.tickers[base.serie[j]] != "A" or base.T[j] < 600 for j, _ in an.buscar(base, x, limite))


def test_um_por_ativo_a_cada_horizonte_dois_por_semana_e_sem_se_sobrepor_a_si_mesmo():
    series = {f"S{k}": _serie(_passeio(1200, semente=10 + k)) for k in range(6)}
    base = an.montar(series)
    x = an.consulta(series["S0"])
    n0 = len(series["S0"])
    esc = an.buscar(base, x, int(series["S0"].index[-1].value) + 1, excluir=(0, n0 - an.JANELA))
    assert len(esc) == an.K
    por_serie: dict[int, list[int]] = {}
    semanas: dict[int, int] = {}
    for i, _ in esc:
        s_, t = int(base.serie[i]), int(base.T[i])
        assert all(abs(t - u) >= an.HORIZONTE for u in por_serie.get(s_, []))
        por_serie.setdefault(s_, []).append(t)
        w = int((base.data[i] + an._SEGUNDA_NS) // an._SEMANA_NS)
        semanas[w] = semanas.get(w, 0) + 1
        assert not (s_ == 0 and t >= n0 - an.JANELA)            # janela que se sobrepõe à consultada
    assert max(semanas.values()) <= an.MAX_POR_SEMANA


def test_datas_em_segundos_viram_nanossegundos():
    """O histórico do app vem em datetime64[s]: a base precisa das datas em ns (senão "semana" e "antes de" erram)."""
    df = _serie(_passeio(300), unidade="s")
    base = an.montar({"X": df})
    assert int(base.data[0]) == int(pd.Timestamp(df.index[an.JANELA - 1]).value)


def test_passeio_aleatorio_nao_tem_vantagem():
    series = {f"S{k}": _serie(_passeio(1500, semente=30 + k)) for k in range(5)}
    base = an.montar(series)
    val = an.validar(base, n=120)
    assert val["n"] >= 30 and abs(val["auc"] - 0.5) < 0.12
    v = an.veredito(25, 5, base.taxa_base, val)          # 83% parece muito, mas a validação não confirma
    assert v["veredito"] == "sem_vantagem" and "AUC" in v["motivo"] and "," in v["motivo"]
    assert an.veredito(3, 2, 0.5, {"auc": 0.9, "n": 200})["veredito"] == "poucos"
    forte = {"auc": 0.62, "p_auc": 0.001, "n": 300}
    assert an.veredito(25, 5, 0.5, forte)["veredito"] == "vantagem"
    assert an.veredito(25, 5, 0.5, forte | {"p_auc": 0.2})["veredito"] == "sem_vantagem"     # AUC alta por sorte
    assert an.veredito(16, 14, 0.5, forte)["veredito"] == "sem_vantagem"                      # igual à taxa-base


def test_caso_para_a_tela():
    df = _serie(_passeio(400))
    base = an.montar({"X": df})
    i = int(np.flatnonzero(base.T == 200)[0])
    c = an.caso(base, i, 0.5)
    assert c["ticker"] == "X" and len(c["caminho"]) == an.JANELA + an.HORIZONTE and c["caminho"][an.JANELA - 1] == 1.0
    assert c["desfecho"] in ("subiu", "desceu", "nenhum") and c["inicio"] < c["fim"]


# ------------------------------------------------------------------ API
@pytest.fixture
def series_fixas(monkeypatch):
    dados = {t: _serie(_passeio(1300, semente=50 + k)) for k, t in enumerate(["AAPL", "MSFT", "KO", "SPY", "TESTE"])}
    monkeypatch.setattr(s, "_carregar_calibracao", lambda t, e: dados.get(t, dados["SPY"]))
    monkeypatch.setattr(s, "_diario", lambda t: dados.get(t, dados["SPY"]))
    monkeypatch.setattr(s, "_tickers_analogos", lambda u: ["AAPL", "MSFT", "KO", "SPY"])
    monkeypatch.setattr(s, "_validacao_analogos", lambda u, e, b: an.validar(b, n=60))
    monkeypatch.setattr(s, "ativo", lambda texto: s.classificar(texto.upper(), "EQUITY"))
    s.base_analogos.limpar()
    s.analogos.limpar()
    yield dados
    s.base_analogos.limpar()
    s.analogos.limpar()


def test_rota_dos_movimentos_parecidos(series_fixas):
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/ativos/TESTE/analogos", params={"periodo": "1a"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["escala"] == "diario" and j["escala_nome"] == "diário" and len(j["caminho"]) == an.JANELA
    assert 0 < len(j["casos"]) <= an.K and j["veredito"] in ("vantagem", "sem_vantagem", "poucos")
    assert "TESTE" in j["universo"]                                       # o próprio passado também entra
    assert all(x["inicio"] < x["fim"] and isinstance(x["fim_ts"], int) for x in j["casos"])
    assert "não diz o que fazer" in j["nota"]
    assert TestClient(criar_app(aquecer=False)).get("/api/ativos/TESTE/analogos").status_code == 401


def test_base_parcial_nao_fica_guardada(series_fixas, monkeypatch):
    """Revisão ECC (sessão 22): com a fonte fora para a maioria, a base (e a validação) não é montada nem guardada."""
    from analisegrafica.dados.valor_mercado import FonteIndisponivel

    def so_um(t, e):
        if t != "AAPL":
            raise RuntimeError("fora")
        return series_fixas["AAPL"]

    monkeypatch.setattr(s, "_carregar_calibracao", so_um)
    s.base_analogos.limpar()
    with pytest.raises(FonteIndisponivel, match="1 de 4"):
        s.base_analogos("acoes", "diario")


def test_calibracao_parcial_nao_fica_guardada():
    from analisegrafica.analise import padroes as an_pad

    def fora(t, e):
        raise RuntimeError("sem internet")

    assert an_pad.calibracao_cacheada(["ZZTESTE1", "ZZTESTE2", "ZZTESTE3"], "diario_teste", fora) is None
