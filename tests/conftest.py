"""Isola o controle de acesso em TODO teste: banco de contas numa pasta temporária (nunca o
`dados_app/` real), scrypt barato (o padrão leva ~0,3 s por hash) e limite por endereço zerado."""
import secrets
import time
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


# semente fixa dos testes (o admin precisa do segundo fator desde a sessão 40)
SEGREDO_TOTP = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def codigo_agora(segredo: str = SEGREDO_TOTP) -> str:
    from analisegrafica.acesso import totp
    return totp.codigo(segredo, int(time.time() // 30))


def criar_conta(papel: str = "admin", email: str = "admin@example.com", nome: str = "Admin Teste",
                senha: str = SENHA, pronta: bool = True, fator: bool | None = None) -> str:
    """Direto no banco. `pronta` = sem senha provisória e com ciência do aviso de privacidade. `fator` = segundo fator
    ativo com `SEGREDO_TOTP` (padrão: só o admin, que é obrigado a ter)."""
    from analisegrafica.acesso import cofre
    fator = (papel == "admin") if fator is None else fator
    uid = secrets.token_hex(8)
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with banco.transacao() as c:
        c.execute("INSERT INTO usuarios (id, email, nome, papel, senha_hash, trocar_senha, aviso_versao, aviso_em, "
                  "criado_em, atualizado_em, totp_segredo) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (uid, email, nome, papel, senhas.gerar_hash(senha), 0 if pronta else 1,
                   contas.AVISO_VERSAO if pronta else None, agora if pronta else None, agora, agora,
                   cofre.proteger_texto(SEGREDO_TOTP) if fator else None))
    return uid


def logar(cli, email: str = "admin@example.com", senha: str = SENHA, codigo: str = ""):
    """Com o segundo fator ativo e sem `codigo`, usa o código de agora da `SEGREDO_TOTP` (e esquece o último passo
    aceito, para os testes poderem entrar várias vezes no mesmo intervalo de 30 s)."""
    if not codigo:
        with banco.transacao() as c:
            u = c.execute("SELECT id, totp_segredo FROM usuarios WHERE email = ?", (email,)).fetchone()
            if u is not None and u["totp_segredo"]:
                c.execute("UPDATE usuarios SET totp_ultimo_passo = NULL WHERE id = ?", (u["id"],))
                codigo = codigo_agora()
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
