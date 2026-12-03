"""Agenda da análise gráfica (sessão 04): calendário, execução, bilhete e API. Sem internet."""
import sys
from datetime import datetime

import pytest

from analisegrafica import agenda, agenda_windows

F = agenda.FUSO


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=F)


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(agenda, "PASTA", tmp_path / "agenda")
    monkeypatch.setattr(agenda, "ARQUIVO", tmp_path / "agenda" / "agendamentos.json")
    monkeypatch.setattr(agenda, "TRAVA", tmp_path / "agenda" / ".executando")
    monkeypatch.setattr(agenda, "PASTA_BILHETES", tmp_path / "bilhetes")
    return tmp_path


def _figura(estado="em_formacao"):
    return {"tipo": "cunha_ascendente", "nome": "Cunha ascendente", "vies_classico": "baixa", "detectado_em": "10/11/2026",
            "status": {"estado": estado, "texto": "", "nivel_cima": 105.5, "nivel_baixo": 98.25},
            "construcao": ["1º ponto — topo", "Volume contraindo"], "alvo_classico": {"cima": 115.0, "baixo": 90.0},
            "estatistica": {"disponivel": True, "p_sobe": 0.577, "p_desce": 0.423, "taxa_base_sobe": 0.575, "n": 699,
                            "q_valor": 0.94, "vantagem": False, "texto": "Sem vantagem"}}


def _resultado(estado="em_formacao"):
    return {"disponivel": True, "figuras": [_figura(estado)], "estrutura": {"veredito": "Compressão: topos mais baixos", "pivos": []},
            "calibracao": {"taxa_base_sobe": 0.575, "n_base": 11292}, "universo": "25 ações dos EUA", "escala": "diario"}


# ------------------------------------------------------------------ calendário
def test_diaria_pula_fim_de_semana():
    ag = {"frequencia": "diaria", "hora": "18:30", "so_dias_uteis": True}
    assert agenda.proxima_execucao(ag, _dt("2026-11-13T10:00")) == _dt("2026-11-13T18:30")   # sexta, antes da hora
    assert agenda.proxima_execucao(ag, _dt("2026-11-13T19:00")) == _dt("2026-11-16T18:30")   # sexta depois -> segunda
    todo_dia = {**ag, "so_dias_uteis": False}
    assert agenda.proxima_execucao(todo_dia, _dt("2026-11-13T19:00")) == _dt("2026-11-14T18:30")  # cripto: sábado


def test_semanal_e_mensal():
    seg = {"frequencia": "semanal", "hora": "09:00", "dia_semana": 0}
    assert agenda.proxima_execucao(seg, _dt("2026-11-15T12:00")) == _dt("2026-11-16T09:00")
    assert agenda.proxima_execucao(seg, _dt("2026-11-16T09:00")) == _dt("2026-11-23T09:00")  # estritamente depois
    dia31 = {"frequencia": "mensal", "hora": "18:00", "dia_mes": 31}
    assert agenda.proxima_execucao(dia31, _dt("2027-02-01T00:00")) == _dt("2027-02-28T18:00")  # fevereiro curto
    ultimo = {"frequencia": "mensal", "hora": "18:00", "dia_mes": -1}
    assert agenda.proxima_execucao(ultimo, _dt("2026-11-30T19:00")) == _dt("2026-12-31T18:00")


def test_validar_e_descrever():
    ag = agenda.validar({"frequencia": "semanal", "ativos": ["nvda", "btc"], "dia_semana": 4, "hora": "7:05"})
    assert ag["ativos"] == ["NVDA", "BTC-USD"] and ag["hora"] == "07:05" and ag["periodos"] == ["6m"]
    assert agenda.descrever(ag) == "Toda sexta às 07:05"
    assert agenda.descrever({"frequencia": "mensal", "dia_mes": -1, "hora": "18:30"}) == "Todo mês no último dia às 18:30"
    for ruim in ({"frequencia": "anual", "ativos": ["X"]}, {"frequencia": "diaria", "ativos": []},
                 {"frequencia": "diaria", "ativos": ["NVDA"], "hora": "25:00"}):
        with pytest.raises(ValueError):
            agenda.validar(ruim)


# ------------------------------------------------------------------ execução
def test_executa_o_que_venceu_grava_bilhete_e_compara(pasta):
    criado = agenda.criar({"frequencia": "diaria", "ativos": ["NVDA"], "periodos": ["6m"], "hora": "18:30"},
                          agora=_dt("2026-11-16T10:00"))
    assert criado["proxima_execucao"].startswith("2026-11-16T18:30")
    chamadas = []

    def falso(t, p):
        chamadas.append((t, p))
        return _resultado("em_formacao" if len(chamadas) == 1 else "rompido_baixo")

    assert agenda.executar_pendentes(falso, agora=_dt("2026-11-16T12:00")) == []        # ainda não venceu
    assert agenda.executar_pendentes(falso, agora=_dt("2026-11-16T18:31")) == [criado["id"]]
    b = sorted((pasta / "bilhetes").glob("*.md"))
    texto = b[0].read_text(encoding="utf-8")
    for secao in ("## Situação", "## O que mudou desde a última análise", "## O que observar"):
        assert secao in texto
    assert "Primeira análise" in texto and "105,50" in texto
    # computador desligado por dias: roda UMA vez e reagenda a partir de agora
    assert agenda.executar_pendentes(falso, agora=_dt("2026-11-20T09:00")) == [criado["id"]]
    ag = agenda.listar()[0]
    assert ag["proxima_execucao"].startswith("2026-11-20T18:30") and len(chamadas) == 2
    ultimo = sorted((pasta / "bilhetes").glob("*.md"))[-1].read_text(encoding="utf-8")
    assert "em formação → **rompeu para BAIXO**" in ultimo


def test_trava_impede_execucao_dupla(pasta):
    agenda.criar({"frequencia": "diaria", "ativos": ["NVDA"]}, agora=_dt("2026-11-16T10:00"))
    agenda.PASTA.mkdir(parents=True, exist_ok=True)
    agenda.TRAVA.write_text("123")  # outro processo rodando
    assert agenda.executar_pendentes(lambda *_: _resultado(), agora=_dt("2026-11-17T19:00")) == []


def test_pausado_nao_roda_e_erro_de_um_ativo_nao_para_os_outros(pasta):
    a = agenda.criar({"frequencia": "diaria", "ativos": ["NVDA", "AAPL"]}, agora=_dt("2026-11-16T10:00"))

    def falha_em_nvda(t, p):
        if t == "NVDA":
            raise ConnectionError("Yahoo fora")
        return _resultado()

    r = agenda.executar_agora(a["id"], falha_em_nvda, agora=_dt("2026-11-16T11:00"))
    assert not r["ok"] and len(r["arquivos"]) == 1 and "NVDA" in r["erros"][0]
    agenda.atualizar(a["id"], {"ativo": False}, agora=_dt("2026-11-16T11:00"))
    assert agenda.executar_pendentes(falha_em_nvda, agora=_dt("2026-11-20T19:00")) == []


def test_script_do_windows_escapa_aspas_e_acentos():
    s = agenda_windows.script_instalar(python=agenda_windows.Path("C:/x/pythonw.exe"),
                                       raiz=agenda_windows.Path("C:/Área de Trabalho/O'Brien"))
    assert "'C:\\Área de Trabalho\\O''Brien'" in s.replace("/", "\\") and "-m analisegrafica agenda executar" in s
    assert f"-Minutes {agenda_windows.INTERVALO_MIN}" in s


# ------------------------------------------------------------------ API
def test_api_agenda_exige_cabecalho_do_app(pasta, monkeypatch, cli_admin):
    from analisegrafica.api import servicos

    monkeypatch.setattr(servicos.agenda_windows, "estado", lambda: {"disponivel": True, "instalado": False})
    cli = cli_admin
    corpo = {"frequencia": "semanal", "ativos": ["NVDA"], "periodos": ["6m", "1a"], "dia_semana": 0, "hora": "18:30"}
    assert cli.post("/api/agenda", json=corpo).status_code == 403            # sem o cabeçalho: bloqueado
    r = cli.post("/api/agenda", json=corpo, headers={"X-Analise-App": "1"})
    assert r.status_code == 201 and r.json()["descricao"] == "Toda segunda às 18:30"
    id_ = r.json()["id"]
    lista = cli.get("/api/agenda").json()
    assert [a["id"] for a in lista["agendamentos"]] == [id_] and "memoria" not in lista["agendamentos"][0]
    assert cli.put(f"/api/agenda/{id_}", json={"ativo": False}, headers={"X-Analise-App": "1"}).json()["ativo"] is False
    assert cli.post("/api/agenda", json={**corpo, "frequencia": "anual"}, headers={"X-Analise-App": "1"}).status_code == 422
    assert cli.delete(f"/api/agenda/{id_}", headers={"X-Analise-App": "1"}).status_code == 200
    assert cli.delete(f"/api/agenda/{id_}", headers={"X-Analise-App": "1"}).status_code == 404
    # cabeçalhos de segurança e Host confiável
    h = cli.get("/api/saude").headers
    assert h["x-content-type-options"] == "nosniff" and "frame-ancestors 'none'" in h["content-security-policy"]
    assert cli.get("/api/saude", headers={"Host": "site-malicioso.com"}).status_code == 400


# ------------------------------------------------------------------ sessão 22 (revisão ECC): nada se perde nem se repete
def test_arquivo_ilegivel_nao_apaga_a_agenda(pasta, monkeypatch):
    monkeypatch.setattr(agenda, "_EXECUTADOS", {})
    agenda.criar({"frequencia": "diaria", "ativos": ["NVDA"]}, agora=_dt("2026-11-16T10:00"))
    agenda.ARQUIVO.write_text("{ isto não é json", encoding="utf-8")
    with pytest.raises(agenda.AgendaIlegivel):
        agenda.criar({"frequencia": "diaria", "ativos": ["AAPL"]})
    assert agenda.ARQUIVO.read_text(encoding="utf-8") == "{ isto não é json"          # não regravou por cima
    assert list(agenda.PASTA.glob("agendamentos.ilegivel-*.json"))                      # e guardou uma cópia


def test_arquivo_preso_nao_vira_lista_vazia(pasta, monkeypatch):
    agenda.criar({"frequencia": "diaria", "ativos": ["NVDA"]}, agora=_dt("2026-11-16T10:00"))
    monkeypatch.setattr(agenda.time, "sleep", lambda s: None)
    monkeypatch.setattr(type(agenda.ARQUIVO), "read_text", lambda *a, **k: (_ for _ in ()).throw(PermissionError("preso")))
    with pytest.raises(agenda.AgendaIlegivel, match="nada foi apagado"):
        agenda.listar()


def test_gravacao_que_falha_nao_repete_a_execucao(pasta, monkeypatch):
    monkeypatch.setattr(agenda, "_EXECUTADOS", {})
    ag = agenda.criar({"frequencia": "diaria", "ativos": ["NVDA"], "hora": "18:30"}, agora=_dt("2026-11-16T10:00"))
    chamadas = []
    original = agenda._gravar

    def falha(lista):
        raise PermissionError("OneDrive segurando o arquivo")

    monkeypatch.setattr(agenda, "_gravar", falha)
    with pytest.raises(PermissionError):
        agenda.executar_pendentes(lambda t, p: chamadas.append(t) or _resultado(), agora=_dt("2026-11-16T18:31"))
    assert agenda.executar_pendentes(lambda t, p: chamadas.append(t) or _resultado(), agora=_dt("2026-11-16T18:32")) == []
    assert chamadas == ["NVDA"]                                    # rodou UMA vez (o e-mail não sai de novo a cada minuto)
    monkeypatch.setattr(agenda, "_gravar", original)
    agenda.remover(ag["id"])
    agenda._registrar(ag["id"], {"quando": "x"}, _dt("2026-11-16T18:33"), reagendar=True)   # id que sumiu: não regrava
    assert agenda.listar() == []


def test_migra_a_agenda_da_pasta_do_projeto(pasta, tmp_path, monkeypatch):
    antiga = tmp_path / "projeto" / "agenda"
    antiga.mkdir(parents=True)
    (antiga / "agendamentos.json").write_text("[]", encoding="utf-8")
    assert agenda.migrar_pasta_antiga(antiga) is True
    assert agenda.ARQUIVO.exists() and not (antiga / "agendamentos.json").exists()
    assert agenda.migrar_pasta_antiga(antiga) is False


@pytest.mark.skipif(sys.platform != "win32", reason="a tarefa agendada é do Windows (no Linux: cron/systemd)")
def test_powershell_pelo_caminho_absoluto_e_aspas_tipograficas():
    assert agenda_windows._powershell().lower().endswith(r"system32\windowspowershell\v1.0\powershell.exe")
    assert agenda_windows._q("O’Brien's") == "'O’’Brien''s'"
