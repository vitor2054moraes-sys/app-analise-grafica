"""Relatório de condições da carteira (sessão 12). Sem internet."""
import time
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica.analise import relatorio_carteira as rel
from analisegrafica.api import servicos
from analisegrafica.api.app import criar_app


def _ohlc(c: np.ndarray, inicio="2010-01-04") -> pd.DataFrame:
    idx = pd.bdate_range(inicio, periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)


def _passeio(n=3000, semente=1) -> np.ndarray:
    r = np.random.default_rng(semente).normal(0.0003, 0.015, n)
    return 100 * np.exp(np.cumsum(r))


# ------------------------------------------------------------------ peças puras
def test_condicoes_prontas_e_proprias():
    assert list(rel.condicoes()) == list(rel.PADRAO)
    c = rel.condicoes(["abaixo_mm200"], ["fechamento < mme(21)"])
    assert list(c) == ["abaixo_mm200", "propria_1"] and c["propria_1"]["regra"] == "fechamento < mme(21)"
    for ruim in ([["nao_existe"], None], [[], ["a", "b", "c", "d"]], [[], ["fechamento <<< 3"]], [[], []]):
        with pytest.raises(ValueError):
            rel.condicoes(*ruim)


def test_medias_de_200_56_e_21_no_padrao_e_a_de_50_opcional():
    """Sessão 18 (pedido do usuário): abaixo das médias de 200, 56 e 21 pregões; a de 50 fica disponível, fora do padrão."""
    assert {"abaixo_mm200", "abaixo_mm56", "abaixo_mm21"} <= set(rel.PADRAO) and "abaixo_mm50" not in rel.PADRAO
    assert list(rel.condicoes(["abaixo_mm50"])) == ["abaixo_mm50"]
    c = _passeio(600)
    df = _ohlc(c)
    for n in (200, 56, 21):
        m = rel.mascara(df, rel.CONDICOES[f"abaixo_mm{n}"]["regra"])
        media = pd.Series(c).rolling(n).mean().to_numpy()
        esperado = np.where(np.isfinite(media), c < media, False)
        assert (m == esperado).all(), n


def test_entradas_e_ha_quanto():
    m = np.zeros(400, dtype=bool)
    m[300:310] = True
    m[350:] = True
    assert list(rel.entradas(m)) == [300, 350] and rel.ha_quanto(m) == 50
    assert rel.ha_quanto(np.zeros(5, dtype=bool)) == 0


def test_condicao_nao_olha_o_futuro():
    c = _passeio()
    df = _ohlc(c)
    m = rel.mascara(df, "fechamento < mms(200)")
    c2 = c.copy()
    c2[2000:] *= 3  # muda só o futuro a partir do dia 2000
    m2 = rel.mascara(_ohlc(c2), "fechamento < mms(200)")
    assert (m[:2000] == m2[:2000]).all()
    q = rel.mascara(df, rel.QUEDA_20)
    assert not q[:251].any()  # sem 1 ano de histórico a condição não vale


def test_estudo_acha_efeito_plantado_e_diz_poucos_quando_falta_caso():
    c = _passeio(4000, semente=7)
    m = np.zeros(len(c), dtype=bool)
    entradas = np.arange(300, 3800, 110)                       # 32 entradas, sem sobreposição em 60 pregões
    for i in entradas:
        m[i] = True
        c[i + 1:] *= 1.08                                      # depois de cada entrada o preço sobe 8% no dia seguinte
    est = rel.estudar(c, m)
    linha = {"ticker": "X", "condicoes": [{"id": "c", "estudo": est}]}
    rel.corrigir([linha])
    e20 = est[0]
    assert e20["n"] == len(entradas) and e20["excesso"] > 0.03 and e20["veredito"] == "diferente"
    poucas = np.zeros(len(c), dtype=bool)
    poucas[[500, 900]] = True
    est2 = rel.estudar(c, poucas)
    rel.corrigir([{"ticker": "Y", "condicoes": [{"id": "c", "estudo": est2}]}])
    assert est2[0]["veredito"] == "poucos"


def test_risco_da_carteira_conta_apostas_efetivas():
    idx = pd.bdate_range("2025-01-01", periods=300)
    rng = np.random.default_rng(3)
    a = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 300)))
    b = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 300)))
    iguais = rel.risco_carteira(pd.DataFrame({"A": a, "A2": a * 2}, index=idx))
    assert iguais["apostas_efetivas"] == pytest.approx(1, abs=0.01) and iguais["pares_altos"][0]["correlacao"] > 0.99
    soltos = rel.risco_carteira(pd.DataFrame({"A": a, "B": b}, index=idx))
    assert soltos["apostas_efetivas"] > 1.8 and soltos["pares_altos"] == []
    assert rel.risco_carteira(pd.DataFrame({"A": a[:30]}, index=idx[:30])) is None  # pouco histórico


# ------------------------------------------------------------------ rota
@pytest.fixture
def cli(monkeypatch):
    precos = {"AAA": _passeio(3000, 1), "BBB": _passeio(3000, 2)}
    monkeypatch.setattr(servicos.precos, "perfil", lambda t: {"nome": f"Empresa {t}", "tipo": "EQUITY", "industria": ""})
    monkeypatch.setattr(servicos.precos, "historico_grafico",
                        lambda t, intervalo: _ohlc(precos[t]) if t in precos else _ohlc(_passeio(100, 9)))
    monkeypatch.setattr(servicos.catalogo, "cotacoes", lambda ts: {t: {"preco": 10.0} for t in ts})
    monkeypatch.setattr(servicos.dd_eventos, "proximos", lambda a, janela=7: {"eventos": [
        {"data": "2030-01-02", "data_br": "02/jan", "titulo": "Balanço", "escopo": "ativo"},
        {"data": "2030-01-03", "data_br": "03/jan", "titulo": "FOMC", "escopo": "mercado"}]})
    criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    return TestClient(criar_app(aquecer=False))


def test_relatorio_da_carteira_pela_api(cli):
    logar(cli, "cliente@example.com")
    c = cli.post("/api/carteiras", json={"nome": "Teste"}, headers=APP).json()
    for t in ("AAA", "BBB", "CURTO"):
        cli.post(f"/api/carteiras/{c['id']}/ativos", json={"ticker": t}, headers=APP)
    r = cli.get(f"/api/carteiras/{c['id']}/relatorio?comparar=mes").json()
    assert r["carteira"]["nome"] == "Teste" and r["comparar"] == "mes" and len(r["condicoes"]) == len(rel.PADRAO)
    por = {a["ticker"]: a for a in r["ativos"]}
    assert "histórico curto" in por["CURTO"]["erro"]                 # um ativo ruim não derruba o relatório
    assert {x["id"] for x in por["AAA"]["condicoes"]} == set(rel.PADRAO)
    assert por["AAA"]["eventos"][0]["titulo"] == "Balanço" and r["eventos_mercado"][0]["titulo"] == "FOMC"
    assert r["risco"]["n_ativos"] == 2 and "apostas_efetivas" in r["risco"]
    for x in por["AAA"]["condicoes"]:                                 # estudo só para o que vale hoje ou mudou
        assert (x["estudo"] is not None) == bool(x["hoje"] or x["mudou"])
    proprio = cli.get(f"/api/carteiras/{c['id']}/relatorio", params={"condicoes": "", "regra": "fechamento > mms(20)"}).json()
    assert [x["id"] for x in proprio["condicoes"]] == ["propria_1"]
    assert cli.get(f"/api/carteiras/{c['id']}/relatorio", params={"regra": "isso não é regra"}).status_code == 422
    md = cli.get(f"/api/carteiras/{c['id']}/relatorio.md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "## O que mudou" in md.text and "não é recomendação" in md.text and "attachment" in md.headers["content-disposition"]
    cli.post("/api/auth/logout", headers=APP)
    logar(cli, "outro@example.com")
    assert cli.get(f"/api/carteiras/{c['id']}/relatorio").status_code == 404  # carteira de outra pessoa


# ------------------------------------------------------------------ entrega pela Agenda (só admin, pasta local)
@pytest.fixture
def agenda_tmp(tmp_path, monkeypatch):
    from analisegrafica import agenda

    monkeypatch.setattr(agenda, "PASTA", tmp_path / "agenda")
    monkeypatch.setattr(agenda, "ARQUIVO", tmp_path / "agenda" / "agendamentos.json")
    monkeypatch.setattr(agenda, "TRAVA", tmp_path / "agenda" / ".executando")
    monkeypatch.setattr(agenda, "PASTA_RELATORIOS", tmp_path / "local" / "relatorios_carteira")
    return agenda


def test_relatorio_agendado_vai_para_a_pasta_local_e_some_com_a_carteira(cli, agenda_tmp):
    criar_conta("admin", email="admin@example.com")
    logar(cli, "admin@example.com")
    c = cli.post("/api/carteiras", json={"nome": "Minha"}, headers=APP).json()
    cli.post(f"/api/carteiras/{c['id']}/ativos", json={"ticker": "AAA"}, headers=APP)
    corpo = {"carteira_id": c["id"], "frequencia": "semanal", "hora": "18:00", "dia_semana": 4}
    assert cli.post("/api/agenda/carteira", json={**corpo, "regras": ["isso não é regra"]}, headers=APP).status_code == 422
    ag = cli.post("/api/agenda/carteira", json=corpo, headers=APP).json()
    assert ag["tipo"] == "carteira" and ag["carteira_nome"] == "Minha" and ag["condicoes"] == list(rel.PADRAO)
    assert cli.post("/api/agenda/carteira", json={**corpo, "carteira_id": "0123456789abcdef"}, headers=APP).status_code == 404
    r = cli.post(f"/api/agenda/{ag['id']}/executar", headers=APP)          # sessão 24: responde na hora (202)…
    assert r.status_code == 202 and r.json()["iniciado"]
    for _ in range(200):                                                   # …e a lista diz quando terminou
        lista = cli.get("/api/agenda").json()
        if not lista["executando"]:
            break
        time.sleep(0.05)
    res = next(x for x in lista["agendamentos"] if x["id"] == ag["id"])["ultimo_resultado"]
    assert res["ok"], res["erros"]
    arquivos = list(agenda_tmp.PASTA_RELATORIOS.glob(f"*_carteira_{c['id']}.md"))
    assert len(arquivos) == 1 and "## O que mudou" in arquivos[0].read_text(encoding="utf-8")
    b = cli.get("/api/bilhetes").json()["carteiras"]
    assert b[0]["titulo"] == "Relatório de condições — Minha"
    assert "## Situação" in cli.get(f"/api/bilhetes/carteiras/{b[0]['nome']}").json()["markdown"]
    cli.delete(f"/api/carteiras/{c['id']}", headers=APP)
    assert not list(agenda_tmp.PASTA_RELATORIOS.glob("*.md")) and agenda_tmp.listar() == []
    # cliente não tem Agenda
    cli.post("/api/auth/logout", headers=APP)
    logar(cli, "cliente@example.com")
    c2 = cli.post("/api/carteiras", json={"nome": "Dela"}, headers=APP).json()
    assert cli.post("/api/agenda/carteira", json={**corpo, "carteira_id": c2["id"]}, headers=APP).status_code == 403


def test_guarda_so_os_ultimos_relatorios(agenda_tmp):
    from datetime import datetime, timedelta

    ag = agenda_tmp.validar({"tipo": "carteira", "carteira_id": "abcdef0123456789", "usuario_id": "u1",
                             "carteira_nome": "X", "frequencia": "diaria"})
    t0 = datetime(2026, 11, 1, 18, 0, tzinfo=agenda_tmp.FUSO)
    for k in range(agenda_tmp.MANTER_RELATORIOS + 3):
        r = agenda_tmp.executar(ag, None, t0 + timedelta(days=k), relatar=lambda a: ("# R\n", "ok"))
        assert r["ok"]
    nomes = sorted(p.name for p in agenda_tmp.PASTA_RELATORIOS.glob("*.md"))
    assert len(nomes) == agenda_tmp.MANTER_RELATORIOS and nomes[0].startswith("2026-11-04")
    assert agenda_tmp.executar(ag, None, t0)["ok"] is False  # sem `relatar`: erro registrado, não exceção


def test_risco_com_acao_e_cripto_nao_perde_as_segundas():
    """Revisão ECC (sessão 22): o domingo é NaN na ação; antes o retorno era calculado ANTES de alinhar e toda segunda sumia."""
    dias = pd.date_range("2025-01-01", periods=500, freq="D")
    cripto = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.02, len(dias)))), index=dias)
    acao = cripto.where(cripto.index.day_of_week < 5) * 0.5 + 10
    r = rel.risco_carteira(pd.DataFrame({"ACAO": acao, "COIN-USD": cripto}))
    # 252 dias úteis em comum cabem em menos de um ano; sem as segundas (o erro antigo) iam a ~15 meses
    assert r["dias"] == 252 and (pd.Timestamp(r["ate"]) - pd.Timestamp(r["de"])).days < 366
