"""API de setups, anatomia e configuração local (sessão 05). Sem internet."""
import pytest
from fastapi.testclient import TestClient

from analisegrafica import ambiente, ativos
from analisegrafica.api import servicos
from analisegrafica.api import servicos_setups
from analisegrafica.api.app import criar_app
from conftest import APP, criar_conta, logar
from test_setups import _passeio


@pytest.fixture
def cli(monkeypatch):
    df = _passeio(2600, semente=5)
    monkeypatch.setattr(servicos, "ativo", lambda t: ativos.classificar("TST", "EQUITY"))
    monkeypatch.setattr(servicos, "_diario", lambda t: df)
    servicos_setups._setups_avaliados.limpar()
    servicos.anatomia.limpar()
    criar_conta("cliente", email="cliente@example.com")
    criar_conta("admin")
    return logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")


def test_ranking_detalhe_e_hoje(cli):
    r = cli.get("/api/ativos/TST/setups?anos=5")
    assert r.status_code == 200
    d = r.json()
    assert d["n_testes"] == 48 and len(d["linhas"]) == 48 and d["custo"] == 0.05
    assert {"armados", "em_operacao", "data_sinal"} <= set(d["hoje"])
    assert all(ln["veredito"] in ("vantagem", "sem_vantagem", "poucas") and ln["motivo"] for ln in d["linhas"])
    det = cli.get("/api/ativos/TST/setups/larry_91?lado=venda&anos=5").json()
    assert det["setup"]["nome"] == "9.1" and det["linha"]["lado"] == "venda"
    assert len(det["curva"]) == len(det["velas"]) == det["periodo"]["barras"]
    assert det["operacoes"] and {"entrada", "saida", "liquido", "motivo"} <= set(det["operacoes"][0])
    assert cli.get("/api/ativos/TST/setups/nao_existe").status_code == 404
    assert cli.get("/api/ativos/TST/setups?anos=3").status_code == 422
    semanal = cli.get("/api/ativos/TST/setups?escala=semanal&anos=10").json()
    assert semanal["periodo"]["barras"] < 600


def test_laboratorio(cli):
    corpo = {"spec": {"condicoes": ["ifr(2) < 10"], "saida": ["fechamento > mms(5)"]}, "lado": "compra", "anos": 5}
    assert cli.post("/api/ativos/TST/setups/testar", json=corpo).status_code == 403
    r = cli.post("/api/ativos/TST/setups/testar", json=corpo, headers=APP)
    assert r.status_code == 200 and r.json()["n_testes"] == 1
    ruim = {**corpo, "spec": {"condicoes": ["os.system('x') > 1"], "max_barras": 3}}
    r = cli.post("/api/ativos/TST/setups/testar", json=ruim, headers=APP)
    assert r.status_code == 422 and "operando desconhecido" in r.json()["erro"]


def test_catalogo_e_anatomia(cli):
    cat = cli.get("/api/setups/catalogo").json()
    assert len(cat["setups"]) == 24 and cat["vocabulario"]["exemplos"]
    an = cli.get("/api/ativos/TST/anatomia").json()
    assert len(an["meses"]["linhas"]) == 12 and len(an["dias"]["linhas"]) == 5


def test_config_grava_so_no_env_local_e_nunca_devolve_valor(cli, tmp_path, monkeypatch):
    monkeypatch.setattr(ambiente, "PASTA", tmp_path)
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(servicos.sec13f.TAREFA, "iniciar", lambda: None)  # sem baixar nada da SEC
    ambiente._arquivo.cache_clear()
    (tmp_path / ".env").write_text("# meu comentário\nOUTRA=1\n", encoding="utf-8")
    email = "fulano" + "@" + "exemplo.invalid"
    corpo = {"sec_nome": "Fulano", "sec_email": email}
    assert cli.put("/api/config", json=corpo, headers=APP).status_code == 403   # cliente: área do admin
    cli = logar(TestClient(criar_app(aquecer=False)))                            # agora como admin
    assert cli.put("/api/config", json=corpo).status_code == 403
    r = cli.put("/api/config", json=corpo, headers=APP)
    assert r.status_code == 200 and r.json()["configurado"]["SEC_USER_AGENT"] is True
    assert email not in r.text and email not in cli.get("/api/config").text  # a API nunca devolve o valor
    texto = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "# meu comentário" in texto and "OUTRA=1" in texto and f"SEC_USER_AGENT=Fulano {email}" in texto
    assert cli.put("/api/config", json={"sec_nome": "Fulano", "sec_email": "sem-arroba"}, headers=APP).status_code == 422
    assert cli.put("/api/config", json={"virustotal": "x\ny"}, headers=APP).status_code == 422
    r = cli.put("/api/config", json={"remover": ["SEC_USER_AGENT"]}, headers=APP)
    assert r.json()["configurado"]["SEC_USER_AGENT"] is False
    assert "SEC_USER_AGENT" not in (tmp_path / ".env").read_text(encoding="utf-8")
    ambiente._arquivo.cache_clear()


def test_so_candles_fechados():
    import pandas as pd
    acao, cripto = ativos.classificar("TST", "EQUITY"), ativos.classificar("BTC-USD", "CRYPTOCURRENCY")
    idx = pd.to_datetime(["2026-11-13", "2026-11-16"])
    df = pd.DataFrame({"close": [1.0, 2.0]}, index=idx)
    pregao_aberto = pd.Timestamp("2026-11-16 15:00", tz="UTC")     # 10h em Nova York
    depois = pd.Timestamp("2026-11-16 22:00", tz="UTC")            # 17h em Nova York
    assert len(servicos.so_fechados(df, acao, pregao_aberto)) == 1
    assert len(servicos.so_fechados(df, acao, depois)) == 2
    assert len(servicos.so_fechados(df, cripto, pregao_aberto)) == 1   # o dia UTC ainda não acabou
    assert len(servicos.so_fechados(df.iloc[:1], cripto, pregao_aberto)) == 1
    semana = pd.DataFrame({"close": [1.0]}, index=pd.to_datetime(["2026-11-20"]))  # sexta da semana corrente
    assert servicos.so_fechados(semana, acao, pregao_aberto).empty
