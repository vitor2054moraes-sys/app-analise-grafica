"""Liquidez e mapa de liquidez (sessão 08). Sem internet."""
import requests
import numpy as np
import pandas as pd
import pytest

from analisegrafica.analise import liquidez as m
from analisegrafica.dados import livro as dl


def _negocios(dias=500, s=0.005, semente=0, por_dia=390, vol_dia=0.01):
    """Preço eficiente em passeio aleatório; cada negócio sai a eficiente·exp(±s/2) (compra/venda ao acaso).
    Máxima, mínima e fechamento diários dos preços NEGOCIADOS — como no mundo real."""
    rng = np.random.default_rng(semente)
    passos = rng.normal(0, vol_dia / np.sqrt(por_dia), (dias, por_dia))
    eficiente = np.log(100) + np.cumsum(passos.ravel()).reshape(dias, por_dia)
    lado = rng.choice([-1, 1], (dias, por_dia))
    obs = np.exp(eficiente + lado * s / 2)
    idx = pd.bdate_range("2020-01-01", periods=dias)
    return pd.DataFrame({"open": obs[:, 0], "high": obs.max(axis=1), "low": obs.min(axis=1), "close": obs[:, -1],
                         "volume": rng.lognormal(14, 0.3, dias)}, index=idx)


def test_abdi_ranaldo_recupera_o_spread_em_simulacao():
    erros = []
    for semente in range(10):
        d = _negocios(s=0.005, semente=semente)
        est = m.spread_abdi_ranaldo(d["high"], d["low"], d["close"])
        erros.append(abs(est / 0.005 - 1))
    assert np.median(erros) < 0.25, erros
    # resolução honesta com 500 pregões a 1% de volatilidade diária: 1% é sempre medido; 0,5% fica na
    # borda; spread zero NUNCA é declarado como medida (vira "abaixo de X%")
    def est(s, k):
        d = _negocios(s=s, semente=k)
        return m._estimativa(m._s2_pares(d["high"], d["low"], d["close"]))

    assert all(est(0.01, k)["mensuravel"] for k in range(10))
    assert sum(est(0.005, k)["mensuravel"] for k in range(10)) >= 6
    zero = [est(0.0, k) for k in range(20)]
    assert sum(not z["mensuravel"] for z in zero) >= 18, [z["spread"] for z in zero]  # ~95% esperados
    assert all(z["spread_max"] < 0.006 for z in zero)


def test_spread_e_historico_nao_olham_o_futuro():
    d = _negocios(dias=200, semente=3)
    base = m.historico(d, False)
    mexido = d.copy()
    mexido.iloc[120:, :4] *= 1.5  # muda tudo DEPOIS do dia 119
    depois = m.historico(mexido, False)
    pd.testing.assert_frame_equal(base.iloc[:120], depois.iloc[:120])


def test_amihud_dobrar_o_volume_divide_o_impacto():
    d = _negocios(dias=60, semente=4)
    a1 = m.impacto_amihud(d, False)
    d2 = d.assign(volume=d["volume"] * 2)
    np.testing.assert_allclose(m.impacto_amihud(d2, False).dropna(), a1.dropna() / 2)


def test_cripto_usa_o_volume_do_yahoo_como_dinheiro():
    d = _negocios(dias=60, semente=5)
    assert m.financeiro(d, True).equals(d["volume"].astype(float))
    med = m.medidas(d, d.index[30], True)
    assert med["volume_medio"] is None and med["financeiro_mediano"] == pytest.approx(d["volume"].iloc[30:].median())


def test_sete_periodos_com_motivo_e_historico_curto():
    d = _negocios(dias=300, semente=6)
    pp = m.por_periodos(d, False)
    assert [p["periodo"] for p in pp] == ["10a", "5a", "1a", "6m", "1m", "1s", "1d"]
    dia = pp[-1]
    assert dia["n_pregoes"] == 1 and dia["spread"] is None and "mínimo" in dia["spread_motivo"]
    assert not pp[0]["historico_completo"] and pp[3]["historico_completo"]
    assert pp[3]["spread"] and pp[3]["spread_fonte"] == "diário"


def test_spread_do_dia_vem_das_barras_de_5_min():
    d = _negocios(dias=40, semente=7)
    rng = np.random.default_rng(1)
    idx = pd.date_range(d.index[-1] + pd.Timedelta(hours=9, minutes=30), periods=78, freq="5min")
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, 78)))
    intra = pd.DataFrame({"open": c, "high": c * 1.001, "low": c * 0.999, "close": c, "volume": 1e4}, index=idx)
    med = m.medidas(d, d.index[-1], False, intraday=intra)
    assert med["spread"] is not None and med["spread_fonte"] == "barras de 5 min"


def test_percentil_acusa_volume_recorde():
    d = _negocios(dias=400, semente=8)
    d.iloc[-21:, d.columns.get_loc("volume")] *= 3
    mes = next(p for p in m.por_periodos(d, False) if p["periodo"] == "1m")
    assert mes["percentil_historico"] == 100 and mes["variacao_vs_anterior"] > 1.5
    assert mes["capacidade_10pct"] == pytest.approx(0.1 * mes["financeiro_mediano"])


def _forca_bruta(df, n_faixas):
    lo, hi = df["low"].min(), df["high"].max()
    bordas = np.linspace(lo, hi, n_faixas + 1)
    perfil = np.zeros(n_faixas)
    for _, b in df.iterrows():
        if b["high"] == b["low"]:
            i = min(n_faixas - 1, int((b["close"] - lo) // ((hi - lo) / n_faixas)))
            perfil[i] += b["volume"]
            continue
        for i in range(n_faixas):
            sobre = min(b["high"], bordas[i + 1]) - max(b["low"], bordas[i])
            if sobre > 0:
                perfil[i] += b["volume"] * sobre / (b["high"] - b["low"])
    # área de valor CBOT, escrita do zero
    poc = int(np.argmax(perfil))
    lo_i = hi_i = poc
    soma = perfil[poc]
    while soma < 0.7 * perfil.sum() and (lo_i > 0 or hi_i < n_faixas - 1):
        cima = sum(perfil[j] for j in (hi_i + 1, hi_i + 2) if j < n_faixas)
        baixo = sum(perfil[j] for j in (lo_i - 1, lo_i - 2) if j >= 0)
        if hi_i < n_faixas - 1 and (cima >= baixo or lo_i == 0):
            for _ in range(min(2, n_faixas - 1 - hi_i)):
                hi_i += 1
                soma += perfil[hi_i]
        else:
            for _ in range(min(2, lo_i)):
                lo_i -= 1
                soma += perfil[lo_i]
    return perfil, poc, bordas[hi_i + 1], bordas[lo_i]


def test_mapa_de_volume_confere_com_forca_bruta():
    d = _negocios(dias=120, semente=9)
    d.iloc[10, d.columns.get_loc("high")] = d.iloc[10]["low"]  # uma barra sem amplitude
    d.iloc[10, d.columns.get_loc("close")] = d.iloc[10]["low"]
    mp = m.mapa_volume(d, n_faixas=25, n_colunas=30)
    assert len(mp["colunas"]) == 30 and len(mp["bordas"]) == 26
    assert sum(sum(c["volumes"]) for c in mp["colunas"]) == pytest.approx(d["volume"].sum())
    perfil, poc, vah, val = _forca_bruta(d, 25)
    np.testing.assert_allclose(mp["perfil"], perfil, rtol=1e-9)
    assert (mp["poc"], mp["vah"], mp["val"]) == (poc, pytest.approx(vah), pytest.approx(val))
    assert mp["max_celula"] >= max(max(c["volumes"]) for c in mp["colunas"]) - 1e-9


def test_livro_profundidade_desequilibrio_e_paredes():
    bids = [(99.9, 10), (99.5, 5), (98.0, 100), (90, 1000)]
    asks = [(100.1, 2), (100.4, 3), (101.5, 50)]
    lv = m.livro(bids, asks)
    assert lv["meio"] == pytest.approx(100.0) and lv["spread_bps"] == pytest.approx(20.0)
    p05 = next(p for p in lv["profundidade"] if p["faixa_pct"] == 0.5)
    assert p05["compra_usd"] == pytest.approx(99.9 * 10 + 99.5 * 5)
    assert p05["venda_usd"] == pytest.approx(100.1 * 2 + 100.4 * 3)
    assert p05["desequilibrio"] > 0
    assert lv["paredes"][0]["lado"] == "compra" and lv["paredes"][0]["preco"] == pytest.approx(98.05, abs=0.06)
    assert sum(lv["coluna_mapa"]["usd"]) == pytest.approx(99.9 * 10 + 99.5 * 5 + 98 * 100 + 100.1 * 2 + 100.4 * 3 + 101.5 * 50)
    with pytest.raises(ValueError):
        m.livro([(100.2, 1)], [(100.1, 1)])  # cruzado
    with pytest.raises(ValueError):
        m.livro([], [(100.1, 1)])


def test_curvas_do_livro_reamostradas():
    rng = np.random.default_rng(2)
    bids = [(100 - i * 0.01, float(q)) for i, q in enumerate(rng.uniform(0.1, 2, 2000))]
    asks = [(100.01 + i * 0.01, float(q)) for i, q in enumerate(rng.uniform(0.1, 2, 2000))]
    lv = m.livro(bids, asks)
    for lado in ("compra", "venda"):
        c = lv["curvas"][lado]
        assert len(c) <= 120 and all(b["acumulado_usd"] >= a["acumulado_usd"] for a, b in zip(c, c[1:]))


class _Resp:
    def __init__(self, j, status=200):
        self._j, self.status_code = j, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._j


def test_coleta_do_livro_cai_para_a_proxima_corretora(monkeypatch):
    chamadas = []

    def falso(url, params=None, headers=None, timeout=None):
        chamadas.append(url)
        assert "analise-grafica" in headers["User-Agent"] and "@" not in headers["User-Agent"]
        if "coinbase" in url:
            return _Resp({}, 503)
        if "kraken" in url:
            assert params["pair"] == "XBTUSD"
            return _Resp({"error": [], "result": {"XXBTZUSD": {"bids": [["64000.1", "1.5", 1]], "asks": [["64000.5", "2", 1]]}}})
        raise AssertionError("não devia chegar na Binance")

    monkeypatch.setattr(dl.http, "get", falso)
    lv = dl.buscar("btc")
    assert lv["fonte"] == "Kraken" and lv["bids"] == [(64000.1, 1.5)] and lv["falhas"] == ["Coinbase: HTTPError"]


def test_coleta_do_livro_formatos_e_erros(monkeypatch):
    def coinbase(url, params=None, headers=None, timeout=None):
        return _Resp({"bids": [["10.5", "3", 2]], "asks": [["10.6", "1", 1]], "sequence": 1})

    monkeypatch.setattr(dl.http, "get", coinbase)
    assert dl.buscar("SOL")["par"] == "SOL-USD"

    def so_binance(url, params=None, headers=None, timeout=None):
        if "binance" in url:
            return _Resp({"lastUpdateId": 1, "bids": [["600.1", "4"]], "asks": [["600.2", "1"]]})
        return _Resp({"error": ["EQuery:Unknown asset pair"]} if "kraken" in url else {}, 200 if "kraken" in url else 404)

    monkeypatch.setattr(dl.http, "get", so_binance)
    lv = dl.buscar("BNB")
    assert lv["fonte"] == "Binance" and lv["cotacao"] == "USDT"
    monkeypatch.setattr(dl.http, "get", lambda *a, **k: _Resp({}, 500))
    with pytest.raises(RuntimeError, match="indisponível"):
        dl.buscar("ETH")
    with pytest.raises(ValueError):
        dl.buscar("BTC/../x")
