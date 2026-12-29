"""Sessão 14: tempo de uso (opt-in), pré-aquecimento e respostas comprimidas. Sem internet."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import APP, SENHA, criar_conta, logar
from analisegrafica.acesso import contas, uso
from analisegrafica.api import servicos
from analisegrafica.api.app import criar_app


@pytest.fixture
def cli():
    criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    return TestClient(criar_app(aquecer=False))


def test_uso_so_registra_se_ligado_e_soma_por_dia_e_area():
    uid = criar_conta("cliente", email="cliente@example.com")
    assert uso.registrar(uid, "ativo", 60) is False and uso.resumo(uid)["hoje_segundos"] == 0   # desligado: nada
    uso.definir(uid, True, 120, 45)
    dia = datetime(2026, 11, 24, 15, 0, tzinfo=timezone.utc)
    for area in ("ativo", "ativo", "mercado"):
        assert uso.registrar(uid, area, 60, agora=dia)
    r = uso.resumo(uid, dias=7, agora=dia)
    assert r["hoje_segundos"] == 180 and r["dias"][-1]["por_area"]["ativo"] == 120 and len(r["dias"]) == 7
    assert r["config"] == {"ligado": True, "limite_dia_min": 120, "limite_sessao_min": 45}
    for ruim in (("x", 60), ("ativo", 0), ("ativo", 121)):
        with pytest.raises(ValueError):
            uso.registrar(uid, *ruim)
    with pytest.raises(ValueError):
        uso.definir(uid, True, 2, None)                      # limite abaixo de 5 min
    noite = datetime(2026, 11, 25, 2, 30, tzinfo=timezone.utc)  # 23h30 em Brasília: ainda é dia 24
    uso.registrar(uid, "carteiras", 60, agora=noite)
    assert uso.resumo(uid, dias=7, agora=noite)["dias"][-1]["dia"] == "2026-11-24"


def test_uso_pela_api_cada_um_ve_o_seu_e_sai_com_a_conta(cli):
    logar(cli, "cliente@example.com")
    assert cli.post("/api/conta/uso/pulso", json={"area": "ativo", "segundos": 60}).status_code == 403  # sem X-Analise-App
    assert cli.put("/api/conta/uso", json={"ligado": True, "limite_dia_min": 60}, headers=APP).json()["ligado"] is True
    assert cli.post("/api/conta/uso/pulso", json={"area": "mercado", "segundos": 60}, headers=APP).status_code == 204
    assert cli.post("/api/conta/uso/pulso", json={"area": "mercado", "segundos": 999}, headers=APP).status_code == 422
    assert cli.get("/api/conta/uso").json()["hoje_segundos"] == 60
    exportado = cli.get("/api/conta/dados").json()["tempo_de_uso"]
    assert exportado["ligado"] and exportado["dias"][0]["segundos"] == 60
    cli.post("/api/auth/logout", headers=APP)
    logar(cli, "outro@example.com")
    assert cli.get("/api/conta/uso").json()["hoje_segundos"] == 0          # o tempo de outra pessoa não aparece
    cli.post("/api/auth/logout", headers=APP)
    logar(cli, "cliente@example.com")
    assert cli.delete("/api/conta/uso", headers=APP).json()["apagados"] == 1
    uid = cli.get("/api/auth/eu").json()["usuario"]["id"]
    cli.put("/api/conta/uso", json={"ligado": True}, headers=APP)
    cli.post("/api/conta/uso/pulso", json={"area": "ativo", "segundos": 30}, headers=APP)
    assert cli.post("/api/conta/excluir", json={"senha": SENHA}, headers=APP).status_code == 200
    from analisegrafica.acesso import banco
    with banco.conexao() as c:
        assert c.execute("SELECT COUNT(*) FROM uso_tempo WHERE usuario_id = ?", (uid,)).fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM uso_config WHERE usuario_id = ?", (uid,)).fetchone()[0] == 0


def test_aviso_de_privacidade_fala_do_tempo_de_uso():
    from analisegrafica.acesso import aviso
    assert "Tempo de uso" in aviso.obter()["markdown"] and contas.AVISO_VERSAO >= "2026-11-24"   # 25/11: alertas de média


def test_pre_aquecimento_segue_mesmo_com_fonte_fora(monkeypatch):
    from analisegrafica.api import servicos_cripto as sc

    feitos = []

    def valor(periodo, tipo):
        feitos.append(tipo)
        if tipo == "criptos":
            raise RuntimeError("fonte fora")

    monkeypatch.setattr(servicos, "valor_mercado", valor)
    monkeypatch.setattr(servicos, "categoria", lambda tipo: None)
    monkeypatch.setattr(servicos.ac_carteira, "todos_os_tickers", lambda: ["NVDA"])
    monkeypatch.setattr(servicos.catalogo, "cotacoes", lambda ts: {})
    monkeypatch.setattr(sc.COLETOR, "_abertas", lambda: [])
    monkeypatch.setattr(servicos, "_aquecer_ativo", lambda t: [])
    r = servicos.aquecer_uma_vez()
    assert r["valor_criptos"] == "RuntimeError" and r["valor_acoes"] == "ok" and r["carteiras"] == "ok"
    assert feitos == list(servicos.TIPOS_VALOR)                  # a falha das criptos não parou os outros tipos
    assert "b3" not in feitos and r["categoria_b3"] == "ok"       # sessão 29: a B3 tem lista, ainda não Valor de mercado


def test_pre_aquecimento_deixa_pronta_a_pagina_dos_ativos_da_carteira(monkeypatch):
    """Sessão 58: o primeiro clique num ativo da carteira sai da memória. Uma vez por hora, com teto, e um painel fora
    não impede os outros."""
    from analisegrafica.api import servicos_cripto as sc, servicos_medo as smd

    pedidos = []

    def anotar(nome, falha=False):
        def f(t, *args):
            pedidos.append((nome, t, args))
            if falha and t == "BTC-USD":
                raise ValueError("sem volume")
        return f

    for nome in ("valor_mercado", "categoria"):
        monkeypatch.setattr(servicos, nome, lambda *a: None)
    monkeypatch.setattr(servicos.catalogo, "cotacoes", lambda ts: {})
    monkeypatch.setattr(sc.COLETOR, "_abertas", lambda: [])
    monkeypatch.setattr(servicos.ac_carteira, "todos_os_tickers", lambda: ["AAPL", "BTC-USD", "NVDA"])
    for nome in ("resumo", "capital", "risco", "eventos", "squeeze"):
        monkeypatch.setattr(servicos, nome, anotar(nome, falha=nome == "capital"))
    monkeypatch.setattr(smd, "medo", anotar("medo"))
    monkeypatch.setattr(servicos, "AQUECER_ATIVOS_MAX", 2)
    monkeypatch.setattr(servicos, "_ativos_aquecidos_em", 0.0)

    r = servicos.aquecer_uma_vez(agora=10_000.0)
    assert r["ativo_AAPL"] == "ok" and r["ativo_BTC-USD"] == "capital ValueError"
    assert "ativo_NVDA" not in r                                       # o teto
    assert {n for n, t, _ in pedidos if t == "BTC-USD"} == {"resumo", "capital", "risco", "eventos", "medo", "squeeze"}
    assert ("risco", "AAPL", ("1a",)) in pedidos                       # o período que a tela abre

    pedidos.clear()
    r = servicos.aquecer_uma_vez(agora=10_000.0 + 30 * 60)            # meia hora depois: os ativos esperam
    assert pedidos == [] and not any(k.startswith("ativo_") for k in r)
    r = servicos.aquecer_uma_vez(agora=10_000.0 + 61 * 60)            # passou a hora: de novo
    assert r["ativo_AAPL"] == "ok"


def test_respostas_grandes_vem_comprimidas(cli):
    r = cli.get("/api/privacidade", headers={"Accept-Encoding": "gzip"})       # aviso de privacidade: > 1 KB
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip" and "Tempo de uso" in r.json()["markdown"]
    sem = cli.get("/api/privacidade", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in sem.headers and len(sem.content) > 1024
    assert r.headers.get("x-content-type-options") == "nosniff"               # cabeçalhos de segurança continuam
