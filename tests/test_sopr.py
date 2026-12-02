"""SOPR do Bitcoin (sessão 09). Sem internet."""
import requests
import numpy as np
import pandas as pd
import pytest

from analisegrafica import cache
from analisegrafica.analise import sopr as m
from analisegrafica.dados import onchain


class _Resp:
    def __init__(self, j, status=200):
        self._j, self.status_code = j, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._j


def test_coleta_acumula_e_usa_o_historico_quando_a_fonte_recusa(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "CACHE", tmp_path)
    lote1 = [{"d": "2026-01-01", "unixTs": 1, "sopr": 1.01}, {"d": "2026-01-02", "unixTs": 2, "sopr": 0.99}]
    monkeypatch.setattr(onchain.http, "get", lambda *a, **k: _Resp(lote1))
    assert onchain.serie("sopr").to_dict() == {pd.Timestamp("2026-01-01"): 1.01, pd.Timestamp("2026-01-02"): 0.99}
    # depois de 12 h a fonte devolve só os dias novos (janela móvel): o histórico continua inteiro
    (tmp_path / "onchain_sopr_recente.pkl").unlink()
    monkeypatch.setattr(onchain.http, "get", lambda *a, **k: _Resp([{"d": "2026-01-03", "sopr": 1.02}]))
    assert len(onchain.serie("sopr")) == 3
    # limite do plano grátis (429): vale o histórico salvo
    (tmp_path / "onchain_sopr_recente.pkl").unlink()
    monkeypatch.setattr(onchain.http, "get", lambda *a, **k: _Resp({}, 429))
    assert len(onchain.serie("sopr")) == 3
    with pytest.raises(RuntimeError, match="indisponível"):
        onchain.serie("sth")  # nunca baixada e a fonte recusa
    with pytest.raises(ValueError):
        onchain.serie("x")


def _mundo(n=900, semente=1):
    rng = np.random.default_rng(semente)
    idx = pd.date_range("2023-01-01", periods=n, freq="D")
    preco = pd.Series(30000 * np.exp(np.cumsum(rng.normal(0.0005, 0.03, n))), index=idx)
    sopr = pd.Series(1 + 0.02 * np.sin(np.arange(n) / 25) + rng.normal(0, 0.004, n), index=idx)
    return preco, sopr


def test_cruzamentos_e_leitura():
    idx = pd.date_range("2026-01-01", periods=6, freq="D")
    cz = m.cruzamentos(pd.Series([1.02, 1.01, 0.99, 0.98, 1.0, 1.03], index=idx))
    assert cz["tipo"].tolist() == ["abaixo", "acima"] and cz["data"].tolist() == [idx[2], idx[4]]
    preco, sopr = _mundo()
    lt = m.leitura("sopr", sopr)
    assert lt["lado"] in ("acima", "abaixo") and lt["dias_do_lado"] >= 0 and lt["media7"] == pytest.approx(sopr.iloc[-7:].mean())


def test_estudo_compara_com_um_dia_qualquer_e_nao_inventa_vantagem():
    preco, sopr = _mundo()
    r = m.analisar(preco, sopr, sopr * 1.001, sopr * 0.99)
    e = r["estudo"]
    assert set(e["base"]) == {"30", "90"} and len(e["sinais"]) == 8 and e["testes"] <= 8
    assert all(s["veredito"] in ("vantagem", "sem_vantagem", "poucos") and s["motivo"] for s in e["sinais"])
    assert all(s["veredito"] == "poucos" for s in e["sinais"] if s["n"] < 30)
    assert {x["serie"] for x in r["leituras"]} == {"sopr", "sth", "lth"}


def test_sinal_so_usa_o_dia_do_cruzamento():
    preco, sopr = _mundo()
    completo = m.cruzamentos(sopr.rolling(7).mean().dropna())
    parcial = m.cruzamentos(sopr.iloc[:500].rolling(7).mean().dropna())
    assert parcial["data"].tolist() == completo[completo["data"] <= sopr.index[499]]["data"].tolist()
