"""Sessão 36: "escala medo × ganância por ativo na carteira" + "alerta no medo extremo ou ganância extrema".

O índice é o diário de cada FECHAMENTO (componentes com série); o alerta avisa quando ele ENTRA no extremo (no dia
anterior não estava), uma vez por entrada, só depois de o alerta ser criado. Sem internet: o índice é trocado.
"""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica import alertas_email as ae
from analisegrafica.acesso import alertas as ac
from analisegrafica.acesso import banco, preferencias_email as pe
from analisegrafica.analise import medo
from analisegrafica.api import servicos as s
from analisegrafica.api import servicos_alertas as sa
from analisegrafica.api import servicos_medo as smd
from analisegrafica.api.app import criar_app


# ------------------------------------------------------------------ puro
def test_bordas_dos_extremos_sao_as_das_faixas():
    assert medo.faixa(medo.MEDO_EXTREMO - 0.1) == "Medo extremo" and medo.faixa(medo.MEDO_EXTREMO) == "Medo"
    assert medo.faixa(medo.GANANCIA_EXTREMA - 0.1) == "Ganância" and medo.faixa(medo.GANANCIA_EXTREMA) == "Ganância extrema"
    assert medo.extremo(24.9) == "medo" and medo.extremo(25) is None and medo.extremo(76) == "ganancia"
    assert medo.extremo(None) is None and medo.extremo(float("nan")) is None


def _serie(valores, inicio="2026-11-02"):
    return pd.Series(valores, index=pd.bdate_range(inicio, periods=len(valores)), dtype=float)


def test_entrada_conta_uma_vez_e_sair_e_voltar_conta_outra():
    s_ = _serie([50, 30, 20, 18, 12, 30, 80, 85, 90, 20])
    e = medo.entradas_em_extremo(s_)
    assert [(x["data"].strftime("%d/%m"), x["lado"], x["valor"]) for x in e] == [
        ("04/11", "medo", 20.0), ("10/11", "ganancia", 80.0), ("13/11", "medo", 20.0)]
    # de ganância extrema direto para medo extremo também é entrada; e o filtro "desde"
    assert [x["lado"] for x in medo.entradas_em_extremo(s_, desde=pd.Timestamp("2026-11-11"))] == ["medo"]
    # o 1º dia da série não conta (não há dia anterior para saber se já estava lá)
    assert medo.entradas_em_extremo(_serie([10, 12, 30])) == []


def test_leitura_do_ultimo_fechamento():
    le = medo.leitura(_serie([60, 50, 40, 30, 22, 20, 18]))
    assert le["valor"] == 18.0 and le["faixa"] == "Medo extremo" and le["extremo"] == "medo"
    assert le["variacao_1"] == -2.0 and le["variacao_5"] == -32.0 and le["pregoes_na_faixa"] == 3
    assert le["data"] == "2026-11-10"
    assert medo.leitura(_serie([]))["valor"] is None


# ------------------------------------------------------------------ pela API
@pytest.fixture
def cli():
    uid = criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    cid = c.post("/api/carteiras", json={"nome": "Humor"}, headers=APP).json()["id"]
    for t in ("NVDA", "MSFT"):
        c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": t}, headers=APP)
    return c, uid, cid


@pytest.fixture
def indice(monkeypatch):
    """O índice diário de cada ativo (trocável no teste) e as cotações (o medo não usa o histórico do _mercado)."""
    series = {"NVDA": _serie([50, 40, 30, 28, 26]), "MSFT": _serie([60, 65, 70, 72, 74])}

    def falso(t):
        serie = series[t]
        return {"ticker": t, "serie": serie, "fechamento": serie * 0 + 100.0, "leitura": medo.leitura(serie)}

    monkeypatch.setattr(smd, "medo_diario", falso)
    monkeypatch.setattr(sa, "_cotacoes", lambda ts: {t: {"data": "2026-11-06", "preco": 100.0, "anterior": 99.0} for t in ts})
    monkeypatch.setattr(sa, "_barras_diarias", lambda t: pytest.fail("o alerta de medo não pede o histórico de preços"))
    sa._mercado.limpar()
    yield series
    sa._mercado.limpar()


def _avaliar(hoje="2026-11-10"):
    sa._mercado.limpar()
    regras = [r for r in ac.para_avaliar() if r["tipo"] == "medo"]
    return sum(sa._avaliar_medo(r, t, pd.Timestamp(hoje)) for r in regras for t in r["tickers"])


def _criado_em(dia):
    with banco.transacao() as c:
        c.execute("UPDATE alertas_media SET criado_em = ? WHERE tipo = 'medo'", (f"{dia}T00:00:00+00:00",))


def test_escala_da_carteira(cli, indice):
    c, _, cid = cli
    j = c.get(f"/api/carteiras/{cid}/medo").json()
    assert j["ativos"]["NVDA"]["valor"] == 26.0 and j["ativos"]["NVDA"]["faixa"] == "Medo"
    assert j["ativos"]["MSFT"]["faixa"] == "Ganância" and "fechamento" in j["nota"].lower() and len(j["faixas"]) == 5
    outro = logar(TestClient(criar_app(aquecer=False)), "outro@example.com")
    assert outro.get(f"/api/carteiras/{cid}/medo").status_code == 404           # a carteira de outra pessoa


def test_criar_validar_e_ver_na_situacao(cli, indice):
    c, _, cid = cli
    r = c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": None, "lados": "ambos"}, headers=APP)
    assert r.status_code == 201 and r.json()["criadas"] == 1
    j = c.get(f"/api/carteiras/{cid}/alertas").json()
    regra = next(x for x in j["regras"] if x["tipo"] == "medo")
    assert regra["ticker"] is None and regra["direcao"] == "ambos"
    nvda = next(a for a in j["ativos"] if a["ticker"] == "NVDA")["medias"][0]
    assert nvda["tipo"] == "medo" and nvda["media"] == 26.0 and nvda["faixa_medo"] == "Medo"
    # pedir de novo troca os lados (uma regra por ativo e carteira)
    r2 = c.post(f"/api/carteiras/{cid}/alertas/medo", json={"lados": "ganancia"}, headers=APP).json()
    assert r2["criadas"] == 0 and r2["ja_existiam"] == 1
    assert next(x for x in r2["regras"] if x["tipo"] == "medo")["direcao"] == "ganancia"
    # validação: lados, ativo de fora, margem/repetir, e o caminho das médias não cria o tipo medo
    assert c.post(f"/api/carteiras/{cid}/alertas/medo", json={"lados": "tudo"}, headers=APP).status_code == 422
    assert c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": "AAPL"}, headers=APP).status_code == 422
    assert c.put(f"/api/alertas/{regra['id']}", json={"margem": 1}, headers=APP).status_code == 422
    assert c.put(f"/api/alertas/{regra['id']}", json={"repetir": True}, headers=APP).status_code == 422
    assert c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [1], "tipo": "medo"}, headers=APP).status_code == 422
    with pytest.raises(ValueError):
        ac.validar([1], "medo", 0)
    # trocar os lados e desligar pela edição
    assert c.put(f"/api/alertas/{regra['id']}", json={"lados": "medo"}, headers=APP).json()["direcao"] == "medo"
    assert c.put(f"/api/alertas/{regra['id']}", json={"ligado": False}, headers=APP).json()["ligado"] is False


def test_avisa_na_entrada_uma_vez_e_so_depois_de_criar(cli, indice):
    c, uid, cid = cli
    c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": "NVDA"}, headers=APP)
    _criado_em("2026-11-01")
    assert _avaliar() == 0                                   # 26: perto, mas ainda não é medo extremo
    indice["NVDA"] = _serie([50, 40, 30, 28, 26, 22, 19])    # entrou em 09/11 (dias úteis desde 02/11)
    assert _avaliar() == 1
    assert _avaliar() == 0                                   # ficar lá não avisa de novo
    a = c.get("/api/alertas/disparos").json()["disparos"][0]
    assert (a["ticker"], a["tipo"], a["como"], a["dia"], a["media"], a["periodo"]) == \
        ("NVDA", "medo", "entrou_medo_extremo", "2026-11-09", 22.0, 25)
    # sair e voltar = outro aviso
    indice["NVDA"] = _serie([50, 40, 30, 28, 26, 22, 19, 30, 20])
    assert _avaliar("2026-11-12") == 1
    # entrada de ANTES de criar o alerta não conta
    c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": "MSFT", "lados": "ganancia"}, headers=APP)
    indice["MSFT"] = _serie([60, 65, 70, 80, 82])            # entrou em 05/11
    _criado_em("2026-11-07")
    assert _avaliar("2026-11-10") == 0


def test_lados_filtram_o_que_avisa(cli, indice):
    c, _, cid = cli
    c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": "MSFT", "lados": "medo"}, headers=APP)
    _criado_em("2026-11-01")
    indice["MSFT"] = _serie([60, 65, 70, 80, 82])            # ganância extrema, mas pediu só medo
    assert _avaliar() == 0
    c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": "MSFT", "lados": "ganancia"}, headers=APP)
    assert _avaliar() == 1
    a = c.get("/api/alertas/disparos").json()["disparos"][0]
    assert a["como"] == "entrou_ganancia_extrema" and a["periodo"] == 76


def test_app_fechado_no_dia_aviso_sai_depois_com_a_data_certa(cli, indice):
    c, _, cid = cli
    c.post(f"/api/carteiras/{cid}/alertas/medo", json={"ticker": "NVDA"}, headers=APP)
    _criado_em("2026-11-01")
    indice["NVDA"] = _serie([50, 40, 30, 20, 18, 19, 21])    # entrou em 05/11
    assert _avaliar("2026-11-10") == 1
    assert c.get("/api/alertas/disparos").json()["disparos"][0]["dia"] == "2026-11-05"
    # mas não depois de DIAS_ATRAS_MEDO
    with banco.transacao() as con:
        con.execute("DELETE FROM alertas_disparos")
    assert _avaliar("2026-11-30") == 0


def test_email_e_preferencias(cli, indice):
    c, uid, cid = cli
    assert pe.CATEGORIAS["medo"] and pe.TIPO_CATEGORIA["medo"] == "medo"
    frase = ae.frase_alerta({"ticker": "NVDA", "tipo": "medo", "como": "entrou_medo_extremo", "periodo": 25, "media": 19.4,
                             "preco": 140.5, "dia": "2026-11-10"})
    assert frase.startswith("NVDA entrou em MEDO EXTREMO") and "19 de 100" in frase and "24 de 100" in ae.frase_alerta({"ticker": "NVDA", "tipo": "medo", "como": "entrou_medo_extremo", "periodo": 25, "media": 24.6, "preco": 1.0, "dia": "2026-11-10"}) and "10/11/2026" in frase
    r = c.put("/api/conta/alertas-email", json={"tipos": ["medo", "preco"]}, headers=APP)
    assert r.status_code == 200 and "medo" in r.json()["tipos"]
    # exportação LGPD: a regra com os extremos
    c.post(f"/api/carteiras/{cid}/alertas/medo", json={"lados": "ambos"}, headers=APP)
    with banco.conexao() as con:
        regras = ac.exportar(con, uid)["regras"]
    assert any(r["tipo"] == "medo" and r["extremos"] == "ambos" for r in regras)
