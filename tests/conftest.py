"""Isola o controle de acesso em TODO teste: banco de contas numa pasta temporária (nunca o
`dados_app/` real), scrypt barato (o padrão leva ~0,3 s por hash) e limite por endereço zerado."""
import secrets
from datetime import datetime, timezone

import pytest

from analisegrafica import ambiente
from analisegrafica.acesso import banco, contas, senhas

APP = {"X-Analise-App": "1"}
SENHA = "uma frase longa de teste 42"


@pytest.fixture(autouse=True)
def _acesso_isolado(tmp_path, monkeypatch):
    # nunca a pasta local de verdade (%LOCALAPPDATA%\AnaliseGrafica): banco e .env em pasta temporária
    monkeypatch.setattr(banco, "CAMINHO", tmp_path / "local" / "acesso.db")
    monkeypatch.setattr(ambiente, "PASTA", tmp_path / "local")
    ambiente._arquivo.cache_clear()
    monkeypatch.setattr(senhas, "N", 2 ** 10)
    monkeypatch.setattr(senhas, "_FALSO", None)
    contas.limpar_limites()
    yield
    contas.limpar_limites()


@pytest.fixture(autouse=True)
def _sem_cotacoes_da_rede(monkeypatch):
    """Sessão 15: as cotações em lote (screener do Yahoo) nunca saem para a rede nos testes; quem quiser testá-las troca
    `valor_mercado._pagina`. Sem página, o caminho é o de "fonte fora" (segue pelo download, também trocado nos testes)."""
    from analisegrafica.dados import valor_mercado

    def sem_rede(lote, inicio):
        raise RuntimeError("sem rede nos testes")

    monkeypatch.setattr(valor_mercado, "_pagina", sem_rede)
    valor_mercado._COT.clear()
    yield
    valor_mercado._COT.clear()


def criar_conta(papel: str = "admin", email: str = "admin@example.com", nome: str = "Admin Teste",
                senha: str = SENHA, pronta: bool = True) -> str:
    """Direto no banco. `pronta` = sem senha provisória e com ciência do aviso de privacidade."""
    uid = secrets.token_hex(8)
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with banco.transacao() as c:
        c.execute("INSERT INTO usuarios (id, email, nome, papel, senha_hash, trocar_senha, aviso_versao, aviso_em, "
                  "criado_em, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (uid, email, nome, papel, senhas.gerar_hash(senha), 0 if pronta else 1,
                   contas.AVISO_VERSAO if pronta else None, agora if pronta else None, agora, agora))
    return uid


def logar(cli, email: str = "admin@example.com", senha: str = SENHA, codigo: str = ""):
    r = cli.post("/api/auth/login", json={"email": email, "senha": senha, "codigo": codigo}, headers=APP)
    assert r.status_code == 200, r.text
    return cli


@pytest.fixture
def cli_admin():
    from fastapi.testclient import TestClient

    from analisegrafica.api.app import criar_app

    criar_conta("admin")
    return logar(TestClient(criar_app(aquecer=False)))


@pytest.fixture
def cli_cliente():
    from fastapi.testclient import TestClient

    from analisegrafica.api.app import criar_app

    criar_conta("cliente", email="cliente@example.com", nome="Cliente Teste")
    return logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
