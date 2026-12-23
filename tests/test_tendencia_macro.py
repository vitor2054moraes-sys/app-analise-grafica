"""Tendência macro (sessão 23): estado de cada horizonte, "desde", variação em p.p. para taxas, a leitura do conjunto,
o leitor da DefiLlama e a rota com uma fonte fora (falha isolada). Sem internet."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import criar_conta, logar
from analisegrafica.analise import tendencia_macro as tm
from analisegrafica.api import servicos_macro as sm
from analisegrafica.api.app import criar_app
from analisegrafica.dados import barras_lote as bl, bcb, fred, stablecoins


def _serie(valores, inicio="2023-01-02"):
    return pd.Series(np.asarray(valores, dtype=float), index=pd.bdate_range(inicio, periods=len(valores)))


def test_alta_baixa_e_transicao():
    sobe = _serie(np.linspace(100, 200, 400))
    m = tm.medir(sobe, "nivel")
    assert m["curto"] == m["medio"] == m["longo"] == "alta"
    assert m["desde"] == sobe.index[249].strftime("%Y-%m-%d")      # 1ª barra com média de 200 e inclinação de 50
    assert m["var_1m"] == pytest.approx((200 / sobe.iloc[-22] - 1) * 100)
    cai = _serie(np.linspace(200, 100, 400))
    assert tm.medir(cai, "nivel")["longo"] == "baixa"
    # subiu muito e acabou de despencar: o curto vira, o longo ainda não
    v = np.r_[np.linspace(100, 200, 380), np.linspace(200, 150, 20)]
    m = tm.medir(_serie(v), "nivel")
    assert m["curto"] in ("baixa", "transicao") and m["longo"] in ("alta", "transicao")


def test_taxa_varia_em_pontos_percentuais():
    juros = _serie(np.r_[np.full(300, 4.0), np.full(15, 4.5)])   # subiu 0,5 p.p. há 15 barras
    m = tm.medir(juros, "taxa")
    assert m["var_1m"] == pytest.approx(0.5) and m["dist_mm200"] == pytest.approx(4.5 - juros.iloc[-200:].mean())


def test_historico_curto_nao_inventa():
    assert tm.medir(_serie(np.arange(10) + 1.0), "nivel")["ok"] is False
    m = tm.medir(_serie(np.linspace(1, 2, 120)), "nivel")
    assert m["ok"] and m["longo"] == "sem_dado" and "desde" not in m


def test_leitura_conta_pelo_lado_de_cada_item():
    itens = [{"ok": True, "nome": "Bolsa", "risco": 1, "longo": "alta"},
             {"ok": True, "nome": "VIX", "risco": -1, "longo": "baixa"},
             {"ok": True, "nome": "Dólar", "risco": -1, "longo": "alta"},
             {"ok": True, "nome": "Cobre", "risco": 1, "longo": "transicao"},
             {"ok": True, "nome": "Juros", "risco": 0, "longo": "alta"},          # sem lado: fora da conta
             {"ok": False, "nome": "Fora", "risco": 1}]
    l = tm.leitura(itens)
    assert l["apetite"] == ["Bolsa", "VIX"] and l["aversao"] == ["Dólar"] and l["transicao"] == ["Cobre"] and l["total"] == 4


def test_leitor_da_defillama():
    dados = [{"date": "1700000000", "totalCirculatingUSD": {"peggedUSD": 100.0, "peggedEUR": 5.0}},
             {"date": "1700086400", "totalCirculatingUSD": {"peggedUSD": 110.0}},
             {"date": "ruim"}, {"date": "1700172800", "totalCirculatingUSD": {}}]
    s = stablecoins._ler(dados)
    assert s.tolist() == [105.0, 110.0] and s.index[0] == pd.Timestamp("2023-11-14")


def test_rota_com_uma_fonte_fora(monkeypatch):
    serie = _serie(np.linspace(100, 150, 400))

    def barras(tickers, intervalo):
        assert len({bl.calendario(t) for t in tickers}) == 1     # a regra do lote de verdade (sessão 49: o DXY derrubava tudo)
        c = pd.DataFrame({t: serie for t in tickers})
        return {"close": c}
    monkeypatch.setattr(bl, "barras", barras)
    monkeypatch.setattr(fred, "serie", lambda c: (_ for _ in ()).throw(RuntimeError("fora do ar")))
    monkeypatch.setattr(bcb, "serie", lambda c: serie)      # BCB (meta Selic) no ar, sem rede
    monkeypatch.setattr(stablecoins, "total", lambda: serie * 1e9)
    sm.tendencia_macro.limpar()
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/mercado/macro")
    sm.tendencia_macro.limpar()
    assert r.status_code == 200, r.text
    j = r.json()
    por_id = {i["id"]: i for i in j["itens"]}
    assert por_id["spx"]["ok"] and por_id["spx"]["longo"] == "alta" and por_id["stable"]["ok"]
    assert por_id["dxy"]["ok"] and por_id["brent"]["ok"] and por_id["btc"]["ok"]
    assert por_id["selic"]["ok"] and por_id["selic"]["longo"] == "alta"                # BCB no ar
    assert not por_id["hy"]["ok"] and por_id["hy"]["motivo"] == "fonte fora agora"     # só o FRED ficou sem dado
    assert any("FRED" in a for a in j["avisos"])
    assert por_id["cobre_ouro"]["ultimo"] == pytest.approx(1000.0)
    assert TestClient(criar_app(aquecer=False)).get("/api/mercado/macro").status_code == 401
