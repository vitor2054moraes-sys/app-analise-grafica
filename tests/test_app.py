"""Testes do app (sessão 03): análise gráfica, risco, medo, eventos, capital, 13F e API.

Sem internet: dados sintéticos e a API com o aquecimento desligado.
"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from analisegrafica import ativos
from analisegrafica.analise import capital, fluxo, medo, padroes, risco
from analisegrafica.dados import eventos, sec13f


def _diario(n=900, seed=3, deriva=0.0004):
    rng = np.random.default_rng(seed)
    close = 50 * np.exp(np.cumsum(rng.normal(deriva, 0.015, n)))
    abre = close * np.exp(rng.normal(0, 0.004, n))
    alto = np.maximum(close, abre) * (1 + np.abs(rng.normal(0, 0.006, n)))
    baixo = np.minimum(close, abre) * (1 - np.abs(rng.normal(0, 0.006, n)))
    idx = pd.bdate_range("2022-01-03", periods=n)
    return pd.DataFrame({"open": abre, "high": alto, "low": baixo, "close": close,
                         "volume": rng.lognormal(15, 0.3, n)}, index=idx)


def _cunha_ascendente():
    """Oscilação entre duas retas que SOBEM e CONVERGEM (fundos sobem mais rápido)."""
    n = 85                        # as retas só se cruzam em i=100: a figura ainda está aberta
    i = np.arange(n, dtype=float)
    sup = 100 + 0.20 * i          # resistência
    inf = 90 + 0.30 * i           # suporte (mais inclinado -> converge)
    fase = (np.sin(i / 4.0) + 1) / 2
    close = inf + (sup - inf) * fase
    idx = pd.bdate_range("2025-01-02", periods=n)
    return pd.DataFrame({"open": close, "high": close + 0.15, "low": close - 0.15, "close": close,
                         "volume": np.linspace(2e6, 1e6, n)}, index=idx)


# ------------------------------------------------------------------ análise gráfica
def test_zigzag_nao_olha_o_futuro():
    """O pivô confirmado na barra c deve ser o MESMO usando só os dados até c."""
    df = _diario()
    h, l, c = (df[k].to_numpy() for k in ("high", "low", "close"))
    a = padroes.atr(df)
    todos = padroes.zigzag(h, l, a)
    assert len(todos) > 10
    for p in todos[3:12]:
        assert p.c >= p.i
        corte = p.c + 1
        parcial = padroes.zigzag(h[:corte], l[:corte], padroes.atr(df.iloc[:corte]))
        assert any(q.i == p.i and q.tipo == p.tipo and q.c == p.c for q in parcial)


def test_deteccao_usa_so_o_passado():
    """Classificar em T com a série inteira = classificar em T com a série cortada em T."""
    df = _diario(seed=7)
    h, l, c = (df[k].to_numpy() for k in ("high", "low", "close"))
    a = padroes.atr(df)
    ps = padroes.zigzag(h, l, a)
    for j in range(5, len(ps)):
        T = ps[j].c
        cheio = padroes.classificar(ps[:j + 1], c, h, l, a, T)
        cortado = padroes.classificar(ps[:j + 1], c[:T + 1], h[:T + 1], l[:T + 1], a[:T + 1], T)
        assert (cheio is None) == (cortado is None)
        if cheio:
            assert cheio.tipo == cortado.tipo


def test_reconhece_cunha_ascendente():
    df = _cunha_ascendente()
    res = padroes.analisar(df, intraday=False, calibracao=None)
    assert res["disponivel"]
    tipos = [f["tipo"] for f in res["figuras"]]
    assert "cunha_ascendente" in tipos
    fig = res["figuras"][tipos.index("cunha_ascendente")]
    assert fig["vies_classico"] == "baixa"
    assert len(fig["linhas"]) == 2 and fig["construcao"]
    # sem calibração o app não inventa probabilidade
    assert fig["estatistica"]["disponivel"] is False


def test_benjamini_hochberg():
    q = padroes._benjamini_hochberg({"a": 0.004, "b": 0.019, "c": 0.039, "d": 0.5})
    assert q["a"] == pytest.approx(0.016) and q["b"] == pytest.approx(0.038)
    assert q["c"] == pytest.approx(0.052) and q["d"] == pytest.approx(0.5)
    assert all(q[k] >= p for k, p in {"a": 0.004, "b": 0.019, "c": 0.039, "d": 0.5}.items())


def test_barreira_tripla():
    c = np.array([10, 10, 10, 13, 13], float)
    a = np.ones(5)
    assert padroes.barreira(c, c, c, a, 0, b=2, horizonte=4) == 1
    c2 = np.array([10, 9, 7.5, 7, 7], float)
    assert padroes.barreira(c2, c2, c2, a, 0, b=2, horizonte=4) == -1
    assert padroes.barreira(c, c, c, a, 3, b=2, horizonte=4) is None  # janela incompleta


def test_calibracao_compara_com_taxa_base():
    series = {f"S{k}": _diario(seed=k) for k in range(4)}
    cal = padroes.calibrar(series)
    assert 0 < cal["taxa_base_sobe"] < 1 and cal["n_base"] > 100
    for est in cal["figuras"].values():
        assert est["sobe"] + est["desce"] == est["n"]
        lo, hi = est["ic95_sobe"]
        assert lo <= est["p_sobe"] <= hi
        # em passeio aleatório, "vantagem" precisa ser rara
    assert sum(e["vantagem"] for e in cal["figuras"].values()) <= 2


# ------------------------------------------------------------------ risco
def test_risco_drawdown_e_amostra_pequena():
    idx = pd.bdate_range("2026-01-05", periods=4)
    s = pd.Series([100, 110, 99, 120], index=idx, dtype=float)
    m = risco.metricas(s, None, 0.0, 252, "1m")
    assert m["retorno_total"] == pytest.approx(0.20)
    assert m["drawdown_max"] == pytest.approx(99 / 110 - 1)
    assert m["amostra_pequena"] and m["sharpe"] is None


def test_risco_beta_de_si_mesmo_e_um():
    df = _diario()
    m = risco.metricas(df["close"], df["close"], 0.02, 252, "1a")
    assert m["beta"] == pytest.approx(1.0) and m["correlacao"] == pytest.approx(1.0)
    assert m["volatilidade"] > 0 and m["var95"] > 0 and m["cvar95"] >= m["var95"]


# ------------------------------------------------------------------ medo
def test_medo_limites_e_faixas():
    d = fluxo.metricas_diarias(_diario(n=1400))
    comps = medo.componentes(d, 252)
    assert {c["chave"] for c in comps} >= {"momentum", "maxima_52s", "volatilidade", "fluxo_20d"}
    assert all(0 <= c["pontuacao"] <= 100 for c in comps)
    ind = medo.indice(comps)
    assert 0 <= ind["valor"] <= 100 and ind["faixa"] != "Indisponível"
    assert medo.faixa(10) == "Medo extremo" and medo.faixa(50) == "Neutro" and medo.faixa(90) == "Ganância extrema"
    assert len(medo.historico(d, 252)) > 100


def test_percentil_movel_nao_olha_o_futuro():
    x = pd.Series(np.random.default_rng(1).normal(size=600))
    cheio = medo.percentil_movel(x, 300, 100)
    cortado = medo.percentil_movel(x.iloc[:400], 300, 100)
    pd.testing.assert_series_equal(cheio.iloc[:400], cortado)


# ------------------------------------------------------------------ eventos
def test_datas_de_vencimento():
    assert eventos._terceira_sexta(2026, 11) == date(2026, 11, 20)
    assert eventos._terceira_sexta(2026, 12) == date(2026, 12, 18)
    assert eventos._ultima_sexta(2026, 11) == date(2026, 11, 27)
    vs = eventos.vencimentos_opcoes(date(2026, 11, 15))
    assert [v["data"] for v in vs][:2] == ["2026-11-20", "2026-12-18"]
    assert "quad witching" in vs[1]["titulo"]


def test_caixa_mostra_so_30_dias(monkeypatch):
    a = ativos.Ativo("TESTE", "acao")
    falsos = [eventos._ev(date(2026, 11, 17), "Balanço", "balanco", "ativo", "alta", "x"),
              eventos._ev(date(2026, 12, 20), "Longe", "fomc", "mercado", "alta", "x"),
              eventos._ev(date(2026, 11, 1), "Passado", "cpi", "mercado", "alta", "x")]
    monkeypatch.setattr(eventos, "do_ativo", lambda _a: falsos)
    for nome in ("fomc", "cpi", "feriados_nyse", "ipos"):
        monkeypatch.setattr(eventos, nome, lambda *_a, **_k: [])
    monkeypatch.setattr(eventos, "vencimentos_opcoes", lambda *_a: [])
    r = eventos.proximos(a, hoje=date(2026, 11, 15))
    assert [e["titulo"] for e in r["eventos"]] == ["Balanço"]
    assert r["eventos"][0]["dias_restantes"] == 2


# ------------------------------------------------------------------ capital e ativos
def test_fluxo_por_periodo_unidades():
    """O % do saldo não depende da unidade do volume (ações × dólares)."""
    d = fluxo.metricas_diarias(_diario())
    em_acoes = capital.fluxo_por_periodo(d, False)
    d2 = d.copy()
    d2["volume"] = d2["volume"] * d2["close"]
    d2["delta"] = d2["delta"] * d2["close"]
    em_dolar = capital.fluxo_por_periodo(d2, True)
    for x, y in zip(em_acoes, em_dolar):
        assert x["periodo"] == y["periodo"]
        assert x["saldo_pct"] == pytest.approx(y["saldo_pct"], rel=0.05, abs=0.01)
    assert [x["periodo"] for x in em_acoes] == ativos.PERIODOS


def test_normalizar_e_classificar():
    assert ativos.normalizar(" btc ") == "BTC-USD"
    assert ativos.normalizar("brk.b") == "BRK-B"
    assert ativos.classificar("eth").eh_cripto and ativos.classificar("ETH").dias_ano == 365
    assert ativos.classificar("SOL-USD").benchmark == "BTC-USD"
    assert ativos.classificar("NVDA", "EQUITY").benchmark == "SPY"
    with pytest.raises(ValueError):
        ativos.normalizar("../etc/passwd")


def test_trimestres_13f():
    alvo = sec13f.trimestres_alvo(pd.Timestamp("2026-11-15"))
    assert alvo == {"atual": "2026-09-30", "6m": "2026-03-31", "1a": "2025-09-30", "5a": "2021-09-30",
                    "10a": "2016-09-30"}
    assert sec13f.trimestre_atual(pd.Timestamp("2026-11-10")) == pd.Timestamp("2026-06-30")


def test_13f_offline_com_carteiras_reais_da_berkshire(monkeypatch):
    """Integração com o leitor do trader-skill usando as amostras REAIS (offline)
    da Berkshire: entre mar/2026 e jun/2026 ela comprou D.R. Horton e zerou
    Constellation Brands (README do trader-skill) — o radar tem de mostrar isso."""
    import json
    from pathlib import Path

    from analisegrafica.dados.terceiros import edgar13f as e13

    fix = Path(__file__).parent / "fixtures" / "trader-copycat"   # amostras do trader-skill (MIT; ver dados/terceiros)
    memoria: dict = {}
    monkeypatch.setattr(sec13f.cache, "ler", lambda k, *_a: memoria.get(k))
    monkeypatch.setattr(sec13f.cache, "gravar", lambda k, v: memoria.__setitem__(k, v))
    monkeypatch.setattr(sec13f, "fator_desdobramento", lambda *_a: 1.0)
    f = e13.Fetcher(offline=str(fix))
    idx = e13.TickerIndex(e13.load_company_tickers(json.loads((fix / "company_tickers.json").read_text())))
    filings = e13.list_filings(json.loads((fix / "CIK0001067983.json").read_text()))
    agora = sec13f.carteira(f, idx, "1067983", "2026-06-30", filings)
    antes = sec13f.carteira(f, idx, "1067983", "2026-03-31", filings)
    assert agora and antes and any("AAPL" in p["tickers"] for p in agora)

    monkeypatch.setattr(sec13f.TAREFA, "dados", {
        "alvo": {"atual": "2026-06-30", "6m": "2026-03-31", "1a": "2025-06-30", "5a": "2021-06-30", "10a": "2016-06-30"},
        "gestores": {"0001067983": {"cik": "0001067983", "nome": "Berkshire Hathaway Inc", "pessoa": "Buffett",
                                    "carteiras": {"atual": agora, "6m": antes, "1a": None, "5a": None, "10a": None}}},
    })
    r = sec13f.no_ativo("AAPL")
    assert r["disponivel"] and r["periodos"]["6m"]["gestores_comparaveis"] == 1
    assert r["periodos"]["6m"]["acoes_agora"] > 0 and r["periodos"]["1a"]["gestores_comparaveis"] == 0
    rad = sec13f.radar("6m")
    assert "DHI" in [x["ticker"] for x in rad["entradas"]]
    assert any(p["ticker"] == "STZ" for p in antes) and not any(p["ticker"] == "STZ" for p in agora)
    assert "STZ" in [x["ticker"] for x in rad["saidas"]]  # zerou = saída (bug corrigido na sessão 03)


# ------------------------------------------------------------------ API
def test_api_saude_e_bilhetes(cli_admin, monkeypatch, tmp_path):
    from analisegrafica.api import servicos

    # dois bilhetes de exemplo numa pasta temporária (sessão 34: o teste não depende dos bilhetes de verdade, que
    # ficam fora da cópia pública)
    pasta = tmp_path / "bilhetes" / "sessoes"
    pasta.mkdir(parents=True)
    for n in (1, 2):
        (pasta / f"2026-11-1{n}_sessao-0{n}.md").write_text(f"# Sessão 0{n}\n\n## Situação\n- exemplo\n", encoding="utf-8")
    monkeypatch.setitem(servicos.CFG, "_raiz", tmp_path)
    cli = cli_admin
    assert cli.get("/api/saude").json()["ok"] is True
    lista = cli.get("/api/bilhetes").json()
    assert "sessoes" in lista and len(lista["sessoes"]) >= 2
    nome = lista["sessoes"][-1]["nome"]
    assert "Situação" in cli.get(f"/api/bilhetes/sessoes/{nome}").json()["markdown"]
    assert cli.get("/api/bilhetes/sessoes/..%2F..%2FCLAUDE.md").status_code in (404, 422)
    assert cli.get("/api/bilhetes/outra/x.md").status_code == 422
    assert cli.get("/api/ativos/NVDA/grafico?periodo=2y").status_code == 422
