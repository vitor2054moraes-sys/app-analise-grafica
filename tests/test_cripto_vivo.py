"""Cripto ao vivo (sessão 13): livro em faixas, paredes, retirada, vácuos, RSI em 4 tempos, toque real. Sem internet."""
import math

import numpy as np
import pandas as pd
import pytest

from analisegrafica import config_cripto as cfg
from analisegrafica.analise import cripto_vivo as cv
from analisegrafica.analise.rsi import rsi


def test_passo_bonito():
    assert cv.passo_bonito(60_000) == 200 and cv.passo_bonito(1_750) == 5
    assert cv.passo_bonito(2.0) == 0.005 and cv.passo_bonito(0.9) == 0.0025


def _livro_sintetico():
    fino = [(round(99.9 - 0.1 * k, 1), 1.0) for k in range(20)]           # 99,9 … 98,0 (agrupado de 0,1)
    largo = [(float(p), 1000.0 / p) for p in range(99, 79, -1)]           # 99 … 80, US$ 1.000 cada (agrupado de 1)
    return {"fino": {"bids": fino, "asks": [], "agrupamento": 0.1}, "largo": {"bids": largo, "asks": [], "agrupamento": 1.0}}


def test_faixas_nao_contam_duas_vezes_e_espalham_o_agregado():
    lv = _livro_sintetico()
    fx = cv.faixas(lv, 100.0, 0.5, alcance=0.06)
    soma_fino = sum(p * q for p, q in lv["fino"]["bids"])
    # os níveis largos 99 e 98 cobrem só o que o fino já contou; 97, 96, 95 e 94 entram inteiros (94 é o limite)
    assert sum(f["compra_usd"] for f in fx) == pytest.approx(soma_fino + 4 * 1000)
    f97 = next(f for f in fx if f["min"] == 97.0)
    assert f97["compra_usd"] == pytest.approx(500) and f97["agregado"]
    assert all(f["lido_compra"] for f in fx if f["max"] <= 100) and not any(f["lido_venda"] for f in fx)


def test_vacuo_so_dentro_do_que_foi_lido():
    fx = []
    for k in range(20):
        lo = 90 + k * 0.5
        usd = 0.0 if k in (5, 6, 7) else 1000.0
        fx.append({"min": lo, "max": lo + 0.5, "compra_usd": usd, "venda_usd": 0.0, "lido_compra": k >= 3, "lido_venda": False})
    fx[0]["compra_usd"] = fx[1]["compra_usd"] = fx[2]["compra_usd"] = 0.0   # fora da leitura: "sem leitura", não vácuo
    v = cv.vacuos(fx, 100.0)
    assert [(x["lado"], x["min"], x["max"]) for x in v] == [("compra", 92.5, 94.0)]


def test_firmeza():
    agora = 1_000_000_000
    fotos = [agora - 12_000 * k for k in range(26)]                        # 5 min, uma foto a cada 12 s
    firme = cv.firmeza([(t, 100.0 if k % 10 else 10.0) for k, t in enumerate(fotos)], 100.0, agora)
    assert firme["estado"] == "firme" and firme["presenca"] >= 0.8
    assert cv.firmeza([(t, 100.0 if k % 2 else 0.0) for k, t in enumerate(fotos)], 100.0, agora)["estado"] == "instável"
    assert cv.firmeza([(t, 100.0) for t in fotos[:8]], 100.0, agora)["estado"] == "medindo"


def test_retirada_so_quando_o_preco_nao_chegou_la():
    antes = {("compra", 99.0): 1_000_000.0, ("compra", 98.0): 400_000.0, ("venda", 101.0): 900_000.0}
    agora = {("compra", 99.0): 100_000.0, ("compra", 98.0): 390_000.0, ("venda", 101.0): 880_000.0}
    c = cv.candidatas_retirada(antes, agora, 0.5)
    assert [(x["lado"], x["faixa_min"]) for x in c] == [("compra", 99.0)]
    assert cv.classificar_retirada(c[0], minima=99.8, maxima=100.4) == "retirada"               # nem encostou
    assert cv.classificar_retirada(c[0], minima=99.2, maxima=100.4) == "consumida_ou_retirada"   # passou por lá


def test_rsi_ao_vivo_igual_ao_do_app_e_semana_de_segunda():
    rng = np.random.default_rng(5)
    c = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400))), index=pd.date_range("2025-01-01", periods=400, freq="D"))
    r = cv.RsiAoVivo(c)
    assert r.em(c.iloc[-1]) == pytest.approx(rsi(c).iloc[-1]) and r.anterior == pytest.approx(rsi(c).iloc[-2])
    assert r.em(c.iloc[-1] * 0.9) < r.em(c.iloc[-1]) < r.em(c.iloc[-1] * 1.1)
    d = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0})
    assert (cv.semanal(d).index.dayofweek == 0).all()


def test_toque_real_cresce_com_o_horizonte_e_volatilidade_nao_olha_o_futuro():
    rng = np.random.default_rng(11)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 3000)))
    v = pd.DataFrame({"open": c, "high": c * 1.002, "low": c * 0.998, "close": c})
    t4, t24 = cv.Toque(v, 4), cv.Toque(v, 24)
    perto, longe = t24.chance(100, 97), t24.chance(100, 90)
    assert 0 < longe["frequencia"] < perto["frequencia"] < 1 and t4.chance(100, 97)["frequencia"] < perto["frequencia"]
    assert perto["modelo"] is not None and abs(perto["frequencia"] - perto["modelo"]) < 0.25
    v2 = v.copy()
    v2.iloc[2000:, :] *= 1.5                                              # muda só o futuro
    assert np.allclose(cv.Toque(v2, 4).vol[:2000], t4.vol[:2000], equal_nan=True)


# ------------------------------------------------------------------ serviço e rotas com dados falsos
@pytest.fixture
def falsos(tmp_path, monkeypatch):
    from analisegrafica.api import servicos_cripto as sc
    from analisegrafica.dados import base_mercado, hyperliquid, liquidacoes_okx

    monkeypatch.setattr(base_mercado, "CAMINHO", tmp_path / "mercado.db")
    estado = {"apoio": 5_000.0, "hora": 1_800_000_000_000}

    def contextos():
        return {m: {"mark": 100.0, "meio": 100.0, "ontem": 98.0, "oi_moedas": 10.0, "oi_usd": 1000.0, "funding_h": 1e-5,
                    "volume_24h": 1e6, "alavancagem_max": 40} for m in cfg.MOEDAS}

    def livro(moeda, passo, preco):
        estado["hora"] += 12_000
        bids = [(99.6, estado["apoio"] / 99.6)] + [(round(99.5 - 0.1 * k, 1), 10.0) for k in range(19)]
        asks = [(round(100.1 + 0.1 * k, 1), 10.0) for k in range(20)]
        return {"moeda": moeda, "hora": estado["hora"], "fino": {"bids": bids, "asks": asks, "agrupamento": 0.1},
                "largo": {"bids": [], "asks": [], "agrupamento": 1.0}}

    rng = np.random.default_rng(2)

    def velas(moeda, tempo, n=5000, fim_ms=None):
        if tempo == "1m":   # o preço ficou longe do apoio no intervalo
            idx = pd.date_range(pd.to_datetime(estado["hora"] - 300_000, unit="ms"), periods=6, freq="min")
            return pd.DataFrame({"open": 100.0, "high": 100.3, "low": 99.95, "close": 100.0, "volume": 1.0}, index=idx)
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.005, 600)))
        c = c / c[-1] * 100
        idx = pd.date_range("2024-01-01", periods=600, freq={"15m": "15min", "1h": "h", "4h": "4h", "1d": "D"}[tempo])
        return pd.DataFrame({"open": c, "high": c * 1.003, "low": c * 0.997, "close": c, "volume": 1.0}, index=idx)

    monkeypatch.setattr(hyperliquid, "contextos", contextos)
    monkeypatch.setattr(hyperliquid, "livro", livro)
    monkeypatch.setattr(hyperliquid, "velas", velas)
    monkeypatch.setattr(liquidacoes_okx, "recentes", lambda moeda, paginas=1: [
        {"ts": estado["hora"], "lado": "long", "preco": 99.7, "moedas": 2.0, "usd": 199.4}])
    for f in (sc._contextos, sc._velas, sc._diario):
        f.limpar()
    sc._VELAS.clear()
    sc.COLETOR.ultima.clear()
    sc.COLETOR.liq_lida.clear()
    yield sc, estado
    sc._VELAS.clear()
    for f in (sc._contextos, sc._velas, sc._diario):
        f.limpar()
    sc.COLETOR.ultima.clear()
    sc.COLETOR.liq_lida.clear()


def test_painel_e_apoio_retirado(falsos, monkeypatch):
    sc, estado = falsos
    monkeypatch.setattr(cfg, "RETIRADA_MIN_USD", 1_000)
    estado["apoio"] = 50_000.0
    p = sc.painel("btc")
    assert p["moeda"] == "BTC" and [r["tempo"] for r in p["rsi"]] == list(cfg.RSI_TEMPOS)
    assert p["passo"] == 0.25 and p["paredes"]["apoio"][0]["min"] == 99.5 and 0 < p["paredes"]["apoio"][0]["fracao_lado"] <= 1 and p["liquidacoes"]["long_24h"] == pytest.approx(199.4)
    f = p["faixas"][0]
    assert set(f["toque"]) == {"1", "4", "24", "168"} and set(f["rsi_projetado"]) == set(cfg.RSI_TEMPOS)
    # o apoio some sem o preço chegar lá (mínima 99,95 > topo da faixa) → evento "apoio_retirado"
    estado["apoio"] = 1_000.0
    sc.COLETOR.foto("BTC", sc._contextos()["BTC"])
    ev = sc.eventos(0)
    assert [e["tipo"] for e in ev["alertas"]] == ["apoio_retirado"] and ev["alertas"][0]["moeda"] == "BTC"
    with pytest.raises(ValueError):
        sc.painel("DOGE")
    cards = sc.lista()["moedas"]
    assert len(cards) == len(cfg.MOEDAS) and next(c for c in cards if c["moeda"] == "BTC")["alerta"] is True


def test_rotas_cripto_vivo(falsos, cli_cliente):
    assert cli_cliente.get("/api/mercado/cripto-vivo/DOGE").status_code == 422
    assert cli_cliente.get("/api/mercado/cripto-vivo/eventos?desde=0").status_code == 200
    assert cli_cliente.get("/api/mercado/cripto-vivo/BTC").json()["principio"] == "mede e conta, não prevê direção"


def test_velas_incrementais_so_baixam_a_ponta(monkeypatch):
    from analisegrafica.api import servicos_cripto as sc
    from analisegrafica.dados import hyperliquid

    idx = pd.date_range("2026-01-01", periods=200, freq="15min")
    base = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(200.0), "volume": 1.0}, index=idx)
    pedidos = []

    def velas(moeda, tempo, n=5000, fim_ms=None):
        pedidos.append(n)
        if n >= 5000:
            return base.iloc[:190]
        return base.iloc[180:200]          # as últimas: 10 que já tinha (a de 189 refeita) + 10 novas

    monkeypatch.setattr(hyperliquid, "velas", velas)
    sc._VELAS.clear()
    assert len(sc._velas_incremental("BTC", "15m")) == 190
    v = sc._velas_incremental("BTC", "15m")
    assert pedidos == [5000, 30] and len(v) == 200 and v.index.is_unique and v["close"].iloc[-1] == 199
    sc._VELAS.clear()


# ------------------------------------------------------------------ sessão 15: canal ao vivo (WebSocket) — sem rede
def _livro_ws(moeda, grade, topo, hora):
    bids = [{"px": str(topo - grade * k), "sz": "1.0", "n": 1} for k in range(20)]
    asks = [{"px": str(topo + grade * (k + 1)), "sz": "1.0", "n": 1} for k in range(20)]
    return {"channel": "l2Book", "data": {"coin": moeda, "time": hora, "levels": [bids, asks], "spread": "0"}}


def _negocio(ms, lado, preco, qtd):
    return {"coin": "BTC", "side": lado, "px": str(preco), "sz": str(qtd), "time": ms, "tid": ms, "hash": "0xh",
            "users": ["0xcomprador", "0xvendedor"]}


def test_canal_separa_livro_fino_e_largo_e_entrega_no_formato_da_consulta():
    from analisegrafica.dados import hyperliquid_ws as ws

    c = ws.Canal()
    c.assinado["BTC"] = (4, 3)
    c.tratar(_livro_ws("BTC", 10.0, 57790.0, 1_000), agora=100.0)        # grade de US$ 10: o fino
    assert c.livro("BTC", 4, 3, agora=101.0) is None                     # o largo ainda não chegou
    c.tratar(_livro_ws("BTC", 100.0, 57700.0, 1_500), agora=100.5)       # grade de US$ 100: o largo
    lv = c.livro("BTC", 4, 3, agora=101.0)
    assert lv["fonte"] == "canal" and lv["hora"] == 1_500
    assert lv["fino"]["agrupamento"] == 10 and lv["largo"]["agrupamento"] == 100
    assert lv["fino"]["bids"][1] == (57780.0, 1.0) and lv["largo"]["bids"][1] == (57600.0, 1.0)
    assert c.livro("BTC", 4, 3, agora=100.0 + ws.LIVRO_MAX_IDADE_S + 1) is None   # velho: o coletor usa a consulta
    assert c.livro("BTC", 5, 4, agora=101.0) is None and c.livro("ETH", 4, 3, agora=101.0) is None


def test_canal_negocios_so_com_cobertura_e_sem_carteiras():
    from analisegrafica.dados import hyperliquid_ws as ws

    c = ws.Canal()
    c.tratar({"channel": "trades", "data": [_negocio(1_000, "A", 100, 1)]})
    assert c.negocios_entre("BTC", 0, 5_000) is None                     # sem assinatura confirmada: pode faltar negócio
    c.tratar({"channel": "subscriptionResponse",
              "data": {"method": "subscribe", "subscription": {"type": "trades", "coin": "BTC"}}})
    c.tratar({"channel": "trades", "data": [_negocio(2_000, "A", 99.9, 2), _negocio(3_000, "B", 100.1, 1)]})
    assert c.negocios_entre("BTC", 2_500, 5_000) is None                 # a 1ª mensagem pode ser parcial: cobre de 3.000 em diante
    c.tratar({"channel": "trades", "data": [_negocio(4_000, "A", 99.8, 3)]})
    assert c.negocios_entre("BTC", 3_000, 5_000) == [(4_000, 99.8, 3.0, "A")]
    assert all(len(n) == 4 for n in c.negocios["BTC"])                   # só hora, preço, qtd e lado: sem carteiras
    c._ao_cair()
    assert c.negocios_entre("BTC", 3_000, 5_000) is None                 # caiu: a cobertura recomeça do zero


def test_canal_assina_so_o_que_a_tela_pede_e_cancela_o_que_sobrou():
    import asyncio
    import json

    from analisegrafica.dados import hyperliquid_ws as ws

    class Conexao:
        def __init__(self):
            self.enviados = []

        async def send(self, m):
            self.enviados.append(json.loads(m))

    c, w = ws.Canal(), Conexao()
    resumo = lambda: [(m["method"], m["subscription"]["type"], m["subscription"]["coin"],  # noqa: E731
                       m["subscription"].get("nSigFigs")) for m in w.enviados]
    c.querer({"BTC": (4, 3), "ZEC": (2, 2)})
    asyncio.run(c._sincronizar(w))
    assert resumo() == [("subscribe", "l2Book", "BTC", 4), ("subscribe", "l2Book", "BTC", 3), ("subscribe", "trades", "BTC", None),
                        ("subscribe", "l2Book", "ZEC", 2), ("subscribe", "trades", "ZEC", None)]   # agrupamento único: 1 livro
    w.enviados.clear()
    asyncio.run(c._sincronizar(w))
    assert w.enviados == []                                              # nada mudou: nada enviado
    c.querer({"BTC": (5, 4)})                                            # ZEC fechada; o preço do BTC mudou de casa
    asyncio.run(c._sincronizar(w))
    assert [m["method"] for m in w.enviados].count("unsubscribe") == 5 and c.assinado == {"BTC": (5, 4)}
    assert resumo()[-3:] == [("subscribe", "l2Book", "BTC", 5), ("subscribe", "l2Book", "BTC", 4), ("subscribe", "trades", "BTC", None)]


def test_retirada_pelos_negocios_contra_a_parede():
    c = {"lado": "compra", "faixa_min": 99.0, "faixa_max": 99.5, "usd_antes": 1_000_000.0, "usd_depois": 100_000.0}
    vende = lambda usd, preco=99.2: (1, preco, usd / preco, "A")  # noqa: E731 — vendeu a mercado (consome compra)
    assert cv.classificar_por_negocios(c, [])["tipo"] == "retirada"
    assert cv.classificar_por_negocios(c, [vende(100_000)])["tipo"] == "retirada"                 # 11% da queda
    assert cv.classificar_por_negocios(c, [vende(850_000)])["tipo"] == "consumida"                # 94%
    assert cv.classificar_por_negocios(c, [vende(500_000)])["tipo"] == "consumida_ou_retirada"
    # compra a mercado, ou venda FORA da faixa, não gasta uma parede de compra
    r = cv.classificar_por_negocios(c, [(1, 99.2, 9_000.0, "B"), vende(850_000, preco=98.0)])
    assert r["tipo"] == "retirada" and r["negociado_usd"] == 0 and r["queda_usd"] == pytest.approx(900_000)
    v = {**c, "lado": "venda", "faixa_min": 101.0, "faixa_max": 101.5}
    assert cv.classificar_por_negocios(v, [(1, 101.2, 850_000 / 101.2, "B")])["tipo"] == "consumida"


def test_coletor_usa_o_canal_e_marca_parede_consumida(falsos, monkeypatch):
    from analisegrafica.dados import hyperliquid

    sc, estado = falsos
    monkeypatch.setattr(cfg, "RETIRADA_MIN_USD", 1_000)
    falso = hyperliquid.livro
    monkeypatch.setattr(sc.COLETOR.canal, "livro", lambda m, kf, kl: {**falso(m, 0.25, 100.0), "fonte": "canal"})

    def sem_consulta(*a, **k):
        raise AssertionError("com o canal ao vivo, o livro não é pedido por consulta")

    monkeypatch.setattr(hyperliquid, "livro", sem_consulta)
    estado["apoio"] = 50_000.0
    p = sc.painel("btc")
    assert p["coleta"]["livro"] == "canal" and p["coleta"]["canal"]["conectado"] is False
    # o apoio cai e os negócios do canal (vendas a mercado DENTRO da faixa) explicam a queda → "parede consumida"
    monkeypatch.setattr(sc.COLETOR.canal, "negocios_entre", lambda m, de, ate: [(ate - 1_000, 99.6, 48_500 / 99.6, "A")])
    estado["apoio"] = 1_000.0
    sc.COLETOR.foto("BTC", sc._contextos()["BTC"])
    ev = sc.eventos(0)
    assert [e["tipo"] for e in ev["eventos"]] == ["parede_consumida"] and ev["alertas"] == []   # consumida não é alerta
    assert "negócios ao vivo" in ev["eventos"][0]["detalhe"] and "US$ 48,5 mil" in ev["eventos"][0]["detalhe"]


def test_retirada_so_em_faixa_medida_nas_duas_fotos(tmp_path, monkeypatch):
    """Faixa que vira ESTIMATIVA do livro largo ("agregado") na foto seguinte não é comparada com a medida de antes:
    a estimativa muda quando a cobertura do livro fino anda, sem nada acontecer no mercado."""
    from analisegrafica.coletor_cripto import Coletor
    from analisegrafica.dados import base_mercado

    monkeypatch.setattr(base_mercado, "CAMINHO", tmp_path / "mercado.db")
    monkeypatch.setattr(cfg, "RETIRADA_MIN_USD", 1_000)
    asks = [(round(100.1 + 0.1 * k, 1), 10.0) for k in range(20)]
    fotos = iter([
        {"fino": {"bids": [(99.6, 50_000 / 99.6)] + [(round(99.5 - 0.1 * k, 1), 10.0) for k in range(19)], "asks": asks,
                  "agrupamento": 0.1}, "largo": {"bids": [], "asks": [], "agrupamento": 1.0}},
        # o livro fino só chega a 99,8; o largo (99,0 cobre [99, 100)) estima o resto, espalhado: a faixa 99,5 vira "agregado"
        {"fino": {"bids": [(99.9, 10.0), (99.8, 10.0)], "asks": asks, "agrupamento": 0.1},
         "largo": {"bids": [(99.0, 30.0)], "asks": [], "agrupamento": 1.0}},
    ])
    hora = {"t": 1_800_000_000_000}

    def livro(m, kf, kl):
        hora["t"] += 12_000
        return {"moeda": m, "hora": hora["t"], "fonte": "canal", **next(fotos)}

    c = Coletor()
    monkeypatch.setattr(c.canal, "livro", livro)
    monkeypatch.setattr(c.canal, "negocios_entre", lambda m, de, ate: [])   # nenhum negócio: seria "retirada"
    c.foto("BTC", {"meio": 100.0})
    u = c.foto("BTC", {"meio": 100.0})
    assert ("compra", 99.5) in u["mapa"] and ("compra", 99.5) not in u["mapa_medido"]   # existe, mas é estimativa
    assert base_mercado.eventos(["BTC"], 0) == []
