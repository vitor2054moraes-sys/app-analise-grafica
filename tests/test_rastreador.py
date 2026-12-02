"""Rastreador (sessão 23): a linguagem de fórmulas (segura e sem olhar o futuro), quem passa agora, o estudo contra a
taxa-base, as barras de 4 h e semanais e as rotas. Sem internet."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica.analise import formula as fm, indicadores as ind, rastreador as ra
from analisegrafica.api import servicos_rastreador as sr
from analisegrafica.api.app import criar_app
from analisegrafica.dados import barras_lote as bl


def _painel(n=900, k=40, semente=3, deriva=0.0):
    rng = np.random.default_rng(semente)
    idx = pd.bdate_range("2020-01-01", periods=n)
    cols = [f"T{i}" for i in range(k)]
    c = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(deriva, 0.02, (n, k)), axis=0)), index=idx, columns=cols)
    v = pd.DataFrame(rng.uniform(1e5, 2e5, (n, k)), index=idx, columns=cols)
    return fm.Dados(c.shift(1).fillna(c), c * 1.01, c * 0.99, c, v)


# ------------------------------------------------------------------ linguagem
def test_portugues_e_grafia_das_plataformas_dao_o_mesmo():
    d = _painel()
    a = fm.avaliar(fm.compilar("ifr(14) < 30 e fechamento > mm(fechamento, 200)"), d)
    b = fm.avaliar(fm.compilar("ta.rsi(close, 14) < 30 and close > ta.sma(close, 200)"), d)
    c = fm.avaliar(fm.compilar("IFR(14) < 30 E Fechamento > Média(fechamento, 200)"), d)
    assert a.equals(b) and a.equals(c) and a.values.sum() > 0


def test_ifr_igual_ao_da_aba_rsi():
    d = _painel()
    x = fm.ifr(d.fechamento, 14)["T5"].to_numpy()
    assert np.allclose(x, ind.ifr(d.fechamento["T5"].to_numpy(), 14), equal_nan=True)


@pytest.mark.parametrize("ruim", [
    "__import__('os').system('x') > 0", "close.__class__ > 1", "open(\"arquivo\") > 1", "lambda: 1", "close > 1; 1",
    "[c for c in close] > 1", "close ** 2 > 1", "x > 1", "mm(close, 0) > 1", "mm(close, 5000) > 1", "close[-1] > 1",
    "close[n] > 1", "ifr(rsi=14) < 30", "ifr(14)", "ifr(14) < 30 e 5", "{1} > 0", "close if 1 else 2",
    "(" * 25 + "close" + ")" * 25 + " > 1", "x" * 401, "mm(close, 2 + 3) > 1", "close > mm(1, 20)",
])
def test_recusa_o_que_nao_esta_na_lista(ruim):
    with pytest.raises(fm.ErroFormula):
        fm.compilar(ruim)


def test_nada_olha_o_futuro():
    """A condição numa barra não muda quando as barras seguintes são cortadas."""
    d = _painel(n=700)
    textos = ["cruza_acima(mme(fechamento, 12), mme(fechamento, 50)) ou ifr(14) > 70",
              "volume_rel(20) > 1.5 e fechamento > maior(maxima, 60)[1]",
              "largura_bb(20, 2) <= menor(largura_bb(20, 2), 120)[1] ou estoc(14) < 20 ou macd() > macd_sinal()",
              "subindo(fechamento, 3) e atr(14) / fechamento * 100 > 1"]
    corte = 500
    curto = fm.Dados(d.abertura.iloc[:corte], d.maxima.iloc[:corte], d.minima.iloc[:corte], d.fechamento.iloc[:corte],
                     d.volume.iloc[:corte])
    for t in textos:
        f = fm.compilar(t)
        assert fm.avaliar(f, d).iloc[:corte].equals(fm.avaliar(f, curto)), t


def test_cruzamento_barra_anterior_e_volume_relativo():
    idx = pd.bdate_range("2024-01-01", periods=6)
    c = pd.DataFrame({"A": [10.0, 10, 10, 12, 13, 9]}, index=idx)
    v = pd.DataFrame({"A": [100.0, 100, 100, 100, 400, 100]}, index=idx)
    d = fm.Dados(c, c, c, c, v)
    r = fm.avaliar(fm.compilar("cruza_acima(fechamento, 11)"), d)["A"].tolist()
    assert r == [False, False, False, True, False, False]
    r = fm.avaliar(fm.compilar("cruza_abaixo(fechamento, 11)"), d)["A"].tolist()
    assert r == [False, False, False, False, False, True]
    # volume ÷ média das 3 ANTERIORES (a própria barra fica fora da média)
    r = fm.avaliar(fm.compilar("volume_rel(3) >= 4"), d)["A"].tolist()
    assert r == [False, False, False, False, True, False]
    r = fm.avaliar(fm.compilar("fechamento > fechamento[1] e fechamento[1] > fechamento[2]"), d)["A"].tolist()
    assert r == [False, False, False, False, True, False]
    # comparação com NaN (sem histórico) é falsa, inclusive "!="
    assert not fm.avaliar(fm.compilar("mm(fechamento, 5) != 3"), d)["A"].iloc[:4].any()


def test_contexto_e_valor_de_mercado():
    d = _painel(k=3)
    d.extras = {"btc": d.fechamento["T0"]}
    d.valor_mercado = pd.Series({"T0": 5e8, "T1": 2e9, "T2": 1e10})
    f = fm.compilar("valor_mercado < 1e9 e btc > 0")
    assert f.usa == {"valor_mercado", "btc"}
    r = fm.avaliar(f, d).iloc[-1]
    assert r.tolist() == [True, False, False]
    with pytest.raises(fm.ErroFormula):
        fm.avaliar(fm.compilar("spx > 1"), d)   # sem a série de contexto: erro claro, não resultado vazio


# ------------------------------------------------------------------ quem passa agora e o estudo
def test_agora_conta_barras_seguidas_e_quem_entrou():
    idx = pd.bdate_range("2024-01-01", periods=5)
    cond = pd.DataFrame({"A": [False, True, True, True, True], "B": [True, False, False, False, True],
                         "C": [True, True, True, True, False]}, index=idx)
    fech = pd.DataFrame(1.0, index=idx, columns=["A", "B", "C"])
    ag = ra.agora(cond, fech)
    assert ag.loc["A"].tolist() == [True, 4, False]
    assert ag.loc["B"].tolist() == [True, 1, True]
    assert ag.loc["C", "passa"] == False  # noqa: E712


def test_estudo_sem_sinal_diz_sem_vantagem():
    d = _painel(n=1300, k=60, semente=11)
    f = fm.compilar("ifr(14) < 35")
    e = ra.estudo(fm.avaliar(f, d), d.fechamento, "1d", f.aquecimento)
    assert e["veredito"] == "sem_vantagem" and e["n"] >= ra.N_MIN


def test_estudo_acha_sinal_plantado():
    """Controle positivo: depois de cada pico de volume o preço sobe 6% em 20 barras."""
    rng = np.random.default_rng(4)
    n, k = 1300, 40
    idx = pd.bdate_range("2019-01-01", periods=n)
    ret = rng.normal(0, 0.01, (n, k))
    vol = rng.uniform(1e5, 1.2e5, (n, k))
    for j in range(k):
        for i in rng.choice(np.arange(60, n - 30), 12, replace=False):
            vol[i, j] = 1e6
            ret[i + 1:i + 21, j] += 0.003
    c = pd.DataFrame(100 * np.exp(np.cumsum(ret, axis=0)), index=idx, columns=[f"T{i}" for i in range(k)])
    d = fm.Dados(c, c * 1.01, c * 0.99, c, pd.DataFrame(vol, index=idx, columns=c.columns))
    f = fm.compilar("volume_rel(20) > 4")
    e = ra.estudo(fm.avaliar(f, d), d.fechamento, "1d", f.aquecimento)
    assert e["veredito"] == "diferenca", e
    assert e["casos"]["subiu"] > e["base"]["subiu"] + 0.2
    assert e["n_antes_do_limite"] >= e["n"]   # o limite por semana pode cortar casos, nunca inventa


# ------------------------------------------------------------------ barras em lote
def _lote_horario(idx):
    df = pd.DataFrame({"A": np.arange(len(idx), dtype=float) + 1}, index=idx)
    return {"open": df, "high": df + 0.5, "low": df - 0.5, "close": df, "volume": df * 0 + 10}


def test_4h_de_acoes_segue_o_pregao_de_nova_york():
    idx = pd.date_range("2026-11-24 09:30", periods=7, freq="60min", tz="America/New_York")  # 9:30 … 15:30
    out = bl._quatro_horas(_lote_horario(idx), cal="eua")
    assert len(out["close"]) == 2
    assert out["close"]["A"].tolist() == [4.0, 7.0]        # 9:30–12:30 fecha na 4ª; 13:30–15:30 na 7ª
    assert out["volume"]["A"].tolist() == [40.0, 30.0]
    assert str(out["close"].index[0]) == "2026-11-24 14:30:00"   # 9:30 de NY = 14:30 UTC


def test_4h_de_cripto_em_blocos_utc_e_semana_ao_vivo_junta():
    idx = pd.date_range("2026-11-24 00:00", periods=8, freq="60min", tz="UTC")
    out = bl._quatro_horas(_lote_horario(idx), cal="cripto")
    assert out["close"]["A"].tolist() == [4.0, 8.0] and out["open"]["A"].tolist() == [1.0, 5.0]
    # linha "ao vivo" do Yahoo no meio da semana (quinta) = a mesma semana da segunda
    idx = pd.DatetimeIndex(["2026-11-16", "2026-11-23", "2026-11-26"])
    lote = {k: pd.DataFrame({"A": [1.0, 2.0, 3.0]}, index=idx) for k in bl.CAMPOS}
    s = bl._arrumar(lote, "1sem", cal="cripto")
    assert s["close"].index.strftime("%Y-%m-%d").tolist() == ["2026-11-16", "2026-11-23"]
    assert s["close"]["A"].tolist() == [1.0, 3.0] and s["open"]["A"].tolist() == [1.0, 2.0]


# ------------------------------------------------------------------ rotas
@pytest.fixture
def sem_rede(monkeypatch):
    d = _painel(n=600, k=6)
    lote = {"open": d.abertura, "high": d.maxima, "low": d.minima, "close": d.fechamento, "volume": d.volume}
    pedidos = []

    def barras(tickers, intervalo):
        pedidos.append((tuple(tickers), intervalo))
        return {k: v[[t for t in tickers if t in v.columns]] for k, v in lote.items()}
    monkeypatch.setattr(bl, "barras", barras)
    lista = pd.DataFrame({"ticker": list(d.fechamento.columns), "nome": [f"Empresa {i}" for i in range(6)],
                          "valor_mercado": [6e11, 5e11, 4e11, 3e11, 2e11, 1e11]})
    monkeypatch.setattr(sr, "_lista", lambda u: lista)
    sr._painel.limpar()
    yield pedidos
    sr._painel.limpar()


def test_rota_do_rastreador(sem_rede):
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/mercado/rastreador", params={"formula": "fechamento > 0", "universo": "acoes", "intervalo": "1d"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["total"] == 6 and j["linhas"][0]["ticker"] == "T0" and j["linhas"][0]["nome"] == "Empresa 0"
    assert j["estudos"][0]["horizonte"] == ra.HORIZONTE["1d"]
    r = c.get("/api/mercado/rastreador", params={"formula": "__import__('os')", "universo": "acoes"})
    assert r.status_code == 422 and "caractere" in r.json()["erro"]
    ajuda = c.get("/api/mercado/rastreador/ajuda").json()
    assert {p["id"] for p in ajuda["prontos"]} >= {"fundo_semanal_cripto", "volume_fora_do_normal"}
    for p in ajuda["prontos"]:   # toda fórmula pronta compila
        fm.compilar(p["formula"])
    assert TestClient(criar_app(aquecer=False)).get("/api/mercado/rastreador", params={"formula": "fechamento > 0"}).status_code == 401


def test_rastreador_na_carteira_de_outra_pessoa_nao_existe(sem_rede):
    criar_conta("cliente", email="a@example.com")
    criar_conta("cliente", email="b@example.com")
    a = logar(TestClient(criar_app(aquecer=False)), "a@example.com")
    cid = a.post("/api/carteiras", json={"nome": "Minha"}, headers=APP).json()["id"]
    a.post(f"/api/carteiras/{cid}/ativos", json={"ticker": "T1"}, headers=APP)
    r = a.get("/api/mercado/rastreador", params={"formula": "fechamento > 0", "universo": "carteira", "carteira": cid})
    assert r.status_code == 200 and [x["ticker"] for x in r.json()["linhas"]] == ["T1"]
    b = logar(TestClient(criar_app(aquecer=False)), "b@example.com")
    r = b.get("/api/mercado/rastreador", params={"formula": "fechamento > 0", "universo": "carteira", "carteira": cid})
    assert r.status_code == 404


# ------------------------------------------------------------------ rastreadores salvos e avisos
def _cliente(email):
    criar_conta("cliente", email=email)
    return logar(TestClient(criar_app(aquecer=False)), email)


def test_salvar_listar_alterar_apagar_e_dono(sem_rede):
    a = _cliente("a@example.com")
    pedido = {"nome": "IFR baixo", "formula": "ifr(14) < 30", "universo": "acoes", "intervalo": "1d"}
    assert a.post("/api/rastreadores", json=pedido).status_code == 403            # sem o cabeçalho do app (CSRF)
    r = a.post("/api/rastreadores", json=pedido, headers=APP)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["avisar"] is True and r.json()["carteira_id"] is None
    r = a.post("/api/rastreadores", json={**pedido, "formula": "close.__class__ > 1"}, headers=APP)
    assert r.status_code == 422                                                   # fórmula inválida não é salva
    assert a.put(f"/api/rastreadores/{rid}", json={"avisar": False}, headers=APP).json()["avisar"] is False
    b = _cliente("b@example.com")
    assert b.get("/api/rastreadores").json()["rastreadores"] == []
    assert b.put(f"/api/rastreadores/{rid}", json={"avisar": True}, headers=APP).status_code == 404
    assert b.delete(f"/api/rastreadores/{rid}", headers=APP).status_code == 404
    # carteira de outra pessoa não pode ser o universo
    cid = a.post("/api/carteiras", json={"nome": "Minha"}, headers=APP).json()["id"]
    r = b.post("/api/rastreadores", json={**pedido, "universo": "carteira", "carteira": cid}, headers=APP)
    assert r.status_code == 404
    r = a.post("/api/rastreadores", json={**pedido, "universo": "carteira", "carteira": cid}, headers=APP)
    assert r.status_code == 201
    # a carteira sai → o rastreador dela sai junto
    assert a.delete(f"/api/carteiras/{cid}", headers=APP).status_code in (200, 204)
    assert [x["id"] for x in a.get("/api/rastreadores").json()["rastreadores"]] == [rid]
    assert a.delete(f"/api/rastreadores/{rid}", headers=APP).status_code == 204
    assert a.get("/api/rastreadores").json()["rastreadores"] == []


def test_avaliador_avisa_so_quem_comecou_e_nao_repete(sem_rede, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from analisegrafica.acesso import rastreadores as ac_r

    a = _cliente("a@example.com")
    a.post("/api/rastreadores", json={"nome": "Sempre", "formula": "fechamento > 0", "universo": "acoes", "intervalo": "1d"},
           headers=APP)
    a.post("/api/rastreadores", json={"nome": "Começou", "formula": "fechamento > fechamento[1]", "universo": "acoes",
                                      "intervalo": "1d"}, headers=APP)
    r1 = sr.avaliar_salvos()
    assert r1["rodados"] == 2 and r1["erros"] == 0
    av = a.get("/api/rastreadores/avisos").json()
    # "fechamento > 0" vale desde sempre: ninguém COMEÇOU agora → nenhum aviso; o outro avisa quem subiu na última barra
    assert {x["nome"] for x in av["avisos"]} <= {"Começou"}
    d = _painel(n=600, k=6).fechamento
    subiram = {t for t in d.columns if d[t].iloc[-1] > d[t].iloc[-2] and not d[t].iloc[-2] > d[t].iloc[-3]}
    assert {x["ticker"] for x in av["avisos"]} == subiram and av["nao_vistos"] == len(subiram)
    # a mesma barra de novo (depois da validade): não repete
    r2 = sr.avaliar_salvos(agora=datetime.now(timezone.utc) + timedelta(hours=2))
    assert r2["rodados"] == 2 and r2["novos"] == 0
    # antes da validade: nem roda
    assert sr.avaliar_salvos()["rodados"] == 0
    assert a.post("/api/rastreadores/avisos/vistos", headers=APP).json()["marcados"] == len(subiram)
    dados = a.get("/api/conta/dados").json()
    assert {x["nome"] for x in dados["rastreadores"]["rastreadores"]} == {"Sempre", "Começou"}
    assert len(dados["rastreadores"]["avisos"]) == len(subiram)
    assert ac_r.limpar_antigos(dias=-1) == len(subiram)   # corte no futuro: todos são "antigos"


def test_lote_incompleto_nao_vai_para_o_disco(monkeypatch, tmp_path):
    from analisegrafica import cache

    monkeypatch.setattr(cache, "CACHE", tmp_path)
    monkeypatch.setattr(bl, "ESPERAS_NOVA_TENTATIVA", (0, 0))
    idx = pd.bdate_range("2024-01-01", periods=5)
    pedidos = []

    def baixar(tickers, intervalo):   # o Yahoo recusa sempre os mesmos 10 de 40
        pedidos.append(list(tickers))
        ok = [t for t in tickers if int(t[1:]) >= 10]
        df = pd.DataFrame({t: np.arange(5.0) + 1 for t in ok}, index=idx)
        return {k: df.copy() for k in bl.CAMPOS}
    monkeypatch.setattr(bl, "_baixar", baixar)
    tickers = [f"T{i}" for i in range(40)]
    lote = bl.barras(tickers, "1d")
    assert lote["close"].shape[1] == 30 and len(pedidos) == 3          # 1 lote + 2 novas tentativas só dos 10
    assert pedidos[1] == [f"T{i}" for i in range(10)]
    assert cache.ler(bl._chave(tickers, "1d")) is None                 # incompleto: serviu, mas não gravou
    tickers2 = [f"T{i}" for i in range(10, 40)] + ["T5"]                # só 1 sem preço (≤ 2): conta como completo
    bl.barras(tickers2, "1d")
    assert cache.ler(bl._chave(tickers2, "1d")) is not None
