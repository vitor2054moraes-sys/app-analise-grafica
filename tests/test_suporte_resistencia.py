"""Sessão 25 — alertas de suporte e resistência ("no alerta, pontos de suporte e resistência")."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica.acesso import alertas as ac
from analisegrafica.analise import suporte_resistencia as sr
from analisegrafica.api import servicos_alertas as sa
from analisegrafica.api.app import criar_app


def _zigue(n=260, fim="2026-11-24", baixo=100.0, alto=120.0, meia=15):
    """Vai e volta entre `baixo` e `alto` (meia onda de `meia` pregões): topos em ~alto e fundos em ~baixo."""
    idx = pd.bdate_range(end=fim, periods=n)
    fase = np.arange(n) % (2 * meia)
    c = np.where(fase < meia, baixo + (alto - baixo) * fase / meia, alto - (alto - baixo) * (fase - meia) / meia)
    return pd.DataFrame({"open": c, "high": c * 1.002, "low": c * 0.998, "close": c, "volume": 1e6}, index=idx)


def test_niveis_juntam_os_pivos_e_contam_os_toques():
    nivs = sr.niveis(_zigue())
    assert len(nivs) == 2
    fundo, topo = nivs
    assert fundo["preco"] == pytest.approx(99.8, abs=0.05) and fundo["fundos"] >= 5 and fundo["topos"] == 0
    assert topo["preco"] == pytest.approx(120.24, abs=0.05) and topo["topos"] >= 5 and topo["toques"] == topo["topos"]


def test_niveis_nao_olham_o_futuro():
    df = _zigue()
    inteiro = sr.niveis(df)
    # um pivô só é conhecido PIVO_K pregões depois: cortar as últimas barras nunca cria nível que não existia
    for corte in (1, 3, sr.PIVO_K, 12):
        parcial = sr.niveis(df.iloc[:-corte])
        assert all(any(abs(p["preco"] - q["preco"]) < 0.5 for q in inteiro) for p in parcial)
    # o último pivô marcado tem pelo menos PIVO_K pregões depois dele dentro da janela
    ultimo = max(pd.Timestamp(n["ultimo"]) for n in inteiro)
    assert (df.index > ultimo).sum() >= sr.PIVO_K
    assert sr.niveis(df.iloc[:15]) == []                                             # curto demais: nada inventado


def test_papel_pela_posicao_de_agora_e_chegada():
    nivs = [{"preco": 100.0, "toques": 3, "topos": 0, "fundos": 3}, {"preco": 120.0, "toques": 2, "topos": 2, "fundos": 0},
            {"preco": 130.0, "toques": 1, "topos": 1, "fundos": 0}]
    assert [n["preco"] if n else None for n in sr.mais_perto(nivs, 110)] == [100.0, 120.0]
    assert [n["preco"] if n else None for n in sr.mais_perto(nivs, 125)] == [120.0, 130.0]   # o topo rompido vira suporte
    assert sr.mais_perto(nivs, 90)[0] is None
    n, papel, como = sr.chegada(nivs, anterior=104, preco=101, minima=99.9, maxima=104.5)
    assert (n["preco"], papel, como) == (100.0, "suporte", "tocou_de_cima")
    n, papel, como = sr.chegada(nivs, anterior=118, preco=121, minima=117, maxima=121.5)
    assert (n["preco"], papel, como) == (120.0, "resistencia", "cruzou_para_cima")
    assert sr.chegada(nivs, anterior=110, preco=111, minima=109, maxima=112) is None
    n, _, como = sr.chegada(nivs, anterior=110, preco=111, minima=109, maxima=119.5, margem_pct=1)
    assert n["preco"] == 120.0 and como == "perto_de_baixo"


# ------------------------------------------------------------------ rota e avaliador
@pytest.fixture
def mercado(monkeypatch):
    diario = _zigue()
    ant = float(diario["close"].iloc[-1])
    cot = {"data": "2026-11-25", "preco": 100.6, "anterior": ant, "minima": 99.7, "maxima": ant + 0.2}
    monkeypatch.setattr(sa, "_cotacoes", lambda ts: {t: dict(cot) for t in ts})
    monkeypatch.setattr(sa, "_barras_diarias", lambda t: diario)
    sa._mercado.limpar()
    yield cot
    sa._mercado.limpar()


def test_criar_ver_e_avisar_suporte_e_resistencia(mercado):
    uid = criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    cid = c.post("/api/carteiras", json={"nome": "SR"}, headers=APP).json()["id"]
    c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": "NVDA"}, headers=APP)
    assert c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [5], "tipo": "sr"}, headers=APP).status_code == 422
    r = c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [6], "tipo": "sr"}, headers=APP)
    assert r.status_code == 201, r.text
    s = c.get(f"/api/carteiras/{cid}/alertas").json()
    m = s["ativos"][0]["medias"][0]
    assert m["tipo"] == "sr" and m["periodo"] == 6
    assert m["suporte"]["preco"] == pytest.approx(99.8, abs=0.05) and m["resistencia"]["preco"] == pytest.approx(120.24, abs=0.05)
    assert m["hoje"] == "tocou_de_cima" and m["papel_hoje"] == "suporte" and m["suporte"]["toques"] >= 3
    assert "suporte/resistência" in s["aviso"]
    assert sa.avaliar_uma_vez()["novos"] == 1
    aviso = c.get("/api/alertas/disparos").json()["disparos"][0]
    assert aviso["tipo"] == "sr" and aviso["como"] == "tocou_de_cima" and aviso["media"] == pytest.approx(99.8, abs=0.05)
    sa._mercado.limpar()
    assert sa.avaliar_uma_vez()["novos"] == 0                                         # mesmo pregão: não repete
    regras = c.get("/api/conta/dados").json()["alertas_de_media"]["regras"]
    assert regras[0]["tipo"] == "sr" and regras[0]["janela_meses"] == 6
    assert [x["tipo"] for x in ac.da_carteira(uid, cid)] == ["sr"]
