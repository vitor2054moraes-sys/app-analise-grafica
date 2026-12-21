"""Sessão 17: regiões de liquidez pelo volume negociado em cada faixa de preço ("faça a 1").
Sem internet: barras sintéticas; cotações e histórico trocados."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica.acesso import alertas as ac
from analisegrafica.acesso import banco
from analisegrafica.analise import regioes_liquidez as rl
from analisegrafica.api import servicos as s
from analisegrafica.api import servicos_liquidez as sl
from analisegrafica.api import servicos_alertas as sa
from analisegrafica.api.app import criar_app


def _degraus(fim="2026-11-24", ruido=0.0, seed=0):
    """60 pregões entre 99 e 101, 10 subindo depressa até 120 e 60 entre 119 e 121 — duas regiões e um vazio."""
    rng = np.random.default_rng(seed)
    meio = np.r_[np.full(60, 100.0), np.linspace(102, 118, 10), np.full(60, 120.0)]
    meio = meio * (1 + rng.normal(0, ruido, len(meio)))
    amp = np.r_[np.full(60, 1.0), np.full(10, 1.0), np.full(60, 1.0)]
    idx = pd.bdate_range(end=fim, periods=len(meio))
    return pd.DataFrame({"open": meio, "high": meio + amp, "low": meio - amp, "close": meio,
                         "volume": np.full(len(meio), 1e6)}, index=idx)


def _passeio(n=1500, seed=5):
    rng = np.random.default_rng(seed)
    c = 50 * np.exp(np.cumsum(rng.normal(0.0002, 0.015, n)))
    o = c * np.exp(rng.normal(0, 0.004, n))
    h = np.maximum(c, o) * (1 + np.abs(rng.normal(0, 0.006, n)))
    lo = np.minimum(c, o) * (1 - np.abs(rng.normal(0, 0.006, n)))
    return pd.DataFrame({"open": o, "high": h, "low": lo, "close": c, "volume": rng.lognormal(17, 0.4, n)},
                        index=pd.bdate_range("2018-01-02", periods=n))


# ------------------------------------------------------------------ puro
def test_acha_as_duas_regioes_e_o_vazio_entre_elas():
    r = rl.regioes_de(_degraus())
    regs = [z for z in r["zonas"] if z["tipo"] == "regiao"]
    vazios = [z for z in r["zonas"] if z["tipo"] == "vazio"]
    assert len(regs) == 2 and len(vazios) == 1
    cima, baixo = regs                                       # ordenadas do preço mais alto para o mais baixo
    assert cima["de"] <= 120 <= cima["ate"] and baixo["de"] <= 100 <= baixo["ate"]
    assert cima["volume_pct"] > 0.35 and baixo["volume_pct"] > 0.35
    assert baixo["ate"] < vazios[0]["de"] < vazios[0]["ate"] < cima["de"]
    assert vazios[0]["volume_pct"] < 0.10 and vazios[0]["forca"] < rl.VAZIO_FRACAO           # 10 de 130 pregões, espalhados
    assert cima["lado"] == "dentro" and baixo["lado"] == "acima" and baixo["distancia"] == pytest.approx(120 / baixo["ate"] - 1)


def test_como_o_preco_chegou_a_regiao():
    z = {"de": 100.0, "ate": 110.0}
    assert rl.chegada(z, anterior=115, preco=108, minima=107, maxima=115) == "entrou_de_cima"
    assert rl.chegada(z, anterior=115, preco=98, minima=97, maxima=115) == "atravessou_para_baixo"
    assert rl.chegada(z, anterior=95, preco=101, minima=94, maxima=102) == "entrou_de_baixo"
    assert rl.chegada(z, anterior=95, preco=112, minima=111, maxima=113) == "atravessou_para_cima"  # salto: a faixa não mostra
    assert rl.chegada(z, anterior=115, preco=111, minima=110.5, maxima=115, margem_pct=1) == "perto_de_cima"
    assert rl.chegada(z, anterior=95, preco=98, minima=94, maxima=99.5, margem_pct=1) == "perto_de_baixo"
    assert rl.chegada(z, anterior=115, preco=111, minima=110.5, maxima=115) is None                  # sem margem: não chegou
    assert rl.chegada(z, anterior=105, preco=99, minima=98, maxima=106) is None                      # já estava dentro
    zonas = [{"tipo": "regiao", "de": 100.0, "ate": 110.0}, {"tipo": "vazio", "de": 111.0, "ate": 114.0},
             {"tipo": "regiao", "de": 80.0, "ate": 90.0}]
    z, como = rl.primeira_chegada(zonas, anterior=116, preco=85, minima=84, maxima=116)               # passou por tudo
    assert (z["de"], como) == (100.0, "atravessou_para_baixo")                                        # a mais perto; vazio não conta


def test_desfecho_pela_barreira_dupla_de_atr():
    c = np.array([100.0, 101.0, 102.0, 99.0, 97.0])
    assert rl._desfechos(c, 0, np.array([100.0]), np.array([1.0]), 1.5, 4)[0] == 1.0     # vindo de cima: voltou 1,5 acima
    assert rl._desfechos(c, 0, np.array([103.0]), np.array([1.0]), 1.5, 4)[0] == 0.0     # vindo de cima: fechou 1,5 abaixo
    assert np.isnan(rl._desfechos(c, 0, np.array([100.0]), np.array([1.0]), 5.0, 4)[0])  # nenhuma barreira: indefinido
    assert np.isnan(rl._desfechos(c, 3, np.array([100.0]), np.array([1.0]), 1.5, 4)[0])  # o histórico acaba antes


def test_estudo_compara_com_um_nivel_qualquer_e_corrige():
    e = rl.estudo(_passeio(), 63)
    assert [(t["tipo"], t["direcao"]) for t in e["testes"]] == list(rl.TESTES)
    for d in ("de_cima", "de_baixo"):
        assert 0.2 < e["base"][d]["p_reagiu"] < 0.8 and e["base"][d]["n"] > 1000
    for t in e["testes"]:
        assert t["veredito"] in ("vantagem", "sem_vantagem", "poucos") and t["motivo"]
        if t["n"]:
            assert t["q"] >= t["p_valor"] - 1e-12                                        # a correção só aumenta
    regiao = e["testes"][0]
    assert regiao["n"] >= rl.MIN_EVENTOS and regiao["veredito"] == "sem_vantagem"         # passeio aleatório: sem vantagem
    assert "nível qualquer" in e["observacao"]


def test_regioes_do_alerta_nao_usam_o_pregao_de_hoje():
    d = _degraus(fim="2026-11-25")
    q = {"data": "2026-11-25", "preco": 112.0, "anterior": 120.0, "minima": 111.0, "maxima": 120.0}
    base = sa._medir_regiao(d, q, 6, 0.0, False)
    mexido = d.copy()
    mexido.iloc[-1] = [50.0, 200.0, 40.0, 60.0, 9e12]                                    # o dia de hoje, absurdo
    assert sa._medir_regiao(mexido, q, 6, 0.0, False) == base
    assert base["faixa"] and base["lado"] in ("acima", "abaixo", "dentro")


def test_janelas_do_alerta_sao_as_da_analise():
    assert ac.JANELAS_REGIAO == rl.JANELAS
    assert rl.n_barras(6, False) == 126 and rl.n_barras(12, True) == 365
    with pytest.raises(ValueError):
        rl.n_barras(5, False)


# ------------------------------------------------------------------ API
@pytest.fixture
def diario_fixo(monkeypatch):
    d = _passeio(900)
    monkeypatch.setattr(s, "_diario", lambda t: d)
    monkeypatch.setattr(s, "ativo", lambda texto: s.classificar(texto.upper(), "EQUITY"))
    sl.regioes_liquidez.limpar()
    sl.regioes_estudo.limpar()
    yield d
    sl.regioes_liquidez.limpar()
    sl.regioes_estudo.limpar()


def test_rotas_das_regioes_e_do_estudo(diario_fixo):
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/ativos/TESTE/regioes", params={"meses": 3})
    assert r.status_code == 200
    j = r.json()
    assert j["janela_barras"] == 63 and len(j["perfil"]) == rl.N_FAIXAS and len(j["bordas"]) == rl.N_FAIXAS + 1
    assert j["zonas"] and all(z["tipo"] in ("regiao", "vazio") for z in j["zonas"]) and "não diz o que fazer" in j["nota"]
    assert j["fim"] == diario_fixo.index[-1].strftime("%Y-%m-%d") or j["fim"] == diario_fixo.index[-2].strftime("%Y-%m-%d")
    assert c.get("/api/ativos/TESTE/regioes", params={"meses": 5}).status_code == 422
    e = c.get("/api/ativos/TESTE/regioes/estudo", params={"meses": 3}).json()
    assert len(e["testes"]) == 4 and e["janela_barras"] == 63 and e["inicio"] and e["fim"]
    assert TestClient(criar_app(aquecer=False)).get("/api/ativos/TESTE/regioes").status_code == 401   # sem login


# ------------------------------------------------------------------ alerta de região na carteira
@pytest.fixture
def carteira_regiao(monkeypatch):
    uid = criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    cid = c.post("/api/carteiras", json={"nome": "Regiões"}, headers=APP).json()["id"]
    c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": "NVDA"}, headers=APP)
    d = _degraus(fim="2026-11-24")
    # hoje: veio de 120 (região de cima) e caiu até 100,5 — entrou na região de baixo por cima, atravessando o vazio
    cot = {"NVDA": {"data": "2026-11-25", "preco": 101.0, "anterior": 120.0, "minima": 100.5, "maxima": 120.2}}
    monkeypatch.setattr(sa, "_cotacoes", lambda ts: {t: cot[t] for t in ts if t in cot})
    monkeypatch.setattr(sa, "_barras_diarias", lambda t: d)
    sa._mercado.limpar()
    yield c, uid, cid
    sa._mercado.limpar()


def test_alerta_de_regiao_cria_avisa_e_exporta(carteira_regiao):
    c, uid, cid = carteira_regiao
    assert c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [5], "tipo": "regiao"}, headers=APP).status_code == 422
    r = c.post(f"/api/carteiras/{cid}/alertas", json={"periodos": [6], "tipo": "regiao"}, headers=APP)
    assert r.status_code == 201 and r.json()["criadas"] == 1
    sit = c.get(f"/api/carteiras/{cid}/alertas").json()
    m = sit["ativos"][0]["medias"][0]
    assert m["tipo"] == "regiao" and m["periodo"] == 6 and m["hoje"] == "entrou_de_cima"
    assert m["faixa_hoje"][0] <= 100.5 <= m["faixa_hoje"][1] and m["nivel_hoje"] == m["faixa_hoje"][1]
    assert sit["limites"]["janelas_regiao"] == [3, 6, 12]
    assert sa.avaliar_uma_vez()["novos"] == 1
    sa._mercado.limpar()
    assert sa.avaliar_uma_vez()["novos"] == 0                                         # um aviso por dia
    aviso = c.get("/api/alertas/disparos").json()["disparos"][0]
    assert aviso["tipo"] == "regiao" and aviso["como"] == "entrou_de_cima" and aviso["faixa_de"] < aviso["faixa_ate"]
    assert aviso["media"] == aviso["faixa_ate"]
    exportado = c.get("/api/conta/dados").json()["alertas_de_media"]
    assert exportado["regras"][0]["janela_meses"] == 6 and "media_dias" not in exportado["regras"][0]
    assert exportado["avisos"][0]["faixa"] == [aviso["faixa_de"], aviso["faixa_ate"]]


def test_banco_da_sessao_16_ganha_as_colunas_da_faixa(tmp_path, monkeypatch):
    import sqlite3
    caminho = tmp_path / "velho.db"
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE alertas_disparos (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id TEXT NOT NULL, "
                "alerta_id TEXT, carteira_id TEXT, ticker TEXT NOT NULL, dia TEXT NOT NULL, ts INTEGER NOT NULL, "
                "periodo INTEGER NOT NULL, tipo TEXT NOT NULL, media REAL NOT NULL, preco REAL NOT NULL, "
                "como TEXT NOT NULL, visto INTEGER NOT NULL DEFAULT 0, UNIQUE (usuario_id, ticker, periodo, tipo, dia))")
    con.execute("INSERT INTO alertas_disparos (usuario_id, ticker, dia, ts, periodo, tipo, media, preco, como) "
                "VALUES ('u', 'TLT', '2026-11-25', 1, 200, 'simples', 82.59, 82.6, 'tocou_de_baixo')")
    con.commit()
    con.close()
    monkeypatch.setattr(banco, "CAMINHO", caminho)
    with banco.conexao() as k:
        colunas = {r[1] for r in k.execute("PRAGMA table_info(alertas_disparos)")}
        linha = k.execute("SELECT media, faixa_de FROM alertas_disparos").fetchone()
    assert {"faixa_de", "faixa_ate"} <= colunas and linha["media"] == 82.59 and linha["faixa_de"] is None
    with banco.conexao():                                                             # segunda vez: nada a fazer
        pass


# ------------------------------------------------------------------ histórico diário gravado com o pregão aberto
def test_diario_gravado_antes_do_fechamento_vence_no_fechamento():
    from analisegrafica.dados import precos
    ny = lambda s: pd.Timestamp(s, tz="America/New_York")                                   # noqa: E731
    # quarta 25/11/2026
    assert precos.ultimo_fechamento("NVDA", ny("2026-11-25 15:00")) == ny("2026-11-24 16:10")
    assert precos.ultimo_fechamento("NVDA", ny("2026-11-25 17:00")) == ny("2026-11-25 16:10")
    assert precos.ultimo_fechamento("NVDA", ny("2026-11-30 10:00")) == ny("2026-11-27 16:10")  # segunda → sexta
    assert precos.ultimo_fechamento("BTC-USD", ny("2026-11-25 21:30")) == pd.Timestamp("2026-11-26", tz="UTC")
    agora = ny("2026-11-25 17:10")                                                          # 1 h depois do fechamento
    assert precos.validade_diario("NVDA", 3.0, agora) == pytest.approx(1.0)                 # gravado 14h10: vence já
    assert precos.validade_diario("NVDA", 0.5, agora) == precos.VALIDADE_DIARIO_H           # gravado depois: 4 h
    assert precos.validade_diario("NVDA", None, agora) == precos.VALIDADE_DIARIO_H
    assert precos.validade_diario("NVDA", 3.0, ny("2026-11-25 15:00")) == precos.VALIDADE_DIARIO_H  # pregão aberto
