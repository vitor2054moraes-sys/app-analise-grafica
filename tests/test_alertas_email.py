"""Alertas por e-mail (sessão 26): só os do ADMINISTRADOR, só com a opção ligada, um e-mail por rodada, cada aviso uma
vez (mesmo com dois processos), falha volta para a fila com espera, e nada de endereço na auditoria. Sem internet: o
servidor SMTP é falso (o mesmo de test_email.py)."""
import time

import pytest

from conftest import APP, criar_conta
from analisegrafica import alertas_email as ae
from analisegrafica import ambiente, email_envio
from analisegrafica.acesso import preferencias_email as pe
from analisegrafica.acesso import alertas as ac
from analisegrafica.acesso import auditoria, banco, carteira, rastreadores
from test_email import CONTA, SmtpFalso, smtp  # noqa: F401 — a fixture `smtp` vem daqui


@pytest.fixture
def ligado(smtp):  # noqa: F811
    ambiente.gravar({**CONTA, "EMAIL_ALERTAS": "1"})
    yield smtp
    ambiente.gravar({k: None for k in email_envio.CHAVES})


def _aviso(uid: str, ticker="NVDA", nome_carteira="Longo prazo", tipo="simples", periodo=200, como="tocou_de_cima",
           dia="2026-12-01", ts_ms=None, faixa=None) -> None:
    cid = carteira.criar(uid, nome_carteira)["id"] if not isinstance(nome_carteira, dict) else nome_carteira["id"]
    regra = ac.criar(uid, cid, [periodo], tipo=tipo)["regras"][0]
    assert ac.registrar_disparo(uid, regra, ticker, dia, 150.0, 149.3, como, ts_ms=ts_ms, faixa=faixa)


def _texto(msg) -> str:
    return msg.get_body(preferencelist=("plain",)).get_content()


def test_desligado_nao_manda_nada(smtp):  # noqa: F811
    ambiente.gravar(CONTA)                       # conta configurada, mas a opção dos alertas desligada
    _aviso(criar_conta("admin"))
    assert ae.enviar_pendentes() == {"enviados": 0, "motivo": "desligado"} and not SmtpFalso.instancias
    ambiente.gravar({k: None for k in email_envio.CHAVES})
    ambiente.gravar({"EMAIL_ALERTAS": "1"})      # ligada, mas sem conta de e-mail: também não
    assert not ae.ligado()


def test_um_email_por_rodada_e_cada_aviso_uma_vez(ligado):
    uid = criar_conta("admin")
    _aviso(uid, "NVDA")
    _aviso(uid, "BTC-USD", nome_carteira="Cripto", tipo="sr", periodo=6, como="cruzou_para_cima")
    _aviso(uid, "AAPL", nome_carteira="Regiões", tipo="regiao", periodo=3, como="tocou_de_baixo", faixa=(140.0, 145.5))
    r = rastreadores.criar(uid, "Fechou alto", "fechamento > 0", "acoes", "1d")
    assert rastreadores.registrar_avisos({**r, "usuario_id": uid}, [{"ticker": "MSFT", "barra": "2026-12-01", "preco": 412.5}])
    assert ae.enviar_pendentes() == {"enviados": 4}
    msgs = [m for s in SmtpFalso.instancias for m in s.mensagens]
    assert len(msgs) == 1                                             # UM e-mail com os 4 avisos
    texto = _texto(msgs[0])
    assert "app — 4 alertas" in msgs[0]["Subject"] and msgs[0]["To"] == CONTA["EMAIL_PARA"]
    assert "NVDA chegou à MM200 vindo de cima (média US$ 150,00; preço US$ 149,30)" in texto
    assert "BTC-USD rompeu a resistência para cima (pivôs de 6 meses" in texto
    assert "AAPL chegou à região de liquidez (3m) vindo de baixo (região US$ 140,00 – 145,50" in texto
    assert "MSFT começou a passar em “Fechou alto”" in texto and "Carteira “Longo prazo”:" in texto
    assert "não é recomendação" in texto                              # o rodapé de sempre
    assert ae.enviar_pendentes() == {"enviados": 0, "motivo": "nada novo"}    # não manda de novo


def test_alertas_de_cliente_nunca_saem_do_app(ligado):
    criar_conta("admin")
    _aviso(criar_conta("cliente", email="cliente@example.com", nome="Cliente"), "TSLA")
    assert ae.enviar_pendentes()["enviados"] == 0 and not SmtpFalso.instancias


def test_aviso_antigo_nao_vai_ao_ligar_a_opcao(ligado):
    uid = criar_conta("admin")
    _aviso(uid, "NVDA", ts_ms=int((time.time() - 3 * 86400) * 1000))   # de 3 dias atrás
    assert ae.enviar_pendentes()["enviados"] == 0


def test_falha_volta_para_a_fila_com_espera_e_sem_endereco_na_auditoria(ligado):
    uid = criar_conta("admin")
    _aviso(uid)
    SmtpFalso.recusa_login = True
    agora = time.time()
    r = ae.enviar_pendentes(agora)
    assert r["enviados"] == 0 and "SENHA DE APP" in r["motivo"]
    assert ae.enviar_pendentes(agora + 60)["motivo"].startswith("o último envio falhou")   # espera antes de tentar
    SmtpFalso.recusa_login = False
    assert ae.enviar_pendentes(agora + ae.ESPERA_FALHA_MIN * 60 + 1) == {"enviados": 1}    # o aviso não se perdeu
    with banco.conexao() as c:
        detalhes = [x["detalhe"] for x in c.execute("SELECT detalhe FROM auditoria WHERE evento LIKE 'email_%'")]
    assert any(d.startswith("alertas: 1") for d in detalhes)
    assert not any(CONTA["EMAIL_PARA"] in d or CONTA["SMTP_USUARIO"] in d for d in detalhes)
    assert auditoria.verificar_cadeia()["integra"] is True


def test_dois_processos_ao_mesmo_tempo_nao_duplicam(ligado):
    uid = criar_conta("admin")
    _aviso(uid)
    agora = time.time()
    token, alertas, _ = ae._reservar(agora, uid, list(pe.CATEGORIAS))   # um processo reservou e ainda está enviando
    assert len(alertas) == 1
    assert ae.enviar_pendentes(agora)["enviados"] == 0       # o outro não pega o mesmo aviso
    # o primeiro processo morreu sem concluir: depois do prazo a reserva vence e o aviso vai
    assert ae.enviar_pendentes(agora + ae.RESERVA_VENCE_S + 1) == {"enviados": 1}
    with banco.conexao() as c:
        estados = {r["email_em"] for r in c.execute("SELECT email_em FROM alertas_disparos")}
    assert token not in estados and None not in estados


def test_tela_liga_e_desliga_e_nunca_devolve_o_endereco(cli_admin, smtp):  # noqa: F811
    ambiente.gravar(CONTA)
    r = cli_admin.put("/api/config", json={"email_alertas": True}, headers=APP)   # não é mudança de destino: sem senha
    assert r.status_code == 200 and r.json()["email"]["alertas"] is True
    assert CONTA["EMAIL_PARA"] not in r.text and CONTA["SMTP_USUARIO"] not in r.text
    assert ambiente.ler("EMAIL_ALERTAS") == "1" and ae.ligado()
    r = cli_admin.put("/api/config", json={"email_alertas": False}, headers=APP)
    assert r.json()["email"]["alertas"] is False and not ae.ligado()
    ambiente.gravar({k: None for k in email_envio.CHAVES})


def test_aviso_de_privacidade_fala_dos_alertas_por_email():
    from analisegrafica.acesso import aviso, contas
    texto = aviso.obter()["markdown"]
    assert contas.AVISO_VERSAO >= "2026-12-01" and "Alertas por e-mail" in texto
    assert "NUNCA vão para o e-mail de outra" in texto                     # sessão 27: cada um só os próprios


def test_banco_antigo_ganha_a_coluna(tmp_path, monkeypatch):
    import sqlite3
    caminho = tmp_path / "velho.db"
    con = sqlite3.connect(caminho)
    con.executescript("CREATE TABLE alertas_disparos (id INTEGER PRIMARY KEY, usuario_id TEXT, ticker TEXT, ts INTEGER);"
                      "CREATE TABLE rastreador_avisos (id INTEGER PRIMARY KEY, usuario_id TEXT, ts INTEGER);")
    con.close()
    con = sqlite3.connect(caminho)
    banco._migrar_email_dos_avisos(con)
    banco._migrar_email_dos_avisos(con)                     # duas vezes: não quebra
    for t in ("alertas_disparos", "rastreador_avisos"):
        assert "email_em" in {r[1] for r in con.execute(f"PRAGMA table_info({t})")}
    con.close()


def test_tarefa_do_windows_confere_e_manda_so_com_a_opcao_ligada(smtp, monkeypatch):  # noqa: F811
    from analisegrafica import __main__ as cli
    from analisegrafica.api import servicos_alertas, servicos_rastreador
    chamadas = []
    monkeypatch.setattr(servicos_alertas, "avaliar_uma_vez", lambda: chamadas.append("alertas"))
    monkeypatch.setattr(servicos_rastreador, "avaliar_salvos", lambda: chamadas.append("rastreadores"))
    uid = criar_conta("admin")
    _aviso(uid)
    assert cli._alertas_com_o_app_fechado() == [] and chamadas == []      # desligado: nem consulta a rede
    ambiente.gravar({**CONTA, "EMAIL_ALERTAS": "1"})
    assert cli._alertas_com_o_app_fechado() == ["alertas por e-mail (1)"]
    assert chamadas == ["alertas", "rastreadores"]
    ambiente.gravar({k: None for k in email_envio.CHAVES})
