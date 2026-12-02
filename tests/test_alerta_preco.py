"""Sessão 27: alerta de PREÇO-ALVO ("como exemplo, valor de um ativo chegou x"). Avisa UMA vez quando o preço sobe (ou
cai) até o alvo — só conta o que o preço fez DEPOIS de o alerta ser ligado — e se desliga; religar arma de novo.
Sem internet: as cotações são trocadas."""
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica import alertas_email as ae
from analisegrafica.acesso import alertas as ac
from analisegrafica.acesso import banco, contas
from analisegrafica.analise import alertas_media as am
from analisegrafica.api import servicos_alertas as sa
from analisegrafica.api.app import criar_app


# ------------------------------------------------------------------ puro
def test_alvo_so_conta_o_que_o_preco_fez_depois_de_ligar():
    f = am.alvo_atingido
    # o preço de agora já passou do alvo
    assert f(110, "sobe", 111, 100, 112, "2026-12-01", None, None, None)
    assert f(100, "cai", 99.5, 99, 104, "2026-12-01", None, None, None)
    # 1ª conferência: a máxima do pregão pode ser de ANTES do alerta → não conta
    assert not f(110, "sobe", 104, 103, 110.8, "2026-12-01", None, None, None)
    # mesmo pregão: só máxima NOVA (além da vista) no alvo
    assert not f(110, "sobe", 104, 103, 110.8, "2026-12-01", "2026-12-01", 103, 110.8)
    assert f(110, "sobe", 104, 103, 111.2, "2026-12-01", "2026-12-01", 103, 110.8)
    assert not f(115, "sobe", 104, 103, 111.2, "2026-12-01", "2026-12-01", 103, 110.8)      # nova, mas abaixo do alvo
    assert f(100, "cai", 104, 99.9, 110, "2026-12-01", "2026-12-01", 101, 110)
    # pregão seguinte: a faixa inteira dele conta; cotação de pregão anterior ao visto (fonte atrasada), não
    assert f(110, "sobe", 104, 103, 110.1, "2026-12-02", "2026-12-01", 103, 108)
    assert not f(110, "sobe", 104, 103, 110.1, "2026-11-30", "2026-12-01", 103, 108)
    assert not f(110, "sobe", 104, None, None, "2026-12-02", "2026-12-01", 103, 108)        # sem faixa: só o preço


# ------------------------------------------------------------------ pela API
@pytest.fixture
def cli():
    uid = criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    cid = c.post("/api/carteiras", json={"nome": "Alvos"}, headers=APP).json()["id"]
    for t in ("NVDA", "MSFT"):
        c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": t}, headers=APP)
    return c, uid, cid


@pytest.fixture
def cotacao(monkeypatch):
    estado = {"NVDA": {"data": "2026-12-01", "preco": 104.0, "anterior": 103.0, "minima": 103.0, "maxima": 110.8}}
    historico = []
    monkeypatch.setattr(sa, "_cotacoes", lambda ts: {t: dict(estado[t]) for t in ts if t in estado})
    monkeypatch.setattr(sa, "_barras_diarias", lambda t: historico.append(t))   # preço-alvo não precisa de histórico
    sa._mercado.limpar()
    yield estado, historico
    sa._mercado.limpar()


def _avaliar():
    sa._mercado.limpar()
    return sa.avaliar_uma_vez()


def test_criar_validar_e_ver_na_situacao(cli, cotacao):
    c, uid, cid = cli
    url = f"/api/carteiras/{cid}/alertas/preco"
    assert c.post(url, json={"ticker": "NVDA", "valor": 110, "direcao": "sobe"}).status_code == 403   # sem X-Analise-App
    for ruim in ({"ticker": "NVDA", "valor": 0, "direcao": "sobe"}, {"ticker": "NVDA", "valor": 110, "direcao": "lado"},
                 {"ticker": "AAPL", "valor": 110, "direcao": "sobe"}, {"ticker": "NVDA", "valor": 1e9, "direcao": "cai"},
                 {"ticker": "", "valor": 110, "direcao": "sobe"}):
        assert c.post(url, json=ruim, headers=APP).status_code == 422, ruim
    r = c.post(url, json={"ticker": "nvda", "valor": 110, "direcao": "sobe"}, headers=APP)
    assert r.status_code == 201 and r.json()["criadas"] == 1
    assert c.post(url, json={"ticker": "NVDA", "valor": 110, "direcao": "sobe"}, headers=APP).json()["ja_existiam"] == 1
    d = c.post(url, json={"ticker": "NVDA", "valor": 95.5, "direcao": "cai"}, headers=APP).json()
    regras = [x for x in d["regras"] if x["tipo"] == "preco"]
    assert sorted((x["valor"], x["direcao"]) for x in regras) == [(95.5, "cai"), (110.0, "sobe")]
    assert len({x["periodo"] for x in regras}) == 2                                    # cada alvo com o seu número
    nvda = next(a for a in d["ativos"] if a["ticker"] == "NVDA")
    alvo = next(m for m in nvda["medias"] if m["tipo"] == "preco" and m["valor"] == 110)
    assert alvo["direcao"] == "sobe" and alvo["lado"] == "abaixo" and alvo["distancia"] == pytest.approx(104 / 110 - 1)
    assert cotacao[1] == []                                                           # nenhum histórico baixado
    # margem não existe no preço-alvo; o alerta de média não aceita tipo 'preco'
    aid = regras[0]["id"]
    assert c.put(f"/api/alertas/{aid}", json={"margem": 1}, headers=APP).status_code == 422
    assert c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [1], "tipo": "preco"}, headers=APP).status_code == 422
    # outra pessoa não mexe
    outro = logar(TestClient(criar_app(aquecer=False)), "outro@example.com")
    assert outro.put(f"/api/alertas/{aid}", json={"ligado": False}, headers=APP).status_code == 404


def test_avisa_uma_vez_desliga_e_religar_arma_de_novo(cli, cotacao):
    c, uid, cid = cli
    estado, _ = cotacao
    c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": 110, "direcao": "sobe"}, headers=APP)
    assert _avaliar()["novos"] == 0            # a máxima de 110,8 já existia quando o alerta foi ligado
    assert _avaliar()["novos"] == 0            # nada novo no pregão
    estado["NVDA"]["maxima"] = 111.4           # máxima NOVA acima do alvo (o preço voltou para 108)
    estado["NVDA"]["preco"] = 108.0
    assert _avaliar()["novos"] == 1
    regra = ac.da_carteira(uid, cid)[0]
    assert regra["ligado"] is False and regra["disparado_em"]
    aviso = ac.disparos(uid)["disparos"][0]
    assert (aviso["tipo"], aviso["como"], aviso["media"], aviso["preco"]) == ("preco", "subiu_ate", 110.0, 108.0)
    assert ae.frase_alerta(aviso) == "NVDA subiu até o seu preço-alvo de US$ 110,00 (preço US$ 108,00)"
    assert _avaliar()["regras"] == 0           # desligado: nem é conferido
    # religar no mesmo pregão: número novo (o aviso é único por número e dia) e nada da faixa vista antes
    numero = regra["periodo"]
    r = c.put(f"/api/alertas/{regra['id']}", json={"ligado": True}, headers=APP).json()
    assert r["ligado"] is True and r["periodo"] > numero
    assert _avaliar()["novos"] == 0            # 1ª conferência de novo: só o preço de agora (108)
    estado["NVDA"]["preco"] = 110.5
    assert _avaliar()["novos"] == 1 and len(ac.disparos(uid)["disparos"]) == 2


def test_cai_ate_no_pregao_seguinte_e_dados_na_exportacao(cli, cotacao):
    c, uid, cid = cli
    estado, _ = cotacao
    c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": 100, "direcao": "cai"}, headers=APP)
    assert _avaliar()["novos"] == 0
    estado["NVDA"].update(data="2026-12-02", preco=101.0, minima=99.7, maxima=104.0)   # mínima do pregão seguinte
    assert _avaliar()["novos"] == 1
    assert ac.disparos(uid)["disparos"][0]["como"] == "caiu_ate"
    dados = contas.meus_dados(uid)["alertas_de_media"]
    assert dados["regras"][0]["alvo_usd"] == 100 and dados["regras"][0]["direcao"] == "cai"
    assert dados["avisos"][0]["nivel"] == 100


def test_desligar_no_meio_nao_dispara(cli, cotacao):
    """O avaliador leu a regra, a pessoa desligou antes de ele gravar: não avisa (o UPDATE confere ligado e número)."""
    c, uid, cid = cli
    c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": 100, "direcao": "sobe"}, headers=APP)
    regra = ac.para_avaliar()[0]
    ac.alterar(uid, regra["id"], ligado=False)
    assert ac.disparar_preco(regra, "NVDA", "2026-12-01", 104.0, "subiu_ate") is False
    assert ac.disparos(uid)["disparos"] == []


def test_banco_antigo_ganha_as_colunas_do_alvo(tmp_path):
    import sqlite3
    con = sqlite3.connect(tmp_path / "velho.db")
    con.execute("CREATE TABLE alertas_media (id TEXT PRIMARY KEY, periodo INTEGER)")
    banco._garantir_colunas(con, "alertas_media", banco.COLUNAS_ALVO)
    banco._garantir_colunas(con, "alertas_media", banco.COLUNAS_ALVO)        # duas vezes: não quebra
    assert set(banco.COLUNAS_ALVO) <= {r[1] for r in con.execute("PRAGMA table_info(alertas_media)")}
    con.close()


# ------------------------------------------------------------------ repetir ("quando o ativo chegar x mais que uma vez")
def test_rearmar_so_quando_o_preco_volta_para_o_outro_lado():
    f = am.alvo_rearmado
    assert f(110, "sobe", 109.9, 109, 112, "2026-12-01", "2026-12-01", 109.5, 112)        # voltou para baixo do alvo
    assert not f(110, "sobe", 110.0, 109.8, 112, "2026-12-01", None, None, None)        # NO alvo não é "o outro lado"
    assert not f(110, "sobe", 111, 109.5, 112, "2026-12-01", "2026-12-01", 109.5, 112)  # a mínima já era essa no aviso
    assert f(110, "sobe", 111, 109.2, 112, "2026-12-01", "2026-12-01", 109.5, 112)      # mínima NOVA abaixo do alvo
    assert f(110, "sobe", 111, 109.9, 112, "2026-12-02", "2026-12-01", 109.5, 112)      # pregão seguinte: a faixa inteira
    assert f(100, "cai", 100.5, 99, 100.6, "2026-12-01", None, None, None)              # alvo de queda: voltou para cima


def test_repetir_avisa_de_novo_depois_de_voltar_no_maximo_um_por_pregao(cli, cotacao):
    c, uid, cid = cli
    estado, _ = cotacao
    r = c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": 104, "direcao": "sobe", "repetir": True},
               headers=APP)
    assert r.status_code == 201
    regra = next(x for x in r.json()["regras"] if x["tipo"] == "preco")
    assert regra["repetir"] is True and regra["armado"] is True
    assert _avaliar()["novos"] == 1                       # o preço de agora (104) já está no alvo
    regra = ac.da_carteira(uid, cid)[0]
    assert regra["ligado"] is True and regra["armado"] is False       # continua ligado, esperando o preço voltar
    estado["NVDA"].update(preco=103.0, minima=102.5)      # voltou para baixo e subiu de novo no MESMO pregão
    assert _avaliar()["novos"] == 0
    estado["NVDA"].update(preco=104.5, maxima=111.0)
    assert _avaliar()["novos"] == 0                       # no máximo um aviso por pregão
    # pregão seguinte, o preço segue acima: não "chegou" de novo (não voltou para baixo depois do aviso)
    estado["NVDA"].update(data="2026-12-02", preco=106.0, minima=105.0, maxima=107.0)
    assert _avaliar()["novos"] == 0 and ac.da_carteira(uid, cid)[0]["armado"] is False
    estado["NVDA"].update(preco=103.5, minima=103.5)      # voltou para baixo do alvo → arma
    assert _avaliar()["novos"] == 0 and ac.da_carteira(uid, cid)[0]["armado"] is True
    estado["NVDA"].update(preco=104.2, maxima=107.0)      # chegou de novo (o preço de agora)
    assert _avaliar()["novos"] == 1
    avisos = ac.disparos(uid)["disparos"]
    assert [a["dia"] for a in avisos] == ["2026-12-02", "2026-12-01"] and {a["como"] for a in avisos} == {"subiu_ate"}
    assert len({a["periodo"] for a in avisos}) == 1       # o mesmo alvo (número) avisou duas vezes, em pregões diferentes


def test_trocar_entre_uma_vez_e_repetir(cli, cotacao):
    c, uid, cid = cli
    r = c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": 104, "direcao": "sobe"}, headers=APP)
    aid = next(x for x in r.json()["regras"] if x["tipo"] == "preco")["id"]
    assert c.put(f"/api/alertas/{aid}", json={"repetir": True}, headers=APP).json()["repetir"] is True
    assert _avaliar()["novos"] == 1
    # já avisou e esperava o preço voltar: voltar para "uma vez" = já foi → desliga (ligue de novo para outro aviso)
    r = c.put(f"/api/alertas/{aid}", json={"repetir": False}, headers=APP).json()
    assert r["repetir"] is False and r["ligado"] is False
    r = c.put(f"/api/alertas/{aid}", json={"ligado": True}, headers=APP).json()
    assert r["ligado"] is True and r["armado"] is True
    # alerta de média não tem "repetir" (já avisa em cada pregão)
    media = c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [21]}, headers=APP).json()["regras"]
    mid = next(x for x in media if x["tipo"] == "simples")["id"]
    assert c.put(f"/api/alertas/{mid}", json={"repetir": True}, headers=APP).status_code == 422
    assert contas.meus_dados(uid)["alertas_de_media"]["regras"][0]["avisa"] in ("uma vez", "toda vez que chegar (no máximo uma por pregão)")
