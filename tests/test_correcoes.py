"""Sessão 07 — correções de segurança 1 a 9 (lista de 17/11/2026). Sem internet."""
import sqlite3

from conftest import SENHA, criar_conta
from analisegrafica import ambiente, locais
from analisegrafica.acesso import banco, contas


# ------------------------------------------------------------------ 1. dados fora do OneDrive
def test_pasta_local_fica_fora_do_projeto_sincronizado():
    assert locais.RAIZ not in locais.PASTA.parents and locais.PASTA != locais.RAIZ
    assert "OneDrive" not in str(locais.PASTA)


def test_migra_banco_da_pasta_antiga_com_conferencia(tmp_path, monkeypatch):
    antiga = tmp_path / "projeto" / "dados_app"
    monkeypatch.setattr(banco, "CAMINHO", antiga / "acesso.db")
    uid = criar_conta(fator=False)
    contas.login("admin@example.com", SENHA)
    (antiga / "primeiro-acesso.txt").write_text("codigo", encoding="utf-8")
    nova = tmp_path / "local" / "acesso.db"
    monkeypatch.setattr(banco, "CAMINHO", nova)
    r = banco.migrar_da_pasta_antiga(antiga)
    assert r["migrado"] and r["integra"] and r["linhas"]["usuarios"] == 1 and r["linhas"]["sessoes"] == 1
    assert not antiga.exists()                                   # a cópia sincronizada some
    assert (nova.parent / "primeiro-acesso.txt").read_text(encoding="utf-8") == "codigo"
    from analisegrafica.acesso import auditoria
    assert auditoria.arquivo_chave().exists() and auditoria.verificar_cadeia()["integra"] is True  # a chave veio junto
    with sqlite3.connect(nova) as c:
        assert c.execute("SELECT id FROM usuarios").fetchone()[0] == uid
    assert banco.migrar_da_pasta_antiga(antiga) is None          # nada mais a migrar


def test_migracao_nao_sobrescreve_banco_local(tmp_path, monkeypatch):
    antiga = tmp_path / "antiga"
    monkeypatch.setattr(banco, "CAMINHO", antiga / "acesso.db")
    criar_conta(email="velho@example.com", fator=False)
    monkeypatch.setattr(banco, "CAMINHO", tmp_path / "local" / "acesso.db")
    criar_conta(email="novo@example.com", fator=False)
    assert banco.migrar_da_pasta_antiga(antiga) == {"conflito": True}
    assert (antiga / "acesso.db").exists()                       # o antigo fica intacto para decisão humana


def test_migra_env(tmp_path, monkeypatch):
    antigo = tmp_path / "projeto" / ".env"
    antigo.parent.mkdir()
    falsa = "x" * 12  # valor sem entropia, montado aqui: o gitleaks (corretamente) barra chave com cara de real
    antigo.write_text(f"VIRUSTOTAL_API_KEY={falsa}\n", encoding="utf-8")
    assert ambiente.migrar_env(antigo) is True
    assert not antigo.exists() and ambiente.ler("VIRUSTOTAL_API_KEY") == falsa
    assert ambiente.migrar_env(antigo) is False


# ------------------------------------------------------------------ 3. auditoria assinada com chave fora do banco
def _linhas():
    with sqlite3.connect(banco.CAMINHO) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute("SELECT * FROM auditoria ORDER BY id")]


def test_chave_da_auditoria_fica_fora_do_banco_e_cifrada():
    from analisegrafica.acesso import auditoria, cofre

    criar_conta(fator=False)
    contas.login("admin@example.com", SENHA)
    arq = auditoria.arquivo_chave()
    assert arq.exists() and arq.parent == banco.CAMINHO.parent
    bruto = arq.read_bytes()
    assert len(cofre.abrir(bruto)) == 32 and cofre.abrir(bruto) not in bruto   # gravada cifrada (DPAPI)
    assert auditoria.verificar_cadeia()["integra"] is True


def test_quem_so_tem_o_banco_nao_consegue_refazer_a_cadeia():
    """Atacante altera um evento e recalcula a cadeia inteira SEM a chave (como dava antes): é pego."""
    from analisegrafica.acesso import auditoria

    criar_conta(fator=False)
    for _ in range(3):
        contas.login("admin@example.com", SENHA)
    linhas = _linhas()
    linhas[1]["evento"] = "logout"
    anterior = linhas[0]["hash_anterior"]
    with sqlite3.connect(banco.CAMINHO) as c:
        for ln in linhas:
            novo = auditoria._hash_legado(anterior, ln)
            c.execute("UPDATE auditoria SET evento = ?, hash_anterior = ?, hash = ? WHERE id = ?",
                      (ln["evento"], anterior, novo, ln["id"]))
            anterior = novo
    v = auditoria.verificar_cadeia()
    assert v["integra"] is False and v["quebra_em"] == linhas[0]["id"]


def test_cadeia_antiga_integra_e_reassinada_e_a_quebrada_nao():
    from analisegrafica.acesso import auditoria

    criar_conta(fator=False)
    contas.login("admin@example.com", SENHA)

    def para_legado(adulterar: bool):
        linhas = _linhas()
        anterior = auditoria.GENESE
        with sqlite3.connect(banco.CAMINHO) as c:
            for ln in linhas:
                novo = auditoria._hash_legado(anterior, ln)
                c.execute("UPDATE auditoria SET hash_anterior = ?, hash = ? WHERE id = ?", (anterior, novo, ln["id"]))
                anterior = novo
            if adulterar:
                c.execute("UPDATE auditoria SET detalhe = 'mexido' WHERE id = ?", (linhas[-1]["id"],))
            c.execute("DELETE FROM meta WHERE chave = 'auditoria_formato'")

    para_legado(adulterar=False)
    assert auditoria.verificar_cadeia()["integra"] is True        # migrou: agora assinada
    para_legado(adulterar=True)
    assert auditoria.verificar_cadeia()["integra"] is False       # quebrada: a evidência fica


# ------------------------------------------------------------------ 4. backup do banco de contas
def test_backup_e_restauracao_ida_e_volta():
    from analisegrafica.acesso import auditoria

    uid = criar_conta(fator=False)
    contas.login("admin@example.com", SENHA)
    r = contas.backup_se_preciso(0, uid)
    assert r["feito"] and r["integra"] and r["linhas"]["usuarios"] == 1
    pasta = banco.pasta_backups() / r["nome"]
    assert (pasta / "acesso.db").exists() and (pasta / "chave-auditoria.dpapi").exists()
    assert contas.backup_se_preciso()["feito"] is False            # recente: não refaz sozinho
    with banco.transacao() as c:                                   # "acidente": a conta some
        c.execute("DELETE FROM usuarios")
    volta = banco.restaurar(pasta)
    assert volta["restaurado"] and volta["anterior_guardado_em"]
    with sqlite3.connect(banco.CAMINHO) as c:
        assert c.execute("SELECT id FROM usuarios").fetchone()[0] == uid
    assert auditoria.verificar_cadeia()["integra"] is True


def test_backup_guarda_so_as_mais_recentes(monkeypatch):
    criar_conta(fator=False)
    monkeypatch.setattr(banco, "MANTER_BACKUPS", 3)
    for _ in range(5):
        banco.fazer_backup()
    assert len(banco.listar_backups()) == 3


def test_rotas_de_backup_so_para_admin(cli_admin, cli_cliente):
    from conftest import APP

    assert cli_cliente.get("/api/admin/backups").status_code == 403
    assert cli_admin.post("/api/admin/backups", headers=APP).json()["feito"] is True
    assert len(cli_admin.get("/api/admin/backups").json()["backups"]) == 1


# ------------------------------------------------------------------ 5. inatividade de verdade
def test_consulta_automatica_nao_segura_a_sessao(monkeypatch):
    import time

    criar_conta("cliente", email="cliente@example.com")
    token, _ = contas.login("cliente@example.com", SENHA)
    t0 = time.time()
    ocio = contas.OCIOSIDADE["cliente"]
    for passo in range(1, 6):  # a tela consulta sozinha a cada ~10 min, mas ninguém mexe
        monkeypatch.setattr(contas, "_agora", lambda p=passo: t0 + p * ocio / 3)
        if contas.validar(token, atividade=False) is None:
            break
    assert passo <= 4, "consultas automáticas mantiveram a sessão viva"

    token, _ = contas.login("cliente@example.com", SENHA)
    t0 = contas._agora()
    for passo in range(1, 6):  # agora com uso real: continua viva
        monkeypatch.setattr(contas, "_agora", lambda p=passo: t0 + p * ocio / 3)
        assert contas.validar(token, atividade=True) is not None


def test_cabecalho_de_fundo_pela_api(cli_cliente, monkeypatch):
    import time

    t0 = time.time()
    ocio = contas.OCIOSIDADE["cliente"]
    monkeypatch.setattr(contas, "_agora", lambda: t0 + ocio * 0.6)
    assert cli_cliente.get("/api/auth/eu", headers={"X-Analise-Fundo": "1"}).status_code == 200
    monkeypatch.setattr(contas, "_agora", lambda: t0 + ocio * 1.2)   # o fundo não renovou: caiu
    assert cli_cliente.get("/api/auth/eu").status_code == 401


# ------------------------------------------------------------------ 7. log com rotação
def test_log_roda_e_guarda_poucas_copias(tmp_path):
    from analisegrafica.logs import LogRotativo

    tmp_path = tmp_path / "logs"
    log = LogRotativo(tmp_path / "servidor.log", max_bytes=200, copias=3)
    for i in range(60):
        log.write(f"linha {i:03d} " + "x" * 20 + "\n")
    nomes = sorted(p.name for p in tmp_path.iterdir())
    assert nomes == ["servidor.log", "servidor.log.1", "servidor.log.2", "servidor.log.3"]
    assert all(p.stat().st_size <= 200 for p in tmp_path.iterdir())
    assert "linha 059" in (tmp_path / "servidor.log").read_text(encoding="utf-8")   # o mais novo fica
    assert log.isatty() is False   # o uvicorn pergunta isso ao decidir as cores


# ------------------------------------------------------------------ 8. segredo do 2º fator cifrado
def test_segredo_do_segundo_fator_fica_cifrado_e_o_antigo_e_migrado():
    import time

    from analisegrafica.acesso import cofre, totp

    uid = criar_conta(fator=False)
    seg = contas.totp_iniciar(uid)["segredo"]
    contas.totp_confirmar(uid, totp.codigo(seg, int(time.time() // 30)))
    with sqlite3.connect(banco.CAMINHO) as c:
        guardado = c.execute("SELECT totp_segredo FROM usuarios WHERE id = ?", (uid,)).fetchone()[0]
    assert cofre.protegido(guardado) and seg not in guardado and cofre.abrir_texto(guardado) == seg
    prox = totp.codigo(seg, int(time.time() // 30) + 1)
    assert contas.login("admin@example.com", SENHA, prox, "x")[1]["totp_ativo"]  # login segue funcionando

    with sqlite3.connect(banco.CAMINHO) as c:                     # simula o formato antigo (texto puro)
        c.execute("UPDATE usuarios SET totp_segredo = ? WHERE id = ?", (seg, uid))
    assert contas.cifrar_totp_antigos() == 1
    with sqlite3.connect(banco.CAMINHO) as c:
        assert cofre.protegido(c.execute("SELECT totp_segredo FROM usuarios").fetchone()[0])


# ------------------------------------------------------------------ 9. limite de tentativas justo e persistente
def test_ataque_a_um_email_nao_trava_os_outros_e_fica_gravado():
    import pytest

    criar_conta("cliente", email="cliente@example.com")
    for _ in range(contas.LIMITE_CONTA[0]):
        with pytest.raises(contas.ErroAcesso):
            contas.login("alvo@example.com", "senha errada qualquer", ip="127.0.0.1")
    with pytest.raises(contas.Bloqueado, match="para esta conta"):
        contas.login("alvo@example.com", "senha errada qualquer", ip="127.0.0.1")
    # do MESMO endereço, outra pessoa entra normalmente (antes, o limite era global)
    assert contas.login("cliente@example.com", SENHA, ip="127.0.0.1")[1]["email"] == "cliente@example.com"
    with sqlite3.connect(banco.CAMINHO) as c:                     # gravado no banco: sobrevive a reinício
        assert c.execute("SELECT COUNT(*) FROM tentativas").fetchone()[0] > 0
    with pytest.raises(contas.Bloqueado):                          # e continua valendo
        contas.login("alvo@example.com", "senha errada qualquer", ip="127.0.0.1")


# ------------------------------------------------------------------ sessão 15: o "teste intermitente" da sessão 13
def test_app_sobe_durante_o_build_do_frontend(tmp_path, monkeypatch):
    """O Vite esvazia web/dist enquanto compila: existia a pasta, mas não web/dist/assets, e criar_app() quebrava
    (StaticFiles conferia a pasta na montagem). Na sessão 13 isso derrubou um teste que monta o app 4 vezes, rodado junto
    com o build. Agora o app sobe e só /assets fica indisponível até o build terminar."""
    from fastapi.testclient import TestClient

    from analisegrafica.api import app as modulo

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
    monkeypatch.setattr(modulo, "WEB", dist)
    cli = TestClient(modulo.criar_app(aquecer=False), raise_server_exceptions=False)
    assert cli.get("/api/saude").json()["ok"] is True
    assert cli.get("/assets/index.js").status_code >= 400                       # ainda sem o build: erro, não queda
    (dist / "assets").mkdir()
    (dist / "assets" / "index.js").write_text("console.log(1)", encoding="utf-8")
    assert cli.get("/assets/index.js").status_code == 200                       # build terminou: serve sem reiniciar
