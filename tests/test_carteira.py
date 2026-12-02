"""Carteira de cada usuário e tipos de ativo da barra do topo (sessão 09). Sem internet."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica.acesso import carteira, contas
from analisegrafica.api import servicos
from analisegrafica.api.app import criar_app
from analisegrafica.dados import catalogo


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.setattr(servicos.catalogo, "cotacoes", lambda ts: {t: {"preco": 10.0, "dia": 0.01} for t in ts})
    monkeypatch.setattr(servicos.precos, "perfil", lambda t: {"nome": f"Empresa {t}", "tipo": "EQUITY", "industria": ""})
    criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    return TestClient(criar_app(aquecer=False))


def test_varias_carteiras_por_usuario(cli):
    logar(cli, "cliente@example.com")
    assert cli.post("/api/carteiras", json={"nome": "Dividendos"}).status_code == 403  # sem X-Analise-App
    div = cli.post("/api/carteiras", json={"nome": "  Dividendos  "}, headers=APP).json()
    cri = cli.post("/api/carteiras", json={"nome": "Cripto"}, headers=APP).json()
    assert div["nome"] == "Dividendos" and div["itens"] == []
    assert cli.post("/api/carteiras", json={"nome": "dividendos"}, headers=APP).status_code == 422  # nome repetido
    r = cli.post(f"/api/carteiras/{div['id']}/ativos", json={"ticker": "ko"}, headers=APP)
    assert r.status_code == 200 and [i["ticker"] for i in r.json()["itens"]] == ["KO"] and r.json()["itens"][0]["preco"] == 10.0
    cli.post(f"/api/carteiras/{cri['id']}/ativos", json={"ticker": "btc"}, headers=APP)
    cli.post(f"/api/carteiras/{cri['id']}/ativos", json={"ticker": "eth"}, headers=APP)
    lista = cli.get("/api/carteiras").json()
    assert [(c["nome"], c["tickers"]) for c in lista["carteiras"]] == [("Dividendos", ["KO"]), ("Cripto", ["BTC-USD", "ETH-USD"])]
    assert cli.get(f"/api/carteiras/{cri['id']}").json()["itens"][0]["tipo"] == "criptos"
    assert cli.put(f"/api/carteiras/{cri['id']}", json={"nome": "Cripto grandes"}, headers=APP).json()["nome"] == "Cripto grandes"
    assert [i["ticker"] for i in cli.delete(f"/api/carteiras/{cri['id']}/ativos/BTC-USD", headers=APP).json()["itens"]] == ["ETH-USD"]
    assert cli.post(f"/api/carteiras/{div['id']}/ativos", json={"ticker": "x;y"}, headers=APP).status_code == 422
    assert cli.delete(f"/api/carteiras/{div['id']}", headers=APP).status_code == 200
    assert [c["nome"] for c in cli.get("/api/carteiras").json()["carteiras"]] == ["Cripto grandes"]
    # a carteira de outra pessoa nem aparece: 404 em tudo
    cli.post("/api/auth/logout", headers=APP)
    logar(cli, "outro@example.com")
    assert cli.get("/api/carteiras").json()["carteiras"] == []
    assert cli.get(f"/api/carteiras/{cri['id']}").status_code == 404
    assert cli.post(f"/api/carteiras/{cri['id']}/ativos", json={"ticker": "NVDA"}, headers=APP).status_code == 404
    assert cli.put(f"/api/carteiras/{cri['id']}", json={"nome": "minha"}, headers=APP).status_code == 404
    assert cli.delete(f"/api/carteiras/{cri['id']}", headers=APP).status_code == 404


def test_carteiras_entram_na_exportacao_e_saem_com_a_conta():
    uid = criar_conta("cliente", email="cliente2@example.com")
    c = carteira.criar(uid, "Longo prazo")
    carteira.adicionar(uid, c["id"], "AAPL")
    exp = contas.meus_dados(uid)["carteiras"]
    assert exp[0]["nome"] == "Longo prazo" and exp[0]["ativos"][0]["ticker"] == "AAPL"
    from analisegrafica.acesso import banco
    with banco.transacao() as con:
        con.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
    with banco.conexao() as con:
        assert con.execute("SELECT COUNT(*) FROM carteiras").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM carteira_itens").fetchone()[0] == 0


def test_limites(monkeypatch):
    uid = criar_conta("cliente", email="cliente3@example.com")
    monkeypatch.setattr(carteira, "MAXIMO", 2)
    monkeypatch.setattr(carteira, "MAX_CARTEIRAS", 1)
    c = carteira.criar(uid, "Uma")
    carteira.adicionar(uid, c["id"], "AAPL")
    carteira.adicionar(uid, c["id"], "MSFT")
    with pytest.raises(ValueError, match="até 2"):
        carteira.adicionar(uid, c["id"], "NVDA")
    with pytest.raises(ValueError, match="até 1 carteiras"):
        carteira.criar(uid, "Outra")
    with pytest.raises(ValueError):
        carteira.criar(uid, "x" * 41)


def test_migra_a_carteira_unica_antiga_sem_perder_nada():
    """Até 19/11/2026 havia UMA carteira por usuário (tabela `carteira`): vira "Minha carteira", na mesma ordem."""
    from analisegrafica.acesso import banco
    uid = criar_conta("cliente", email="cliente4@example.com")
    with banco.conexao() as con:
        con.execute("CREATE TABLE carteira (usuario_id TEXT NOT NULL, ticker TEXT NOT NULL, criado_em TEXT NOT NULL, "
                    "PRIMARY KEY (usuario_id, ticker))")
        for t in ("NVDA", "BTC-USD", "AAPL"):
            con.execute("INSERT INTO carteira VALUES (?, ?, '2026-11-19T20:00:00+00:00')", (uid, t))
    lista = carteira.listar(uid)  # a próxima conexão migra
    assert [(c["nome"], c["tickers"]) for c in lista] == [("Minha carteira", ["NVDA", "BTC-USD", "AAPL"])]
    with banco.conexao() as con:
        assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'carteira'").fetchone() is None
    assert carteira.listar(uid) == lista  # roda uma vez só


def test_classe_da_busca_respeita_o_tipo_e_o_escopo():
    c = catalogo.classe_da_busca
    assert c({"quoteType": "EQUITY", "symbol": "AAPL", "exchange": "NMS", "industry": "Consumer Electronics"}) == "acoes"
    assert c({"quoteType": "EQUITY", "symbol": "APLE", "exchange": "NYQ", "industry": "REIT—Hotel & Motel"}) == "reits"
    assert c({"quoteType": "ETF", "symbol": "TLT", "exchange": "NGM", "shortname": "iShares 20+ Year Treasury Bond"}) == "renda_fixa"
    assert c({"quoteType": "ETF", "symbol": "QQQ", "exchange": "NGM", "shortname": "Invesco QQQ Trust"}) == "etfs"
    assert c({"quoteType": "CRYPTOCURRENCY", "symbol": "SOL-USD"}) == "criptos"
    assert c({"quoteType": "CRYPTOCURRENCY", "symbol": "SOL-BRL"}) is None
    # sessão 29: a B3 entrou ("coloque investimentos da B3 no app"); outras bolsas continuam fora
    assert c({"quoteType": "EQUITY", "symbol": "PETR4.SA", "exchange": "SAO"}) == "b3"
    assert c({"quoteType": "ETF", "symbol": "BOVA11.SA", "exchange": "SAO"}) == "b3"
    assert c({"quoteType": "EQUITY", "symbol": "SHOP.TO", "exchange": "TOR"}) is None
    assert c({"quoteType": "EQUITY", "symbol": "PETR4.SA", "exchange": "NMS"}) is None   # .SA fora da bolsa de São Paulo
    assert c({"quoteType": "FUTURE", "symbol": "ZB=F", "exchange": "CBT"}) is None


def test_busca_filtra_pelo_tipo(monkeypatch, tmp_path):
    from analisegrafica import cache
    monkeypatch.setattr(cache, "CACHE", tmp_path)

    class Falso:
        def __init__(self, *a, **k):
            self.quotes = [{"symbol": "AAPL", "quoteType": "EQUITY", "exchange": "NMS", "shortname": "Apple Inc."},
                           {"symbol": "APLE", "quoteType": "EQUITY", "exchange": "NYQ", "shortname": "Apple Hospitality REIT",
                            "industry": "REIT—Hotel & Motel"},
                           {"symbol": "SAAPL=F", "quoteType": "FUTURE", "exchange": "CME"}]

    monkeypatch.setattr(catalogo.yf, "Search", Falso)
    assert [i["ticker"] for i in catalogo.buscar("apple")] == ["AAPL", "APLE"]
    assert [i["ticker"] for i in catalogo.buscar("apple", "reits")] == ["APLE"]
    assert catalogo.buscar("apple", "b3") == []          # sessão 29: "b3" é tipo válido (aqui ninguém da B3)
    with pytest.raises(ValueError):
        catalogo.buscar("apple", "tesouro")


def test_resumo_de_fechamentos():
    idx = pd.bdate_range("2025-01-01", periods=300)
    c = pd.Series(range(100, 400), index=idx, dtype=float)
    r = catalogo.resumo_fechamentos(c)
    assert r["preco"] == 399 and r["dia"] == pytest.approx(399 / 398 - 1) and r["ano"] is not None and len(r["serie"]) == 60
    assert r["semana"] == pytest.approx(399 / 394 - 1)  # 7 dias corridos antes do último pregão = 5 pregões antes
    assert catalogo.resumo_fechamentos(pd.Series([1.0], index=idx[:1])) is None


def test_memo_serve_o_velho_e_atualiza_por_tras(monkeypatch):
    """Sessão 14: vencida a validade, devolve o valor anterior na hora e recalcula em segundo plano."""
    import threading
    import time as t

    chamadas, liberar = [], threading.Event()

    @servicos.memo_ttl(0.05, velho_max=5)
    def lento(x):
        chamadas.append(x)
        if len(chamadas) > 1:
            liberar.wait(2)           # o recálculo de fundo demora
        return len(chamadas)

    assert lento(1) == 1              # 1ª vez: espera
    t.sleep(0.1)                      # venceu
    inicio = t.time()
    assert lento(1) == 1 and t.time() - inicio < 0.5   # devolve o velho NA HORA
    assert lento(1) == 1              # não dispara um segundo recálculo
    liberar.set()
    for _ in range(50):
        if lento(1) == 2:
            break
        t.sleep(0.02)
    assert lento(1) == 2 and len(chamadas) == 2       # o fundo terminou: valor novo

    @servicos.memo_ttl(0.01, velho_max=0.02)
    def curto():
        chamadas.append("c")
        return len(chamadas)

    a = curto()
    t.sleep(0.05)                     # passou do velho_max: espera o novo
    assert curto() == a + 1
