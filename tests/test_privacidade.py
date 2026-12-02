"""Regra do usuário: NUNCA dados privados no git. Testa a guarda (.githooks/privacidade.py)
e varre tudo o que está versionado."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("privacidade", RAIZ / ".githooks" / "privacidade.py")
priv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(priv)

ARROBA = "@"  # montado em tempo de execução: o próprio teste não pode conter e-mail/caminho real
TERMO = "fulano.teste.privado" + ARROBA + "exemplo-pessoal.com.br"  # dado privado FICTÍCIO
OUTRO = "alguem" + ARROBA + "empresa.com"
CAMINHO = "C:" + chr(92) + "Users" + chr(92) + "fulano" + chr(92) + ".venvs"


def test_bloqueia_arquivos_de_segredo():
    for nome in (".env", "config/.env.local", "credentials.json", "token.json", "chave.pem", "dados_app/acesso.db",
                 "x/acesso.db-wal", "banco.sqlite3", "dados_app/primeiro-acesso.txt", "dados_app/qualquer.json"):
        assert priv.verificar_arquivo(nome, b"x=1", [])
    assert priv.verificar_arquivo(".env.example", b"SEC_USER_AGENT=Seu Nome seu@email.com", []) == []


def test_bloqueia_dado_privado_mesmo_em_codigo_de_terceiros():
    assert priv.verificar_arquivo("README.md", f"contato {TERMO}".encode(), [TERMO])
    assert priv.verificar_arquivo("referencias/x/README.md", f"contato {TERMO}".encode(), [TERMO])


def test_emails_e_caminhos():
    assert priv.verificar_arquivo("doc.md", f"fale com {OUTRO}".encode(), [])
    assert priv.verificar_arquivo("doc.md", b"use seu@email.com ou you@example.com", []) == []
    assert priv.verificar_arquivo("doc.md", b"Co-Authored-By: Claude <noreply@anthropic.com>", []) == []
    assert priv.verificar_arquivo("referencias/lib/a.py", f"autor: {OUTRO}".encode(), []) == []
    assert priv.verificar_arquivo("doc.md", f"venv em {CAMINHO}".encode(), [])
    assert priv.verificar_arquivo("doc.md", b"venv em %USERPROFILE%\\.venvs ou C:\\Users\\<voce>", []) == []


def test_binario_so_checa_o_nome():
    assert priv.verificar_arquivo("img.png", b"\x89PNG\x00\x00" + TERMO.encode(), [TERMO]) == []


def test_nada_privado_no_que_esta_versionado():
    dentro = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=RAIZ, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")  # o caminho tem "Á": não usar cp1252
    if dentro.returncode != 0 or Path(dentro.stdout.strip()).resolve() != RAIZ:
        pytest.skip("projeto ainda não é um repositório git próprio")
    assert priv.main(["--tudo"]) == 0


def test_identidade_do_commit():
    ok = {"autor": "Dev <dev" + ARROBA + "analise-grafica.invalid> 1700000000 -0300"}
    assert priv.verificar_identidade(ok, [TERMO]) == []
    pessoal = {"autor": f"Fulano <{TERMO}> 1700000000 -0300"}
    assert priv.verificar_identidade(pessoal, [TERMO])          # é um dado privado conhecido
    assert priv.verificar_identidade({"committer": f"X <{OUTRO}> 1 +0000"}, [])  # e-mail real qualquer


def test_push_confere_commits_ja_feitos():
    dentro = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RAIZ, capture_output=True, text=True)
    if dentro.returncode != 0:
        pytest.skip("sem commits")
    head = dentro.stdout.strip()
    assert priv.commits_do_push([f"refs/heads/x {priv.ZERO} refs/heads/x {priv.ZERO}"]) == []  # apagar ref
    assert priv.verificar_commit(head, priv.termos_privados()) == []
