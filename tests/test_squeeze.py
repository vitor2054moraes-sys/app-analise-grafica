"""Possibilidade de short/long squeeze (sessão 09). Sem internet."""
import requests
import numpy as np
import pandas as pd
import pytest

from analisegrafica import cache
from analisegrafica.analise import squeeze as m
from analisegrafica.dados import derivativos


def _diario(ret_final=0.0, n=900, vol_final=1.0, semente=1):
    rng = np.random.default_rng(semente)
    r = rng.normal(0.0003, 0.015, n)
    r[-20:] += ret_final / 20
    c = 50 * np.exp(np.cumsum(r))
    v = rng.lognormal(14, 0.2, n)
    v[-5:] *= vol_final
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": v}, index=idx)


def test_short_squeeze_alto_quando_ha_combustivel_e_gatilho():
    d = _diario(ret_final=0.35, vol_final=3)
    pos = {"pct_float": 0.30, "dias_para_zerar": 9, "acoes_vendidas": 13e6, "mes_anterior": 10e6, "data": "2026-11-14"}
    fin = pd.DataFrame({"data": pd.bdate_range("2026-11-10", periods=5), "vendido": [62.0] * 5, "total": [100.0] * 5})
    r = m.acao(d, pos, fin)
    assert r["short"]["nivel"] == "alta" and r["short"]["indice"] >= 80
    assert r["long"]["indice"] < r["short"]["indice"]


def test_sem_vendidos_nao_ha_short_squeeze_e_long_aparece_quando_esticado():
    d = _diario(ret_final=0.45)
    r = m.acao(d, {"pct_float": 0.005, "dias_para_zerar": 0.8, "acoes_vendidas": 1e6, "mes_anterior": 1.2e6})
    assert r["short"]["indice"] < 34
    nomes = {c["nome"]: c["pontos"] for c in r["long"]["componentes"]}
    assert nomes["Esticado acima da MM50"] > 0.5 and nomes["Poucos vendidos (todo mundo comprado)"] == 1.0


def test_sem_posicao_vendida_o_indice_usa_so_o_que_tem():
    r = m.acao(_diario(), None, None)
    short = r["short"]
    assert short["cobertura"] == "2 de 6 componentes com dado"  # só preço e volume and short["indice"] is not None
    assert "probabilidade" in m.NOTA.lower()


def _futuros(funding, ls, oi_fim=1.2):
    idx = pd.date_range("2026-10-20", periods=30, freq="D")
    return {"par": "XYZUSDT", "funding_atual": funding, "preco_marca": 1.0,
            "funding": pd.Series([funding] * 90, index=pd.date_range("2026-10-20", periods=90, freq="8h")),
            "contratos_usd": pd.Series(np.linspace(1, oi_fim, 30) * 1e9, index=idx),
            "compradas_vendidas": pd.Series(list(np.linspace(1.5, 2.5, 29)) + [ls], index=idx)}


def test_cripto_long_squeeze_com_comprados_alavancados_e_preco_virando():
    d = _diario(ret_final=-0.10, n=400)
    d.iloc[-7:, d.columns.get_loc("close")] *= np.linspace(1.0, 1.02, 7)  # sobe na última semana (contratos + preço)
    r = m.cripto(d, _futuros(0.0005, 3.5))
    assert r["long"]["indice"] >= 60 and r["short"]["indice"] < 34


def test_cripto_short_squeeze_com_financiamento_negativo():
    d = _diario(ret_final=0.10, n=400)
    d.iloc[-7:, d.columns.get_loc("close")] *= np.linspace(1.0, 0.97, 7)  # cai na semana com contratos subindo
    r = m.cripto(d, _futuros(-0.0003, 1.0))
    assert r["short"]["indice"] > r["long"]["indice"]


def test_cripto_sem_futuro():
    r = m.cripto(_diario(n=400), None)
    assert r["short"]["indice"] is None and r["short"]["leitura"] == "sem dados suficientes"


class _Resp:
    def __init__(self, j, status=200):
        self._j, self.status_code = j, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._j


def test_coleta_dos_futuros(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "CACHE", tmp_path)

    def falso(url, params=None, headers=None, timeout=None):
        assert "@" not in headers["User-Agent"]
        if "premiumIndex" in url:
            return _Resp({"lastFundingRate": "0.0001", "markPrice": "100"}) if params["symbol"] == "BTCUSDT" else _Resp({}, 400)
        if "fundingRate" in url:
            return _Resp([{"fundingTime": 1795075200002, "fundingRate": "0.0001"}])
        if "openInterestHist" in url:
            return _Resp([{"timestamp": 1794960000000, "sumOpenInterestValue": "5973214947.3"}])
        return _Resp([{"timestamp": 1794960000000, "longShortRatio": "2.77"}])

    monkeypatch.setattr(derivativos.http, "get", falso)
    f = derivativos.futuros("btc")
    assert f["par"] == "BTCUSDT" and f["funding_atual"] == 0.0001 and f["compradas_vendidas"].iloc[0] == 2.77
    assert derivativos.futuros("XYZ") is None
    with pytest.raises(ValueError):
        derivativos.futuros("BTC/../x")
