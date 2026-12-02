"""Sessão 16: alertas de média móvel dos ativos da carteira ("quando chega a determinadas médias, como 200, 56, 21").
Sem internet: cotações e histórico são trocados."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, SENHA, criar_conta, logar
from analisegrafica.acesso import alertas as ac
from analisegrafica.acesso import banco
from analisegrafica.analise import alertas_media as am
from analisegrafica.api import servicos_alertas as sa
from analisegrafica.api.app import criar_app


# ------------------------------------------------------------------ puro
def test_media_usa_so_fechamentos_anteriores_ao_pregao():
    idx = pd.bdate_range("2025-01-01", periods=260)
    c = pd.Series(np.arange(260, dtype=float), index=idx)
    hoje = idx[-1]
    assert am.nivel(c, 21, "simples", antes_de=hoje) == pytest.approx(np.arange(238, 259).mean())   # sem o dia de hoje
    assert am.nivel(c, 300, "simples") is None                                                   # histórico curto
    e = am.nivel(c, 21, "exponencial", antes_de=hoje)
    assert e == pytest.approx(c.iloc[:-1].ewm(span=21, adjust=False, min_periods=21).mean().iloc[-1])
    assert am.nivel(c, 21, "simples") > am.nivel(c, 21, "simples", antes_de=hoje)                # a de hoje não entra


def test_como_o_preco_chegou_a_media():
    assert am.avaliar(100, anterior=103, preco=101, minima=99.8, maxima=103.5) == "tocou_de_cima"     # testou por cima
    assert am.avaliar(100, anterior=97, preco=98, minima=96.5, maxima=100.2) == "tocou_de_baixo"
    assert am.avaliar(100, anterior=103, preco=99, minima=98, maxima=103) == "cruzou_para_baixo"
    assert am.avaliar(100, anterior=97, preco=102, minima=101, maxima=103) == "cruzou_para_cima"      # salto: a faixa não mostra
    assert am.avaliar(100, anterior=103, preco=102, minima=101, maxima=104) is None                    # não chegou
    assert am.avaliar(100, anterior=103, preco=102, minima=101, maxima=104, margem_pct=1.5) == "perto_de_cima"
    assert am.avaliar(100, anterior=103, preco=101.2) is None                                          # sem faixa do dia


# ------------------------------------------------------------------ regras
@pytest.fixture
def cli():
    uid = criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    cid = c.post("/api/carteiras", json={"nome": "Médias"}, headers=APP).json()["id"]
    for t in ("NVDA", "MSFT"):
        c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": t}, headers=APP)
    return c, uid, cid


@pytest.fixture
def mercado(monkeypatch):
    """Histórico: 100 por 239 pregões e 110 nos 21 últimos. Hoje: veio de 110,5 e a faixa foi a 103,5."""
    idx = pd.bdate_range(end="2026-11-24", periods=260)
    fech = pd.Series([100.0] * 239 + [110.0] * 20 + [110.5], index=idx)
    estado = {"cot": {t: {"data": "2026-11-25", "preco": 104.0, "anterior": 110.5, "minima": 103.5, "maxima": 110.8}
                      for t in ("NVDA", "MSFT")}}
    monkeypatch.setattr(sa, "_cotacoes", lambda ts: {t: estado["cot"][t] for t in ts if t in estado["cot"]})
    diario = pd.DataFrame({"open": fech, "high": fech, "low": fech, "close": fech, "volume": 1e6})
    monkeypatch.setattr(sa, "_barras_diarias", lambda t: diario)
    monkeypatch.setattr(sa.ac_carteira, "ver", sa.ac_carteira.ver)   # (real: dono conferido no banco)
    sa._mercado.limpar()
    yield estado, fech
    sa._mercado.limpar()


def test_criar_validar_e_ver_a_situacao(cli, mercado):
    c, uid, cid = cli
    assert c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [21]}).status_code == 403          # sem X-Analise-App
    r = c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [200, 56, 21]}, headers=APP)
    assert r.status_code == 201 and r.json()["criadas"] == 3
    d = c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [21, 9]}, headers=APP).json()
    assert d["criadas"] == 1 and d["ja_existiam"] == 1                                                 # 21 já existia
    for ruim in ({"periodos": [1]}, {"periodos": [21], "margem": 9}, {"periodos": []},
                 {"periodos": [21], "ticker": "AAPL"}, {"periodos": [21], "tipo": "triangular"}):
        assert c.post(f"/api/carteiras/{cid}/alertas", json=ruim, headers=APP).status_code == 422, ruim
    s = c.get(f"/api/carteiras/{cid}/alertas").json()
    nvda = next(a for a in s["ativos"] if a["ticker"] == "NVDA")
    assert [m["periodo"] for m in nvda["medias"]] == [200, 56, 21, 9] and nvda["preco"] == 104.0
    m56 = next(m for m in nvda["medias"] if m["periodo"] == 56)
    assert m56["media"] == pytest.approx((35 * 100 + 20 * 110 + 110.5) / 56) and m56["hoje"] == "tocou_de_cima"
    assert m56["lado"] == "acima" and m56["distancia"] == pytest.approx(104 / m56["media"] - 1)
    assert "não recomendação" in s["aviso"]


def test_regras_sao_do_dono_e_saem_com_o_ativo_a_carteira_e_a_conta(cli, mercado):
    c, uid, cid = cli
    c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [200]}, headers=APP)
    c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [21], "ticker": "NVDA"}, headers=APP)
    regras = ac.da_carteira(uid, cid)
    so_nvda = next(r for r in regras if r["ticker"] == "NVDA")
    outro = logar(TestClient(criar_app(aquecer=False)), "outro@example.com")
    assert outro.get(f"/api/carteiras/{cid}/alertas").status_code == 404                              # nem confirma que existe
    assert outro.delete(f"/api/alertas/{so_nvda['id']}", headers=APP).status_code == 404
    assert c.put(f"/api/alertas/{so_nvda['id']}", json={"ligado": False}, headers=APP).json()["ligado"] is False
    c.delete(f"/api/carteiras/{cid}/ativos/NVDA", headers=APP)                                         # a regra só dele sai
    assert [r["ticker"] for r in ac.da_carteira(uid, cid)] == [None]
    exportado = c.get("/api/conta/dados").json()["alertas_de_media"]
    assert exportado["regras"][0]["media_dias"] == 200 and exportado["regras"][0]["ativo"] == "todos da carteira"
    c.delete(f"/api/carteiras/{cid}", headers=APP)                                                     # sai com a carteira
    with banco.conexao() as k:
        assert k.execute("SELECT COUNT(*) FROM alertas_media WHERE usuario_id = ?", (uid,)).fetchone()[0] == 0
    cid2 = c.post("/api/carteiras", json={"nome": "Outra"}, headers=APP).json()["id"]
    c.post(f"/api/carteiras/{cid2}/ativos", json={"ticker": "MSFT"}, headers=APP)
    c.post(f"/api/carteiras/{cid2}/alertas", json={"periodos": [56]}, headers=APP)
    sa.avaliar_uma_vez()
    assert c.post("/api/conta/excluir", json={"senha": SENHA}, headers=APP).status_code == 200          # e com a conta
    with banco.conexao() as k:
        for tabela in ("alertas_media", "alertas_disparos"):
            assert k.execute(f"SELECT COUNT(*) FROM {tabela} WHERE usuario_id = ?", (uid,)).fetchone()[0] == 0


def test_limite_de_regras_por_pessoa(cli, monkeypatch):
    c, uid, cid = cli
    monkeypatch.setattr(ac, "MAX_REGRAS", 4)
    assert c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [200, 56, 21]}, headers=APP).status_code == 201
    r = c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [9, 5]}, headers=APP)
    assert r.status_code == 422 and "limite" in r.json()["erro"]


# ------------------------------------------------------------------ avaliador
def test_avaliador_avisa_uma_vez_por_dia_e_so_regra_ligada(cli, mercado):
    c, uid, cid = cli
    estado, _ = mercado
    c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [200, 56, 21]}, headers=APP)          # toda a carteira
    c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [200], "tipo": "exponencial", "margem": 3}, headers=APP)
    r = sa.avaliar_uma_vez()
    # MM21 cruzou para baixo e MM56 foi tocada por cima, nos 2 ativos; MM200 ficou longe; MME200 a até 3%: perto
    assert r["novos"] == 6
    d = c.get("/api/alertas/disparos").json()
    assert d["nao_vistos"] == 6 and {x["como"] for x in d["disparos"]} == {"cruzou_para_baixo", "tocou_de_cima", "perto_de_cima"}
    assert all(x["carteira"] == "Médias" and x["dia"] == "2026-11-25" for x in d["disparos"])
    sa._mercado.limpar()
    assert sa.avaliar_uma_vez()["novos"] == 0                                                          # mesmo dia: não repete
    regra21 = next(r for r in ac.da_carteira(uid, cid) if r["periodo"] == 21)
    c.put(f"/api/alertas/{regra21['id']}", json={"ligado": False}, headers=APP)
    for q in estado["cot"].values():
        q["data"] = "2026-11-26"                                                                       # outro pregão
    sa._mercado.limpar()
    assert sa.avaliar_uma_vez()["novos"] == 4                                                          # sem a MM21 desligada
    assert c.post("/api/alertas/disparos/vistos", json={}, headers=APP).json()["marcados"] == 10
    assert c.get("/api/alertas/disparos").json()["nao_vistos"] == 0


def test_avaliador_sem_regra_nao_busca_dado(monkeypatch):
    def nao(*a, **k):
        raise AssertionError("sem regra ligada, nada de buscar cotação")

    monkeypatch.setattr(sa, "_cotacoes", nao)
    assert sa.avaliar_uma_vez() == {"regras": 0, "ativos": 0, "novos": 0}


def test_aviso_de_privacidade_fala_dos_alertas():
    from analisegrafica.acesso import aviso, contas
    assert "Alertas (médias" in aviso.obter()["markdown"] and contas.AVISO_VERSAO >= "2026-11-25.2"
