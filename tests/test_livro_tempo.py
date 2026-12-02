"""Livro no tempo e regiões do livro (sessão 18): blocos de 5 min, mapa preço × tempo, regiões persistentes. Sem internet."""
import math

import pytest

from conftest import APP
from analisegrafica import config_cripto as cfg
from analisegrafica.analise import livro_tempo as lt
from analisegrafica.coletor_cripto import Coletor
from analisegrafica.dados import base_mercado

BLOCO = cfg.LIVRO_TEMPO_S * 1000
T0 = 1_780_000_000_000 - 1_780_000_000_000 % BLOCO


def _livro(n_blocos=48, parede=(97.0, 0.8), passageira=(103.0, 0.2), preco=100.0, passo=0.5):
    """Livro sintético: grosso perto do preço (cai com a distância), uma parede de compra PERSISTENTE (presente em 80%
    dos blocos, 5× o típico) e uma de venda PASSAGEIRA (20% dos blocos)."""
    blocos, faixas = [], []
    for b in range(n_blocos):
        ts = T0 + b * BLOCO
        blocos.append((ts, preco, 25))
        for k in range(-12, 12):
            ini = preco + k * passo
            lado = "compra" if ini < preco else "venda"
            usd = 10_000 * math.exp(-abs(ini + passo / 2 - preco) / 2.0)
            if ini == parede[0] and (b % 10) < parede[1] * 10:
                usd *= 5
            if ini == passageira[0] and (b % 10) < passageira[1] * 10:
                usd *= 5
            faixas.append((ts, lado, ini, passo, usd))
    return blocos, faixas


def test_regiao_so_onde_a_ordem_persiste_e_nao_colada_no_preco():
    blocos, faixas = _livro()
    r = lt.montar(blocos, faixas, 100.0, T0, T0 + 48 * BLOCO)
    assert r["blocos"] == 48 and r["horas_lidas"] == pytest.approx(4.0)
    assert len(r["regioes"]) == 1, r["regioes"]
    z = r["regioes"][0]
    assert z["de"] <= 97.0 and z["ate"] >= 97.5 and z["ate"] - z["de"] <= 1.0
    assert z["lado"] == "compra" and z["persistencia"] >= 0.75 and z["onde"] == "acima" and z["distancia"] > 0
    # o livro colado no preço é grosso, mas é o TÍPICO àquela distância: não vira região
    assert not any(x["de"] <= 100.0 <= x["ate"] for x in r["regioes"])


def test_sem_blocos_suficientes_nao_ha_regiao():
    blocos, faixas = _livro(n_blocos=cfg.MEDIDO_MIN - 2)
    r = lt.montar(blocos, faixas, 100.0, T0, T0 + 48 * BLOCO)
    assert r["regioes"] == [] and r["colunas"]


def test_mapa_junta_blocos_em_periodo_longo_e_pula_buracos():
    blocos, faixas = _livro(n_blocos=48)
    # dois trechos lidos separados por 10 dias sem leitura
    longe = 10 * 86_400_000
    blocos2 = blocos + [(ts + longe, p, f) for ts, p, f in blocos]
    faixas2 = faixas + [(ts + longe, *x) for ts, *x in faixas]
    desde, ate = T0, T0 + 30 * 86_400_000
    r = lt.montar(blocos2, faixas2, 100.0, desde, ate)
    assert r["coluna_ms"] % BLOCO == 0 and len(r["colunas"]) <= cfg.LIVRO_COLUNAS_MAX
    assert all(c["blocos"] > 0 for c in r["colunas"])                       # coluna sem leitura não vai
    assert r["cobertura"] == pytest.approx(96 * BLOCO / (ate - desde))
    n_lin = len(r["bordas"]) - 1
    assert all(len(c["compra"]) == n_lin and len(c["venda"]) == n_lin for c in r["colunas"])
    c = r["colunas"][0]
    assert c["venda"][0] is None and c["compra"][0] is not None             # abaixo do preço só há compra lida


def test_vazio_nao_quebra():
    r = lt.montar([], [], 100.0, T0, T0 + BLOCO)
    assert r["regioes"] == [] and r["colunas"] == [] and r["blocos"] == 0


# ------------------------------------------------------------------ coletor: blocos de 5 min
@pytest.fixture
def base_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(base_mercado, "CAMINHO", tmp_path / "mercado.db")
    return base_mercado


def _fx(usd_compra):
    return [{"min": 99.0, "compra_usd": usd_compra, "venda_usd": 0.0, "lido_compra": True, "lido_venda": False},
            {"min": 101.0, "compra_usd": 0.0, "venda_usd": 500.0, "lido_compra": False, "lido_venda": True},
            {"min": 110.0, "compra_usd": 0.0, "venda_usd": 0.0, "lido_compra": False, "lido_venda": False}]   # sem leitura


def test_coletor_grava_a_media_do_bloco_ao_virar(base_tmp):
    c = Coletor()
    for k, usd in enumerate((100.0, 200.0, 300.0)):
        c._acumular("BTC", T0 + k * 12_000, 100.0 + k, 1.0, _fx(usd))
    assert base_tmp.livro_tempo("BTC", 0) == ([], [])                       # bloco aberto ainda não foi gravado
    meio, linhas = c.bloco_aberto("BTC")
    assert meio == (T0, 101.0, 3) and (T0, "compra", 99.0, 1.0, 200.0) in linhas
    c._acumular("BTC", T0 + BLOCO + 1_000, 105.0, 1.0, _fx(50.0))           # virou o bloco: grava o anterior
    blocos, faixas = base_tmp.livro_tempo("BTC", 0)
    assert blocos == [(T0, 101.0, 3)]
    assert sorted(faixas) == [(T0, "compra", 99.0, 1.0, 200.0), (T0, "venda", 101.0, 1.0, 500.0)]   # sem leitura fica fora


def test_limpeza_apaga_livro_velho(base_tmp):
    base_tmp.gravar_livro_tempo("BTC", T0, 100.0, 1, [("compra", 99.0, 1.0, 10.0)])
    base_tmp.limpar(T0 + (cfg.RETER_LIVRO_DIAS + 1) * 86_400_000)
    assert base_tmp.livro_tempo("BTC", 0) == ([], [])


# ------------------------------------------------------------------ API
def test_livro_no_tempo_para_quem_tem_login_e_guardar_so_o_admin(base_tmp, monkeypatch, cli_cliente):
    from fastapi.testclient import TestClient

    from conftest import criar_conta, logar
    from analisegrafica.api import servicos_cripto as sc
    from analisegrafica.api.app import criar_app

    blocos, faixas = _livro()
    agora = T0 + 48 * BLOCO
    monkeypatch.setattr(sc, "_agora_ms", lambda: agora)
    monkeypatch.setattr(sc.COLETOR, "guardar_sempre", set())
    monkeypatch.setattr(sc.COLETOR, "blocos", {})
    monkeypatch.setattr(sc.COLETOR, "ultima", {})
    for (ts, p, f) in blocos:
        base_tmp.gravar_livro_tempo("BTC", ts, p, f, [(l, i, ps, u) for t, l, i, ps, u in faixas if t == ts])
    sc.livro_tempo.limpar()
    r = cli_cliente.get("/api/mercado/cripto-vivo/BTC/livro-tempo", params={"periodo": "24h"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["blocos"] == 48 and len(j["regioes"]) == 1 and j["guardar_sempre"] is False and "não diz" in j["nota"]
    assert cli_cliente.get("/api/mercado/cripto-vivo/BTC/livro-tempo", params={"periodo": "2h"}).status_code == 422
    # guardar com a tela fechada muda o que este computador coleta: só o admin
    assert cli_cliente.put("/api/admin/cripto-vivo/BTC/guardar", json={"ligado": True}, headers=APP).status_code == 403
    criar_conta("admin")
    adm = logar(TestClient(criar_app(aquecer=False)))
    assert adm.put("/api/admin/cripto-vivo/BTC/guardar", json={"ligado": True}).status_code == 403     # sem X-Analise-App
    r = adm.put("/api/admin/cripto-vivo/BTC/guardar", json={"ligado": True}, headers=APP)
    assert r.status_code == 200 and r.json()["guardar_sempre"] is True
    assert "BTC" in sc.COLETOR._abertas() and base_tmp.guardar_sempre() == {"BTC"}
    assert adm.put("/api/admin/cripto-vivo/BTC/guardar", json={"ligado": False}, headers=APP).json()["guardar_sempre"] is False
    assert base_tmp.guardar_sempre() == set()
    sc.livro_tempo.limpar()
