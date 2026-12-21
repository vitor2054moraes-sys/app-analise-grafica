"""Sessão 27: "o cliente escolhe se quer ou não receber e o que receber". Cada pessoa recebe SÓ os próprios alertas, no
e-mail da própria conta, só se o administrador liberou, só depois de ligar E confirmar o endereço com o código, só os
tipos que escolheu e só avisos de depois do consentimento. Sem internet: o servidor SMTP é falso (o de test_email.py)."""
import re
import smtplib
import time

import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica import alertas_email as ae
from analisegrafica import ambiente, email_envio
from analisegrafica.acesso import alertas as ac
from analisegrafica.acesso import auditoria, banco, carteira, contas
from analisegrafica.acesso import preferencias_email as pe
from analisegrafica.api.app import criar_app
from test_email import CONTA, SmtpFalso, smtp  # noqa: F401 — a fixture `smtp` vem daqui

EMAIL_CLIENTE = "cliente@example.com"


@pytest.fixture
def liberado(smtp):  # noqa: F811
    ambiente.gravar({**CONTA, "EMAIL_CLIENTES": "1"})
    yield smtp
    ambiente.gravar({k: None for k in email_envio.CHAVES})


@pytest.fixture
def cliente(liberado):
    criar_conta("admin")
    uid = criar_conta("cliente", email=EMAIL_CLIENTE, nome="Cliente Teste")
    cli = logar(TestClient(criar_app(aquecer=False)), EMAIL_CLIENTE)
    cid = carteira.criar(uid, "Minha")["id"]
    carteira.adicionar(uid, cid, "NVDA")
    return cli, uid, cid


def _mensagens():
    return [m for s in SmtpFalso.instancias for m in s.mensagens]


def _texto(msg) -> str:
    return msg.get_body(preferencelist=("plain",)).get_content()


def _codigo_enviado() -> str:
    msg = _mensagens()[-1]
    assert msg["To"] == EMAIL_CLIENTE and "código" in msg["Subject"]
    return re.search(r"\b(\d{6})\b", _texto(msg)).group(1)


def _aviso_preco(uid: str, cid: str, valor: float = 110.0) -> None:
    ac.criar_preco(uid, cid, "NVDA", valor, "sobe")
    regra = next(r for r in ac.para_avaliar() if r["usuario_id"] == uid and r["tipo"] == "preco" and r["valor"] == valor)
    assert ac.disparar_preco(regra, "NVDA", "2026-12-01", valor + 1, "subiu_ate")


def _aviso_media(uid: str, cid: str, periodo: int = 200, ts_ms: int | None = None) -> None:
    regra = ac.criar(uid, cid, [periodo])["regras"]
    regra = next(r for r in regra if r["periodo"] == periodo)
    assert ac.registrar_disparo(uid, regra, "NVDA", "2026-12-01", 150.0, 149.3, "tocou_de_cima", ts_ms=ts_ms)


def _ligar_e_confirmar(cli, tipos=("preco",)) -> dict:
    r = cli.put("/api/conta/alertas-email", json={"ligado": True, "tipos": list(tipos)}, headers=APP)
    assert r.status_code == 200, r.text
    assert r.json()["aguardando_codigo"] is True and r.json()["confirmado"] is False
    r = cli.post("/api/conta/alertas-email/confirmar", json={"codigo": _codigo_enviado()}, headers=APP)
    assert r.status_code == 200, r.text
    return r.json()


def test_cliente_liga_confirma_e_recebe_so_o_que_escolheu(cliente):
    cli, uid, cid = cliente
    e = cli.get("/api/conta/alertas-email").json()
    assert (e["ligado"], e["liberado"], e["confirmado"], e["admin"]) == (False, True, False, False)
    assert e["tipos"] == ["preco", "media", "regiao", "sr", "medo", "rastreador"]          # padrão: tudo marcado, mas desligado
    _aviso_media(uid, cid, 21, ts_ms=int((time.time() - 120) * 1000))              # de ANTES do consentimento
    e = _ligar_e_confirmar(cli, tipos=["preco"])
    assert e["ligado"] and e["confirmado"] and e["tipos"] == ["preco"]
    SmtpFalso.instancias.clear()
    _aviso_preco(uid, cid)
    _aviso_media(uid, cid, 200)                                                     # tipo que ele NÃO escolheu
    assert ae.enviar_pendentes() == {"enviados": 1}
    msgs = _mensagens()
    assert len(msgs) == 1 and msgs[0]["To"] == EMAIL_CLIENTE
    texto = _texto(msgs[0])
    assert "NVDA subiu até o seu preço-alvo de US$ 110,00 (preço US$ 111,00)" in texto
    assert "MM200" not in texto and "MM21" not in texto
    assert "Alertas → Receber por e-mail" in texto and "não é recomendação" in texto
    assert ae.enviar_pendentes() == {"enviados": 0, "motivo": "nada novo"}
    assert cli.get("/api/conta/alertas-email").json()["envios_hoje"] == 1
    # auditoria sem endereço nem código; exportação LGPD com a escolha
    with banco.conexao() as c:
        detalhes = " ".join(r["detalhe"] for r in c.execute("SELECT detalhe FROM auditoria"))
    assert EMAIL_CLIENTE not in detalhes and auditoria.verificar_cadeia()["integra"] is True
    dados = contas.meus_dados(uid)["alertas_por_email"]
    assert dados["ligado"] is True and dados["tipos"] == ["Preço-alvo"] and dados["consentimento_desde"]
    assert EMAIL_CLIENTE not in str(dados)


def test_sem_confirmar_ou_sem_o_admin_liberar_nada_sai(cliente):
    cli, uid, cid = cliente
    cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP)        # ligou mas não digitou o código
    SmtpFalso.instancias.clear()
    _aviso_preco(uid, cid)
    assert ae.enviar_pendentes()["enviados"] == 0 and not _mensagens()
    assert cli.post("/api/conta/alertas-email/confirmar", json={"codigo": "000000"}, headers=APP).status_code == 422
    # o administrador desliga a liberação: nem com tudo confirmado sai
    cli.put("/api/conta/alertas-email", json={"ligado": False}, headers=APP)
    _ligar_e_confirmar(cli)
    ambiente.gravar({"EMAIL_CLIENTES": None})
    SmtpFalso.instancias.clear()
    _aviso_preco(uid, cid, 120)
    assert ae.enviar_pendentes() == {"enviados": 0, "motivo": "desligado"} and not _mensagens()
    e = cli.get("/api/conta/alertas-email").json()
    assert e["liberado"] is False
    cli.put("/api/conta/alertas-email", json={"ligado": False}, headers=APP)
    assert cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP).status_code == 422


def test_codigo_tem_tentativas_e_limite_por_hora(cliente):
    cli, uid, _ = cliente
    cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP)
    certo = _codigo_enviado()
    errado = "111111" if certo != "111111" else "222222"
    for _ in range(pe.CODIGO_TENTATIVAS):
        assert cli.post("/api/conta/alertas-email/confirmar", json={"codigo": errado}, headers=APP).status_code == 422
    r = cli.post("/api/conta/alertas-email/confirmar", json={"codigo": certo}, headers=APP)
    assert r.status_code == 422 and "código novo" in r.json()["erro"]               # esgotou: nem o certo vale
    assert cli.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 200     # 2º código da hora
    assert cli.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 200     # 3º
    assert cli.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 429     # 4º: espere
    r = cli.post("/api/conta/alertas-email/confirmar", json={"codigo": _codigo_enviado()}, headers=APP)
    assert r.status_code == 200 and r.json()["confirmado"] is True                    # o último código vale


def test_limpeza_do_limitador_de_login_nao_zera_os_codigos_da_hora(cliente, monkeypatch):
    """Achado da auditoria de segurança (sessão 44): a limpeza do limite de login apagava da tabela `tentativas` TUDO o
    que tinha mais de 10 min, inclusive os pedidos de código (janela de 1 h). Bastava alguém tentar entrar para o
    limite de 3 códigos por hora virar 3 a cada 10 min (mais e-mails pelo SMTP do admin e mais palpites no código)."""
    cli, uid, _ = cliente
    cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP)       # 1º código da hora
    assert cli.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 200
    assert cli.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 200
    assert cli.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 429
    base = time.time()   # daqui em diante direto no caso de uso: com o relógio adiantado a sessão HTTP já teria expirado
    for minutos, barrado in ((11, True), (59, True), (61, False)):
        monkeypatch.setattr(contas, "_agora", lambda m=minutos: base + m * 60)
        monkeypatch.setattr(pe, "_agora", lambda m=minutos: base + m * 60)
        contas._checar_limites("127.0.0.1", "outra-pessoa@example.com")           # alguém tenta entrar: limpa o velho
        if barrado:
            with pytest.raises(pe.MuitosCodigos):
                pe.novo_codigo(uid)
        else:
            assert pe.novo_codigo(uid)[1] == EMAIL_CLIENTE                         # passada 1 h, a janela abre de novo


def test_desligar_para_na_hora_e_religar_nao_pede_codigo_de_novo(cliente):
    cli, uid, cid = cliente
    _ligar_e_confirmar(cli)
    cli.put("/api/conta/alertas-email", json={"ligado": False}, headers=APP)
    _aviso_preco(uid, cid, 101)                          # enquanto estava desligado: não vai nem depois de religar
    SmtpFalso.instancias.clear()
    assert ae.enviar_pendentes()["enviados"] == 0
    time.sleep(1.1)                                      # `desde` tem precisão de segundos
    e = cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP).json()
    assert e["confirmado"] is True and e["aguardando_codigo"] is False and not _mensagens()   # nada de código novo
    assert ae.enviar_pendentes()["enviados"] == 0
    _aviso_preco(uid, cid, 102)
    assert ae.enviar_pendentes() == {"enviados": 1}


def test_email_da_conta_mudou_ou_conta_desativada_nao_recebe(cliente):
    cli, uid, cid = cliente
    _ligar_e_confirmar(cli)
    assert [d["uid"] for d in pe.clientes_para_envio()] == [uid]
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET email = 'novo@example.com' WHERE id = ?", (uid,))
    assert pe.clientes_para_envio() == [] and pe.ver(uid)["confirmado"] is False    # precisa confirmar o novo
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET email = ?, ativo = 0 WHERE id = ?", (EMAIL_CLIENTE, uid))
    assert pe.clientes_para_envio() == []


def test_limite_por_dia_por_pessoa(cliente):
    cli, uid, cid = cliente
    _ligar_e_confirmar(cli)
    with banco.transacao() as c:
        c.execute("UPDATE alertas_email_pref SET dia_envios = ?, n_envios = ? WHERE usuario_id = ?",
                  (pe.hoje(), pe.LIMITE_DIA, uid))
    _aviso_preco(uid, cid)
    assert ae.enviar_pendentes()["enviados"] == 0                # fica no app; amanhã a contagem recomeça


def test_endereco_recusado_nao_para_os_outros_e_desliga_depois_de_varias(cliente, monkeypatch):
    cli, uid, cid = cliente
    _ligar_e_confirmar(cli)
    ambiente.gravar({"EMAIL_ALERTAS": "1"})                       # o administrador também recebe os dele
    admin = next(u["id"] for u in contas.listar_usuarios() if u["papel"] == "admin")
    original = SmtpFalso.send_message

    def recusa_o_cliente(self, msg):
        if msg["To"] == EMAIL_CLIENTE:
            raise smtplib.SMTPRecipientsRefused({EMAIL_CLIENTE: (550, b"no such user")})
        return original(self, msg)

    monkeypatch.setattr(SmtpFalso, "send_message", recusa_o_cliente)
    acid = carteira.criar(admin, "Do admin")["id"]
    carteira.adicionar(admin, acid, "NVDA")
    for i in range(pe.FALHAS_DESLIGA):
        SmtpFalso.instancias.clear()
        _aviso_preco(uid, cid, 200 + i)
        _aviso_preco(admin, acid, 300 + i)
        assert ae.enviar_pendentes() == {"enviados": 1}          # o do admin foi; o do cliente voltou para a fila
        assert [m["To"] for m in _mensagens()] == [CONTA["EMAIL_PARA"]]
    e = cli.get("/api/conta/alertas-email").json()
    assert e["ligado"] is False and "recusou" in e["ultimo_erro"]   # desligou e a tela mostra o motivo


def test_admin_escolhe_os_tipos_e_liga_pela_configuracao(cli_admin, smtp):  # noqa: F811
    ambiente.gravar({**CONTA, "EMAIL_ALERTAS": "1"})
    admin = next(u["id"] for u in contas.listar_usuarios() if u["papel"] == "admin")
    e = cli_admin.put("/api/conta/alertas-email", json={"ligado": False, "tipos": ["preco"]}, headers=APP).json()
    assert e["admin"] is True and e["ligado"] is True and e["tipos"] == ["preco"]   # liga/desliga dele é na Configuração
    cid = carteira.criar(admin, "Minha")["id"]
    carteira.adicionar(admin, cid, "NVDA")
    _aviso_media(admin, cid, 200)
    _aviso_preco(admin, cid)
    assert ae.enviar_pendentes() == {"enviados": 1}
    texto = _texto(_mensagens()[0])
    assert "preço-alvo" in texto and "MM200" not in texto
    assert cli_admin.post("/api/conta/alertas-email/codigo", headers=APP).status_code == 422   # admin não usa código
    ambiente.gravar({k: None for k in email_envio.CHAVES})


def test_configuracao_libera_os_clientes(cli_admin, cli_cliente, smtp):  # noqa: F811
    ambiente.gravar(CONTA)
    r = cli_admin.put("/api/config", json={"email_clientes": True}, headers=APP)
    assert r.status_code == 200 and r.json()["email"]["clientes"] is True and ae.clientes_liberados()
    assert cli_cliente.put("/api/config", json={"email_clientes": False}, headers=APP).status_code == 403
    r = cli_admin.put("/api/config", json={"remover": ["EMAIL_CLIENTES"]}, headers=APP)
    assert r.json()["email"]["clientes"] is False
    ambiente.gravar({k: None for k in email_envio.CHAVES})


def test_codigo_que_nao_saiu_nao_fica_valendo(cliente):
    cli, uid, _ = cliente
    SmtpFalso.recusa_login = True
    r = cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP)
    assert r.status_code == 502 and "SENHA" not in r.json()["erro"]       # nada da configuração do admin para o cliente
    e = cli.get("/api/conta/alertas-email").json()
    assert e["ligado"] is True and e["aguardando_codigo"] is False      # pode pedir outro código depois
    SmtpFalso.recusa_login = False


def test_tarefa_do_windows_confere_quando_algum_cliente_ligou(cliente, monkeypatch):
    from analisegrafica import __main__ as cli_mod
    from analisegrafica.api import servicos_alertas, servicos_rastreador
    chamadas = []
    monkeypatch.setattr(servicos_alertas, "avaliar_uma_vez", lambda: chamadas.append("alertas"))
    monkeypatch.setattr(servicos_rastreador, "avaliar_salvos", lambda: chamadas.append("rastreadores"))
    cli, uid, cid = cliente
    assert cli_mod._alertas_com_o_app_fechado() == [] and chamadas == []     # ninguém ligou
    _ligar_e_confirmar(cli)
    _aviso_preco(uid, cid)
    assert cli_mod._alertas_com_o_app_fechado() == ["alertas por e-mail (1)"]
    assert chamadas == ["alertas", "rastreadores"]


def test_excluir_a_conta_leva_a_escolha_junto(cliente):
    cli, uid, _ = cliente
    _ligar_e_confirmar(cli)
    with banco.transacao() as c:
        c.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
    with banco.conexao() as c:
        assert c.execute("SELECT COUNT(*) FROM alertas_email_pref").fetchone()[0] == 0


def test_religar_sem_nenhum_tipo_volta_para_todos(cliente):
    cli, uid, _ = cliente
    assert cli.put("/api/conta/alertas-email", json={"tipos": []}, headers=APP).json()["tipos"] == []   # desligado: pode
    e = cli.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP).json()
    assert e["ligado"] is True and e["tipos"] == list(pe.CATEGORIAS)
    assert cli.put("/api/conta/alertas-email", json={"tipos": []}, headers=APP).status_code == 422      # ligado: não
