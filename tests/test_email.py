"""Relatórios por e-mail (sessão 20): sempre com criptografia, nunca devolve conta/senha/destino, a agenda manda o que
gerou e falha de e-mail não derruba a agenda. Sem internet: o servidor SMTP é falso."""
import smtplib

import pytest

from conftest import APP, criar_conta, logar
from analisegrafica import agenda, ambiente, email_envio
from analisegrafica.acesso import cofre
from test_agenda import _dt, _resultado

# valores FICTÍCIOS (domínio reservado .invalid / example.com): nada de dado real nos testes
CONTA = {"SMTP_USUARIO": "quem.envia@example.com", "SMTP_SENHA": "abcdefghijklmnop", "EMAIL_PARA": "quem.recebe@example.com"}


class SmtpFalso:
    """Imita smtplib.SMTP / SMTP_SSL e anota a ordem das chamadas."""
    instancias: list["SmtpFalso"] = []
    sem_starttls = False
    recusa_login = False

    def __init__(self, servidor, porta, timeout=None, context=None):
        self.servidor, self.porta, self.contexto, self.chamadas, self.mensagens = servidor, porta, context, [], []
        SmtpFalso.instancias.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        self.chamadas.append("ehlo")

    def starttls(self, context=None):
        if SmtpFalso.sem_starttls:
            raise smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server.")
        self.chamadas.append("starttls")
        self.contexto = context

    def login(self, u, s):
        if SmtpFalso.recusa_login:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")
        self.chamadas.append("login")

    def send_message(self, msg):
        self.chamadas.append("send")
        self.mensagens.append(msg)


@pytest.fixture
def smtp(monkeypatch):
    SmtpFalso.instancias, SmtpFalso.sem_starttls, SmtpFalso.recusa_login = [], False, False
    monkeypatch.setattr(smtplib, "SMTP", SmtpFalso)
    monkeypatch.setattr(smtplib, "SMTP_SSL", SmtpFalso)
    return SmtpFalso


@pytest.fixture
def conta():
    ambiente.gravar(CONTA)
    yield
    ambiente.gravar({k: None for k in email_envio.CHAVES})


def test_validar_campos_da_tela():
    v = email_envio.validar({"smtp_servidor": " SMTP.Gmail.com ", "smtp_porta": 587, "smtp_usuario": "a.b@example.com",
                             "smtp_senha": "abcd efgh ijkl mnop", "email_para": ""})
    senha = v.pop("SMTP_SENHA")
    assert v == {"SMTP_SERVIDOR": "smtp.gmail.com", "SMTP_PORTA": "587", "SMTP_USUARIO": "a.b@example.com", "EMAIL_PARA": None}
    assert cofre.protegido(senha) and "abcd" not in senha                             # guardada CIFRADA (cofre)
    assert cofre.abrir_texto(senha) == "abcdefghijklmnop"                              # sem os espaços do Google
    for ruim in ({"smtp_servidor": "não é servidor"}, {"smtp_porta": 0}, {"smtp_usuario": "sem-arroba"},
                 {"email_para": "x@"}, {"smtp_senha": "a\nb"}):
        with pytest.raises(ValueError):
            email_envio.validar(ruim)


def test_envia_com_starttls_antes_da_senha_e_anexo(smtp, conta):
    email_envio.enviar("Relatório\r\nBcc: alguem@example.com", "# Título\nconteúdo", [("rel 1.md", "# R")])
    s = smtp.instancias[0]
    assert (s.servidor, s.porta) == ("smtp.gmail.com", 587)
    assert s.chamadas == ["ehlo", "starttls", "ehlo", "login", "send"] and s.contexto is not None   # certificado conferido
    msg = s.mensagens[0]
    assert msg["To"] == CONTA["EMAIL_PARA"] and msg["From"] == CONTA["SMTP_USUARIO"]
    assert "\n" not in msg["Subject"] and msg["Bcc"] is None                   # sem injeção de cabeçalho
    anexos = [p.get_filename() for p in msg.iter_attachments()]
    assert anexos == ["rel_1.md"] and "não é recomendação" in msg.get_body(("plain",)).get_content()


def test_sem_criptografia_nao_envia_e_erro_nao_vaza_senha(smtp, conta):
    smtp.sem_starttls = True
    with pytest.raises(email_envio.ErroEmail, match="criptografia"):
        email_envio.enviar("x", "y")
    assert "login" not in smtp.instancias[0].chamadas and not smtp.instancias[0].mensagens
    smtp.sem_starttls, smtp.recusa_login = False, True
    with pytest.raises(email_envio.ErroEmail) as e:
        email_envio.enviar("x", "y")
    assert "senha de app" in str(e.value).lower()
    assert CONTA["SMTP_SENHA"] not in str(e.value) and CONTA["SMTP_USUARIO"] not in str(e.value)


def test_porta_465_usa_ssl_direto(smtp, conta):
    ambiente.gravar({"SMTP_PORTA": "465"})
    email_envio.enviar("x", "y")
    assert smtp.instancias[0].porta == 465 and smtp.instancias[0].chamadas == ["login", "send"]


def test_sem_configuracao_explica():
    with pytest.raises(email_envio.ErroEmail, match="não configurado"):
        email_envio.enviar("x", "y")
    assert email_envio.estado() == {"configurado": False, "servidor": "smtp.gmail.com", "porta": 587, "para_outro": False,
                                   "alertas": False, "clientes": False}


# ------------------------------------------------------------------ agenda
@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(agenda, "PASTA", tmp_path / "agenda")
    monkeypatch.setattr(agenda, "ARQUIVO", tmp_path / "agenda" / "agendamentos.json")
    monkeypatch.setattr(agenda, "TRAVA", tmp_path / "agenda" / ".executando")
    monkeypatch.setattr(agenda, "PASTA_BILHETES", tmp_path / "bilhetes")
    return tmp_path


def test_agenda_manda_o_que_gerou_e_falha_nao_derruba(pasta, monkeypatch):
    enviados = []
    monkeypatch.setattr(email_envio, "enviar", lambda assunto, corpo, anexos=None: enviados.append((assunto, corpo, anexos)))
    ag = agenda.criar({"frequencia": "diaria", "ativos": ["NVDA", "AAPL"], "hora": "18:30", "email": True},
                      agora=_dt("2026-11-16T10:00"))
    assert ag["email"] is True
    agenda.executar_pendentes(lambda t, p: _resultado(), agora=_dt("2026-11-16T18:31"))
    r = agenda.listar()[0]["ultimo_resultado"]
    assert r["email"]["enviado"] is True and r["email"]["relatorios"] == 2
    assunto, corpo, anexos = enviados[0]
    assert "Análise Gráfica" in assunto and len(anexos) == 2 and "## Situação" in corpo

    def falha(*a, **k):
        raise email_envio.ErroEmail("o servidor recusou a conta ou a senha")

    monkeypatch.setattr(email_envio, "enviar", falha)
    res = agenda.executar_agora(ag["id"], lambda t, p: _resultado())
    assert res["ok"] is True and res["email"] == {"enviado": False, "erro": "o servidor recusou a conta ou a senha"}
    sem = agenda.criar({"frequencia": "diaria", "ativos": ["NVDA"], "hora": "18:30"}, agora=_dt("2026-11-16T10:00"))
    assert sem["email"] is False and "email" not in agenda.executar_agora(sem["id"], lambda t, p: _resultado())


# ------------------------------------------------------------------ API (só o admin; nunca devolve os valores)
def test_rotas_de_configuracao_e_teste(cli_admin, smtp, monkeypatch):
    r = cli_admin.put("/api/config", json={"smtp_usuario": CONTA["SMTP_USUARIO"], "smtp_senha": "abcd efgh ijkl mnop",
                                           "email_para": CONTA["EMAIL_PARA"]}, headers=APP)
    assert r.status_code == 200, r.text
    corpo = r.text
    assert CONTA["SMTP_USUARIO"] not in corpo and CONTA["EMAIL_PARA"] not in corpo and "abcd" not in corpo
    assert r.json()["email"] == {"configurado": True, "servidor": "smtp.gmail.com", "porta": 587, "para_outro": True,
                                  "alertas": False, "clientes": False}
    t = cli_admin.post("/api/config/email/teste", headers=APP)
    assert t.status_code == 200 and t.json()["ok"] is True and CONTA["EMAIL_PARA"] not in t.text
    assert smtp.instancias[-1].mensagens[0]["Subject"] == "Análise Gráfica — e-mail de teste"
    assert cli_admin.post("/api/config/email/teste").status_code == 403          # sem X-Analise-App
    smtp.recusa_login = True
    falhou = cli_admin.post("/api/config/email/teste", headers=APP)
    assert falhou.status_code == 502 and "senha de app" in falhou.json()["erro"].lower()
    eventos = [x["evento"] for x in cli_admin.get("/api/admin/auditoria").json()["linhas"]]
    assert "email_enviado" in eventos and "email_falhou" in eventos
    cli_admin.put("/api/config", json={"remover": list(email_envio.CHAVES)}, headers=APP)
    assert cli_admin.get("/api/config").json()["email"]["configurado"] is False


def test_cliente_nao_configura_email(cli_cliente):
    assert cli_cliente.put("/api/config", json={"smtp_usuario": "x@example.com"}, headers=APP).status_code == 403
    assert cli_cliente.post("/api/config/email/teste", headers=APP).status_code == 403


def test_mudar_servidor_ou_destino_pede_a_senha_de_novo(conta):
    """Revisão ECC (sessão 22): com a sessão do admin, ninguém aponta o servidor para um seu e leva a senha de app."""
    for campo in ({"smtp_servidor": "smtp.example.com"}, {"smtp_porta": 465}, {"smtp_usuario": "outro@example.com"},
                  {"email_para": "outro@example.com"}):
        with pytest.raises(ValueError, match="senha de app de novo"):
            email_envio.validar(campo)
    assert email_envio.validar({"email_para": "outro@example.com", "smtp_senha": "nova senha"})["EMAIL_PARA"] == "outro@example.com"
