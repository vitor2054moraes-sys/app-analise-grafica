"""Testes com dados sintéticos (não usam internet).

Rodar:  python -m pytest -q
"""
import numpy as np
import pandas as pd
import pytest

from analisegrafica.analise import exaustao, fluxo, probabilidade, qualidade, vpin


def _diario(n=600, seed=1, deriva=0.0):
    rng = np.random.default_rng(seed)
    ret = rng.normal(deriva, 0.015, n)
    close = 50 * np.exp(np.cumsum(ret))
    abre = close * np.exp(rng.normal(0, 0.004, n))
    alto = np.maximum(close, abre) * (1 + np.abs(rng.normal(0, 0.006, n)))
    baixo = np.minimum(close, abre) * (1 - np.abs(rng.normal(0, 0.006, n)))
    vol = rng.lognormal(15, 0.35, n)
    idx = pd.bdate_range("2022-01-03", periods=n)
    return pd.DataFrame({"open": abre, "high": alto, "low": baixo, "close": close, "volume": vol}, index=idx)


def _intraday(dias=5, barras=60, seed=2, vies=0.0):
    rng = np.random.default_rng(seed)
    idx = []
    for d in pd.bdate_range("2026-11-02", periods=dias):
        idx += list(pd.date_range(d + pd.Timedelta(hours=10), periods=barras, freq="5min"))
    n = len(idx)
    close = 40 + np.cumsum(rng.normal(vies, 0.03, n))
    abre = np.r_[close[0], close[:-1]]
    df = pd.DataFrame({"open": abre, "high": np.maximum(abre, close) + 0.01, "low": np.minimum(abre, close) - 0.01,
                       "close": close, "volume": rng.lognormal(10, 0.3, n)}, index=pd.DatetimeIndex(idx, tz="America/Sao_Paulo"))
    return df


# ------------------------------------------------------------------ BVC
def test_bvc_sobe_e_compra_cai_e_vende():
    dp = pd.Series(np.r_[np.random.default_rng(0).normal(0, 1, 200), [5.0, -5.0, 0.0]])
    f = fluxo.fracao_compra(dp)
    assert f.iloc[-3] > 0.95  # alta forte -> quase todo volume comprador
    assert f.iloc[-2] < 0.05  # queda forte -> vendedor
    assert abs(f.iloc[-1] - 0.5) < 1e-9  # parado -> meio a meio


# ------------------------------------------------------------------ VPIN
def test_vpin_maior_com_fluxo_unilateral():
    equilibrado = fluxo.metricas_intraday(_intraday(vies=0.0))
    unilateral = fluxo.metricas_intraday(_intraday(vies=0.05))
    v1 = vpin.calcular(equilibrado, 20, 10)["vpin"].mean()
    v2 = vpin.calcular(unilateral, 20, 10)["vpin"].mean()
    assert v2 > v1


# ------------------------------------------------------------------ qualidade
def test_qualidade_neutraliza_print_fantasma_e_preserva_bloco_real():
    intr = _intraday(dias=3)
    dias = sorted(set(intr.index.date))
    soma = intr["volume"].groupby(intr.index.date).sum()
    # dia 0: barra fantasma (soma do dia vira ~3x o oficial)
    fantasma = intr.index[intr.index.date == dias[0]][20]
    intr.loc[fantasma, "volume"] = soma[dias[0]] * 2
    # dia 1: bloco real (o oficial confirma o volume)
    bloco = intr.index[intr.index.date == dias[1]][30]
    intr.loc[bloco, "volume"] = soma[dias[1]] * 0.4
    oficial = intr["volume"].groupby(intr.index.date).sum()
    oficial[dias[0]] = soma[dias[0]]  # oficial NÃO tem o fantasma
    oficial.index = pd.to_datetime(oficial.index)
    limpo, susp, conf = qualidade.reconciliar(intr, oficial, "5m")
    assert fantasma in susp.index
    assert limpo.at[fantasma, "volume"] < soma[dias[0]] * 0.1
    assert bool(limpo.at[bloco, "bloco"]) and not bool(limpo.at[bloco, "suspeito"])
    assert limpo.at[bloco, "volume"] == pytest.approx(soma[dias[1]] * 0.4)


def test_qualidade_reescala_dia_inteiro_inflado():
    """Caso NVDA 12/11/2026: todas as barras do dia vieram ~10x maiores."""
    intr = _intraday(dias=4)
    ultimo = sorted(set(intr.index.date))[-1]
    oficial = intr["volume"].groupby(intr.index.date).sum()
    oficial.index = pd.to_datetime(oficial.index)
    intr.loc[intr.index.date == ultimo, "volume"] *= 10
    limpo, _, conf = qualidade.reconciliar(intr, oficial, "5m")
    linha = conf[conf["dia"] == ultimo].iloc[0]
    assert linha["razao_original"] > 5
    assert 0.8 <= linha["razao_limpa"] <= 1.15  # voltou para a faixa do oficial
    # os outros dias não podem ser tocados
    outros = conf[conf["dia"] != ultimo]
    assert (outros["barras_suspeitas"] == 0).all()


# ------------------------------------------------------------------ estatística
def test_wilson_valores_conhecidos():
    p, lo, hi = probabilidade.wilson(5, 10)
    assert p == 0.5 and lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)
    assert np.isnan(probabilidade.wilson(0, 0)[0])


def test_desagrupar_conta_um_por_grupo():
    s = pd.Series([0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 1, 0], dtype=bool)
    assert probabilidade.desagrupar(s, 5).sum() == 2


# ------------------------------------------------------------------ sem olhar o futuro
def test_sinais_de_exaustao_nao_olham_o_futuro():
    """Sinais calculados com a série inteira têm de ser IGUAIS aos calculados
    só com o passado. Se falhar, a estatística histórica estaria inflada."""
    bruto = _diario(700, seed=3)
    cheio, _ = exaustao.sinais(fluxo.metricas_diarias(bruto))
    for corte in (300, 450, 620):
        parcial, _ = exaustao.sinais(fluxo.metricas_diarias(bruto.iloc[:corte]))
        a = cheio.iloc[:corte][list(exaustao.NOMES)]
        b = parcial[list(exaustao.NOMES)]
        pd.testing.assert_frame_equal(a, b, check_freq=False)


def test_alvo_de_reversao_vazio_no_fim():
    d = fluxo.metricas_diarias(_diario(400))
    alvo = exaustao.alvo_reversao(d, 10, 1.5)
    assert alvo.iloc[-10:].isna().all()
    assert alvo.iloc[100:-10].notna().all()


def test_qualidade_fantasma_disfarcado_pela_razao_tipica():
    """Caso AAPL 09/11/2026 (5 min): o intraday normalmente soma ~0,75x o oficial;
    um print fantasma de 25% levou o dia a ~1,0x — abaixo de 1,15x, mas muito
    acima do TÍPICO. Tem de ser pego; um bloco real (que está no oficial) não."""
    intr = _intraday(dias=6)
    dias = sorted(set(intr.index.date))
    soma = intr["volume"].groupby(intr.index.date).sum()
    oficial = soma / 0.75                       # razão típica 0,75
    fantasma = intr.index[intr.index.date == dias[2]][25]
    intr.loc[fantasma, "volume"] = soma[dias[2]] * 0.33   # só no intraday
    bloco = intr.index[intr.index.date == dias[4]][25]
    extra = soma[dias[4]] * 0.33
    intr.loc[bloco, "volume"] = extra                       # real: entra nos dois
    oficial[dias[4]] = intr.loc[intr.index.date == dias[4], "volume"].sum() / 0.75  # oficial inclui o bloco
    oficial.index = pd.to_datetime(oficial.index)
    limpo, susp, _ = qualidade.reconciliar(intr, oficial, "5m")
    assert fantasma in susp.index
    assert bloco not in susp.index and bool(limpo.at[bloco, "bloco"])


# ------------------------------------------------------------------ movimento forte (sessão 02)
def test_movimento_atributos_nao_olham_o_futuro():
    from analisegrafica.analise import movimento
    bruto = _diario(700, seed=5)
    d = fluxo.metricas_diarias(bruto)
    s, _ = exaustao.sinais(d)
    cheio = movimento.atributos(d, s)
    for corte in (350, 600):
        dp = fluxo.metricas_diarias(bruto.iloc[:corte])
        sp, _ = exaustao.sinais(dp)
        pd.testing.assert_frame_equal(cheio.iloc[:corte], movimento.atributos(dp, sp), check_freq=False)


def test_movimento_alvo_simetrico_e_vazio_no_fim():
    from analisegrafica.analise import movimento
    d = fluxo.metricas_diarias(_diario(400))
    y = movimento.alvo(d, 10, 3.0)
    assert y.iloc[-10:].isna().all()
    assert set(y.dropna().unique()) <= {0.0, 1.0}
    # queda forte também conta (qualquer direção)
    d2 = d.copy()
    i = 200
    d2.iloc[i + 1:i + 11, d2.columns.get_loc("low")] = d2["close"].iloc[i] - 10 * d2["atr"].iloc[i]
    assert movimento.alvo(d2, 10, 3.0).iloc[i] == 1.0
