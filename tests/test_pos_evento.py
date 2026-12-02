"""Resumo depois do evento (sessão 08). Sem internet."""
import requests
from datetime import date

import numpy as np
import pandas as pd
import pytest

from analisegrafica import cache
from analisegrafica.analise import pos_evento as m
from analisegrafica.ativos import classificar
from analisegrafica.dados import eventos, fred

DIAS = pd.bdate_range("2025-01-02", periods=320)


def _mundo(salto_dia=300, salto=0.08, semente=1, setor_extra=0.0):
    """mercado + setor + ativo = 1,2·mercado + 0,8·(parte do setor) + ruído, com um salto plantado."""
    rng = np.random.default_rng(semente)
    rm = rng.normal(0.0004, 0.01, len(DIAS))
    us = rng.normal(0, 0.006, len(DIAS))
    rs = 0.9 * rm + us
    ra = 0.0002 + 1.2 * rm + 0.8 * us + rng.normal(0, 0.008, len(DIAS))
    ra[salto_dia] += salto
    rs[salto_dia] += setor_extra
    preco = lambda r: pd.Series(100 * np.exp(np.cumsum(r)), index=DIAS)  # noqa: E731
    c = preco(ra)
    d = pd.DataFrame({"open": c.shift(1).fillna(100) * (1 + rng.normal(0, 0.002, len(DIAS))), "high": c * 1.01,
                      "low": c * 0.99, "close": c, "volume": 1e6}, index=DIAS)
    d.iloc[salto_dia, d.columns.get_loc("volume")] = 3e6
    return d, preco(rm), preco(rs)


def test_pregao_de_reacao():
    dias = pd.DatetimeIndex(["2026-11-13", "2026-11-16", "2026-11-17", "2026-11-19"])  # 18/11 sem pregão
    assert m.pregao_de_reacao(date(2026, 11, 13), "apos_fechamento", dias) == pd.Timestamp("2026-11-16")  # sexta → segunda
    assert m.pregao_de_reacao(date(2026, 11, 17), "antes_abertura", dias) == pd.Timestamp("2026-11-17")
    assert m.pregao_de_reacao(date(2026, 11, 18), "durante", dias) == pd.Timestamp("2026-11-19")      # feriado → próximo
    assert m.pregao_de_reacao(date(2026, 11, 19), "apos_fechamento", dias) is None


def test_reacao_separa_mercado_setor_e_parte_propria():
    d, mercado, setor = _mundo()
    dia = DIAS[300]
    r = m.reacao(d, mercado, dia, setor)
    assert 1.05 < r["beta_mercado"] < 1.35 and 0.6 < r["beta_setor"] < 1.0
    assert r["anormal"] == pytest.approx(0.08, abs=0.03) and r["sar"] > 5 and r["p_empirico"] < 0.01
    soma = r["alfa"] + r["parte_mercado"] + r["parte_setor"] + r["anormal"]
    assert soma == pytest.approx(r["ret_dia"], abs=1e-12)  # as partes SOMAM o retorno do dia
    assert r["volume_x"] == pytest.approx(3.0) and r["car_dias_usados"] == 1


def test_reacao_nao_usa_o_dia_nem_o_futuro_para_estimar():
    d, mercado, setor = _mundo()
    dia = DIAS[300]
    base = m.reacao(d, mercado, dia, setor)
    mexido = d.copy()
    mexido.iloc[295:, mexido.columns.get_loc("close")] *= np.linspace(1, 3, len(DIAS) - 295)  # muda a reta final
    outra = m.reacao(mexido, mercado, dia, setor)
    assert (outra["alfa"], outra["beta_mercado"], outra["beta_setor"]) == pytest.approx(
        (base["alfa"], base["beta_mercado"], base["beta_setor"]))


def test_sem_historico_suficiente_nao_inventa_partes():
    d, mercado, _ = _mundo()
    r = m.reacao(d, mercado, DIAS[40])
    assert r["anormal"] is None and r["parte_mercado"] is None and "mínimo" in r["avisos"][0]
    assert r["ret_dia"] is not None


def test_maior_desde_e_tipico():
    d, mercado, _ = _mundo(salto=-0.12)
    r = m.reacao(d, mercado, DIAS[300])
    assert r["maior_desde"] is None  # maior queda do histórico
    t = m.tipico(d, mercado, [DIAS[150], DIAS[200], DIAS[250], DIAS[300]], atual=-0.02)
    assert t["n"] == 4 and len(t["lista"]) == 4 and t["lista"][0]["dia"].startswith(str(DIAS[300].date()))
    assert 0 <= t["percentil_atual"] <= 100


def test_resumo_em_portugues_sem_recomendacao():
    d, mercado, setor = _mundo()
    r = m.reacao(d, mercado, DIAS[300], setor)
    ev = {"tipo": "balanco", "titulo": "Balanço de TST", "data": "2026-03-10", "momento": "apos_fechamento",
          "resultado": {"lpa_estimado": 0.75, "lpa_reportado": 0.81, "surpresa_pct": 8.0}}
    noticias = [{"titulo": "TST sobe após balanço", "fonte": "Agência", "data": "2026-03-11T14:00:00+00:00", "link": "https://exemplo.invalid/x"}]
    s = m.resumir(ev, r, None, [{"titulo": "Inflação ao consumidor (CPI)"}], noticias, "S&P 500", "XLK")
    texto = " ".join(s["o_que_aconteceu"])
    assert "0,81 contra 0,75" in texto and "+8,0%" in texto and "desvios do normal" in texto
    fatores = [f["fator"] for f in s["o_que_interfere"]]
    assert {"Mercado", "Setor", "Mesmo pregão", "Notícia", "Próprio do ativo"} <= set(fatores)
    assert [f["peso"] for f in s["o_que_interfere"]] == sorted((f["peso"] for f in s["o_que_interfere"]), key=m.PESO.get)
    tudo = (texto + " ".join(f["texto"] for f in s["o_que_interfere"])).lower()
    assert "compre" not in tudo and "recomend" not in tudo


def test_resumo_sem_reacao_sem_tipico_e_cripto():
    ev = {"tipo": "fomc", "titulo": "Decisão de juros do Fed (FOMC)", "data": "2026-12-09",
          "resultado": {"decisao": "cortou", "variacao_pp": -0.25, "piso_depois": 3.5, "teto_depois": 3.75}}
    s = m.resumir(ev, None, None, [], [], cripto=True)
    assert "cortou os juros em 0,25 ponto percentual, para 3,50%–3,75%" in s["o_que_aconteceu"][0]
    assert "dia de reação ainda não fechou" in s["o_que_aconteceu"][1] and s["o_que_interfere"] == []


# ------------------------------------------------------------------ dados (sem rede)
class _Resp:
    def __init__(self, texto, status=200):
        self.text, self.status_code = texto, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def test_fred_le_csv_com_mes_vazio(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "CACHE", tmp_path)
    csv = "observation_date,CPIAUCSL\n2025-09-01,324.245\n2025-10-01,\n2025-11-01,325.063\n"
    monkeypatch.setattr(fred.http, "get", lambda *a, **k: _Resp(csv))
    s = fred.serie("CPIAUCSL")
    assert len(s) == 3 and np.isnan(s.loc["2025-10-01"]) and s.loc["2025-11-01"] == pytest.approx(325.063)
    with pytest.raises(ValueError):
        fred.serie("x;rm")


def _series_fred(monkeypatch, teto, piso, cheio=None, nucleo=None):
    tabela = {"DFEDTARU": teto, "DFEDTARL": piso, "CPIAUCSL": cheio, "CPILFESL": nucleo}
    monkeypatch.setattr(fred, "serie", lambda c: tabela[c])


def test_decisao_do_fomc_pela_meta_do_dia_seguinte(monkeypatch):
    idx = pd.date_range("2026-10-20", "2026-11-05", freq="D")
    teto = pd.Series(np.where(idx <= "2026-10-28", 4.25, 4.0), index=idx)  # corte decidido em 28/10, vale em 29/10
    _series_fred(monkeypatch, teto, teto - 0.25)
    r = eventos.decisao_fomc(date(2026, 10, 28))
    assert r["decisao"] == "cortou" and r["variacao_pp"] == pytest.approx(-0.25) and r["piso_depois"] == 3.75
    assert eventos.decisao_fomc(date(2026, 10, 22))["decisao"] == "manteve"
    assert eventos.decisao_fomc(date(2026, 11, 5)) is None  # o FRED ainda não tem o dia seguinte


def test_cpi_doze_meses_e_lacuna(monkeypatch):
    idx = pd.date_range("2024-10-01", "2025-11-01", freq="MS")
    cheio = pd.Series(np.linspace(300, 312, len(idx)), index=idx)
    _series_fred(monkeypatch, None, None, cheio, cheio * 1.01)
    r = eventos.resultado_cpi("October 2025")
    assert r["inflacao_12m_pct"] == pytest.approx((cheio["2025-10-01"] / cheio["2024-10-01"] - 1) * 100)
    cheio["2024-10-01"] = np.nan  # mês-base vazio (como out/2025 no FRED real)
    r = eventos.resultado_cpi("October 2025")
    assert r["inflacao_12m_pct"] is None and r["variacao_mes_pct"] is not None and "mês-base" in r["nota"]
    assert eventos.resultado_cpi("Outubro de 2025") is None


def test_passados_isola_fontes_que_falham(monkeypatch):
    def quebra(*a, **k):
        raise ConnectionError("fora do ar")

    monkeypatch.setattr(eventos, "historico_balancos", lambda a, n=12: [
        {"data": "2026-11-17", "momento": "apos_fechamento", "lpa_estimado": 2.47, "lpa_reportado": 2.68, "surpresa_pct": 8.36},
        {"data": "2026-08-26", "momento": "apos_fechamento", "lpa_estimado": 2.09, "lpa_reportado": 2.22, "surpresa_pct": 6.16}])
    monkeypatch.setattr(eventos, "dividendos", quebra)
    monkeypatch.setattr(eventos, "fomc", lambda: [eventos._ev(date(2026, 10, 28), "Decisão de juros do Fed (FOMC)", "fomc",
                                                              "mercado", "alta", "federalreserve.gov")])
    monkeypatch.setattr(eventos, "decisao_fomc", lambda d: None)
    monkeypatch.setattr(eventos, "cpi", quebra)
    r = eventos.passados(classificar("NVDA", "EQUITY"), date(2026, 11, 18), 30)
    tipos = [e["tipo"] for e in r["eventos"]]
    assert tipos[:2] == ["balanco", "fomc"] and "dividendos: ConnectionError" in r["avisos"] and "CPI: ConnectionError" in r["avisos"]
    assert r["eventos"][0]["dias_desde"] == 1 and r["eventos"][0]["resultado"]["lpa_reportado"] == 2.68


def test_calendario_usa_a_ultima_lista_boa_quando_a_fonte_cai(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "CACHE", tmp_path)
    cache.gravar("cpi_calendario", [{"data": "2026-12-10", "ref": "November 2026", "hora": "08:30 AM"}])
    import os
    import time
    antigo = time.time() - 10 * 86400
    os.utime(cache._arquivo("cpi_calendario"), (antigo, antigo))  # vencido há 10 dias

    def proibido(*a, **k):
        raise requests.HTTPError("403 Forbidden")

    monkeypatch.setattr(eventos.http, "get", proibido)
    lista = eventos.cpi()
    assert lista and lista[0]["data"] == "2026-12-10"


def test_noticias_da_janela_so_aceitam_links_http(monkeypatch, tmp_path):
    from analisegrafica.dados import noticias

    monkeypatch.setattr(cache, "CACHE", tmp_path)
    rss = ("<?xml version='1.0'?><rss version='2.0'><channel>"
           "<item><title>Boa - Fonte A</title><link>https://exemplo.invalid/a</link><pubDate>Tue, 18 Nov 2026 14:00:00 GMT</pubDate></item>"
           "<item><title>Ruim - Fonte B</title><link>javascript:alert(1)</link><pubDate>Tue, 18 Nov 2026 15:00:00 GMT</pubDate></item>"
           "</channel></rss>").encode()

    class R:
        content, status_code = rss, 200

        def raise_for_status(self):
            pass

    monkeypatch.setattr(noticias.http, "get", lambda *a, **k: R())
    itens = noticias.janela("TST", date(2026, 11, 17), date(2026, 11, 18))
    assert [i["link"] for i in itens] == ["https://exemplo.invalid/a"]
