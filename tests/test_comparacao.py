"""Comparação de dois ativos (sessão 08). Sem internet."""
import numpy as np
import pandas as pd

from analisegrafica.analise import comparacao


def _precos(r, inicio=100.0, idx=None):
    return pd.Series(inicio * np.exp(np.cumsum(r)), index=idx)


def test_retornos_juntos_dao_correlacao_forte_e_beta():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2025-01-01", periods=300)
    comum = rng.normal(0, 0.01, 300)
    a = _precos(1.5 * comum + rng.normal(0, 0.003, 300), idx=idx)
    b = _precos(comum, idx=idx)
    r = comparacao.analisar(a, b)
    assert r["disponivel"] and r["faixa"] == "forte" and r["pearson"] > 0.9
    assert 1.3 < r["beta"] < 1.7 and r["estavel"]
    assert r["mesma_direcao"] > r["mesma_direcao_acaso"]
    assert r["pearson_ic95"][0] < r["pearson"] < r["pearson_ic95"][1]


def test_duas_tendencias_de_alta_independentes_nao_sao_movimento_conjunto():
    """O erro clássico: os dois preços sobem, mas os retornos não têm nada a ver."""
    rng = np.random.default_rng(2)
    idx = pd.bdate_range("2025-01-01", periods=250)
    a = _precos(0.004 + rng.normal(0, 0.01, 250), idx=idx)
    b = _precos(0.004 + rng.normal(0, 0.01, 250), idx=idx)
    assert np.corrcoef(a, b)[0, 1] > 0.8                        # os NÍVEIS "correlacionam"…
    r = comparacao.analisar(a, b)
    assert r["retorno_a"] > 0.5 and r["retorno_b"] > 0.5
    assert r["faixa"] == "sem relação" or r["p_valor"] > 0.05   # …os movimentos não
    assert "coincidência" in r["leitura"]


def test_alinha_acao_e_cripto_sem_fim_de_semana():
    dias = pd.date_range("2025-01-01", periods=120, freq="D")
    uteis = dias[dias.dayofweek < 5]
    rng = np.random.default_rng(3)
    cripto = _precos(rng.normal(0, 0.02, len(dias)), idx=dias)
    acao = _precos(rng.normal(0, 0.01, len(uteis)), idx=uteis)
    df = comparacao.alinhar(acao, cripto)
    assert len(df) == len(uteis) and (df.index.dayofweek < 5).all()


def test_poucos_pontos_avisa():
    idx = pd.bdate_range("2025-01-01", periods=10)
    r = comparacao.analisar(pd.Series(range(1, 11), index=idx, dtype=float), pd.Series(range(2, 12), index=idx, dtype=float))
    assert r["disponivel"] is False and "poucos" in r["motivo"]


# ------------------------------------------------------------------ serviço: mesmo relógio do gráfico
from analisegrafica import ativos  # noqa: E402
from analisegrafica.api import servicos  # noqa: E402


def _barras_ny_60m(dias=3):
    """Ação: barras de 60 min do Yahoo começam em :30 (9:30 … 15:30), no fuso de Nova York."""
    idx = []
    for d in pd.bdate_range("2026-11-10", periods=dias):
        idx += list(pd.date_range(d + pd.Timedelta(hours=9, minutes=30), periods=7, freq="60min"))
    idx = pd.DatetimeIndex(idx).tz_localize("America/New_York")
    c = np.linspace(100, 110, len(idx))
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)


def _cripto_5m(inicio="2026-11-09", dias=6):
    idx = pd.date_range(inicio, periods=dias * 288, freq="5min", tz="UTC")
    c = np.arange(len(idx), dtype=float) + 1000  # o fechamento identifica a barra
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)


def test_intraday_acao_x_cripto_usa_o_fechamento_que_termina_na_barra(monkeypatch):
    acao, cripto = _barras_ny_60m(), _cripto_5m()
    monkeypatch.setattr(servicos.precos, "intraday", lambda t, i="5m": cripto)
    sa, sb = servicos._fechamentos_alinhados(acao, ativos.classificar("BTC-USD"), "60m")
    assert len(sb) == len(acao)  # cripto negocia sempre: toda barra da ação tem par
    # barra 9:30–10:30 de NY (14:30–15:30 UTC): vale o fechamento da barra de 5 min que termina às 15:30 UTC
    t0 = acao.index[0].tz_localize(None)
    esperado = cripto["close"][cripto.index == pd.Timestamp("2026-11-10 15:25", tz="UTC")].iloc[0]
    assert sb.loc[t0] == esperado and sa.index.equals(acao.index.tz_localize(None))
    # a barra das 15:30 dura só até o fechamento (16:00 NY = 21:00 UTC), não até 16:30
    ultima = acao.index[6].tz_localize(None)
    assert sb.loc[ultima] == cripto["close"][cripto.index == pd.Timestamp("2026-11-10 20:55", tz="UTC")].iloc[0]


def test_intraday_cripto_x_acao_nao_repete_preco_velho_fora_do_pregao(monkeypatch):
    idx = pd.date_range("2026-11-10", periods=4 * 96, freq="15min", tz="UTC")
    cripto = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(len(idx)) + 1.0, "volume": 1.0},
                          index=idx)
    acao5 = []
    for d in pd.bdate_range("2026-11-10", periods=3):
        acao5 += list(pd.date_range(d + pd.Timedelta(hours=9, minutes=30), periods=78, freq="5min"))
    acao5 = pd.DatetimeIndex(acao5).tz_localize("America/New_York")
    acao = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(len(acao5)) + 1.0, "volume": 1.0},
                        index=acao5)
    monkeypatch.setattr(servicos.precos, "intraday", lambda t, i="5m": acao)
    sa, sb = servicos._fechamentos_alinhados(cripto, ativos.classificar("NVDA", "EQUITY"), "15m")
    horas_ny = (sb.index.tz_localize("UTC").tz_convert("America/New_York"))
    minutos = horas_ny.hour * 60 + horas_ny.minute
    # só barras de 15 min inteiras dentro do pregão (9:30–16:00 de NY); nenhuma de madrugada
    assert len(sb) == 3 * 26 and minutos.min() >= 9 * 60 + 30 and minutos.max() <= 15 * 60 + 45


def test_diario_e_semanal_alinham_por_dia_e_por_semana(monkeypatch):
    uteis = pd.bdate_range("2026-01-05", periods=60)
    acao = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(60) + 1.0, "volume": 1.0}, index=uteis)
    corridos = pd.date_range("2026-01-05", periods=84, freq="D")
    cripto = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(84) + 1.0, "volume": 1.0},
                          index=corridos)
    monkeypatch.setattr(servicos, "_historico", lambda t, i: cripto)
    _, sb = servicos._fechamentos_alinhados(acao, ativos.classificar("BTC-USD"), "1d")
    assert len(sb) == 60 and (sb.index.dayofweek < 5).all()
    # semanal: ação rotulada na segunda, cripto rotulada no domingo anterior → mesma semana? não: domingo é a
    # semana anterior; rotulamos a cripto na segunda e a ação na sexta (âncoras diferentes, mesma semana)
    seg = pd.date_range("2026-01-05", periods=10, freq="W-MON")
    sex = seg + pd.Timedelta(days=4)
    acao_s = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(10) + 1.0, "volume": 1.0}, index=sex)
    cripto_s = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(10) + 50.0, "volume": 1.0},
                            index=seg)
    monkeypatch.setattr(servicos, "_historico", lambda t, i: cripto_s)
    _, sbs = servicos._fechamentos_alinhados(acao_s, ativos.classificar("BTC-USD"), "1wk")
    assert len(sbs) == 10 and sbs.iloc[0] == 50.0 and sbs.index.equals(acao_s.index)


def test_rota_comparar(monkeypatch):
    from fastapi.testclient import TestClient

    from conftest import criar_conta, logar
    from analisegrafica.api.app import criar_app

    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2026-03-02", periods=130)
    comum = rng.normal(0, 0.01, 130)

    def df(r):
        c = 100 * np.exp(np.cumsum(r))
        return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)

    dados = {"TST": df(comum + rng.normal(0, 0.004, 130)), "SPY": df(comum)}
    monkeypatch.setattr(servicos, "ativo", lambda t: ativos.classificar(t.upper(), "EQUITY"))
    monkeypatch.setattr(servicos, "_historico", lambda t, i: dados[t])
    monkeypatch.setattr(servicos.precos, "perfil", lambda t: {"nome": "SPDR S&P 500"})
    servicos.comparar.limpar()
    criar_conta("cliente", email="cliente@example.com")
    cli = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = cli.get("/api/ativos/TST/comparar?com=SPY&intervalo=1d&periodo=tudo")
    assert r.status_code == 200
    d = r.json()
    assert d["com"] == "SPY" and d["nome_com"] == "SPDR S&P 500" and d["disponivel"]
    assert len(d["linha"]) == 130 and d["linha"][0]["time"] == int(idx[0].value // 10 ** 9)
    assert d["razao"][0]["value"] == 100 and d["faixa"].startswith("forte") and d["movel"]
    assert cli.get("/api/ativos/TST/comparar?com=TST&intervalo=1d").status_code == 422
    assert cli.get("/api/ativos/TST/comparar?intervalo=1d").status_code == 422  # "com" é obrigatório
    # a janela restringe as estatísticas, não a linha: a linha cobre o histórico todo
    j = cli.get("/api/ativos/TST/comparar?com=SPY&intervalo=1d&periodo=1m").json()
    assert len(j["linha"]) == 130 and j["n"] < 30


def test_grafico_completo_entrega_todo_o_historico(monkeypatch):
    from fastapi.testclient import TestClient

    from conftest import criar_conta, logar
    from analisegrafica.api.app import criar_app

    idx = pd.bdate_range("2001-01-02", periods=6000)
    c = np.linspace(10, 200, 6000)
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)
    monkeypatch.setattr(servicos, "ativo", lambda t: ativos.classificar("TST", "EQUITY"))
    monkeypatch.setattr(servicos, "_historico", lambda t, i: df)
    criar_conta("cliente", email="cliente@example.com")
    cli = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    d = cli.get("/api/ativos/TST/grafico/completo?intervalo=1d").json()
    assert len(d["velas"]) == 6000 and d["velas"][0]["time"] == int(idx[0].value // 10 ** 9)  # desde o 1º pregão
    assert set(d["medias"]) == {"MM20", "MM50", "MM200"} and d["intraday"] is False and d["intervalo"] == "1d"
    assert cli.get("/api/ativos/TST/grafico/completo?intervalo=2m").status_code == 422
    sem = cli.get("/api/ativos/TST/grafico/completo?intervalo=1mo").json()
    assert set(sem["medias"]) == {"MM12 meses"}
