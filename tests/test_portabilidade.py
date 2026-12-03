"""Sessão 34: o app fora do Windows — cofre trocável (DPAPI ou AES-GCM) e pasta de dados configurável.

Neste computador (Windows, sem `cryptography`) rodam as partes simuladas; o AES-GCM de verdade roda no Linux da
integração contínua (`.github/workflows/ci.yml`)."""
import base64
import importlib
import importlib.util
import secrets
import sys

import pytest

from analisegrafica.acesso import cofre

TEM_CRYPTOGRAPHY = importlib.util.find_spec("cryptography") is not None


@pytest.fixture
def cofre_limpo(monkeypatch):
    cofre.esquecer()
    yield monkeypatch
    cofre.esquecer()


def test_cada_valor_diz_quem_o_cifrou():
    nome = cofre.obter().nome
    guardado = cofre.proteger_texto("JBSWY3DPEHPK3PXP")
    assert guardado.startswith(f"{nome}:") and "JBSWY" not in guardado and cofre.protegido(guardado)
    assert cofre.abrir_texto(guardado) == "JBSWY3DPEHPK3PXP"
    bruto = cofre.proteger(b"chave de 32 bytes...............")
    assert bruto.startswith(cofre.CABECALHO + nome.encode() + b":") and cofre.abrir(bruto) == b"chave de 32 bytes..............."
    assert cofre.abrir_texto("texto antigo sem prefixo") == "texto antigo sem prefixo"     # migração de 17/11/2026


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI só no Windows")
def test_chave_antiga_dpapi_pura_continua_abrindo():
    assert cofre.abrir(cofre.CofreDpapi().proteger(b"chave antiga")) == b"chave antiga"


@pytest.mark.skipif(not TEM_CRYPTOGRAPHY, reason="a biblioteca cryptography fica só no Linux/nuvem")
def test_aes_gcm_autentica_e_recusa_chave_errada(cofre_limpo):
    c = cofre.CofreAesGcm(secrets.token_bytes(32))
    a = c.proteger(b"segredo")
    assert a != c.proteger(b"segredo") and c.abrir(a) == b"segredo"
    with pytest.raises(ValueError, match="alterado"):
        c.abrir(a[:-1] + bytes([a[-1] ^ 1]))
    with pytest.raises(ValueError, match="OUTRA chave"):
        cofre.CofreAesGcm(secrets.token_bytes(32)).abrir(a)
    cofre_limpo.setenv("ANALISE_COFRE", "aesgcm")
    cofre_limpo.setenv("ANALISE_CHAVE_MESTRA", cofre.nova_chave_mestra())
    assert cofre.abrir_texto(cofre.proteger_texto("x")) == "x" and cofre.obter().nome == "aesgcm"


def test_sem_chave_mestra_recusa_em_vez_de_gravar_em_claro(cofre_limpo):
    cofre_limpo.setenv("ANALISE_COFRE", "aesgcm")
    cofre_limpo.delenv("ANALISE_CHAVE_MESTRA", raising=False)
    cofre_limpo.delenv("ANALISE_CHAVE_MESTRA_ARQUIVO", raising=False)
    assert not cofre.disponivel()
    with pytest.raises(cofre.CofreIndisponivel):
        cofre.proteger_texto("senha de app do e-mail")


def test_pasta_de_dados_configuravel(monkeypatch, tmp_path):
    from analisegrafica import locais
    monkeypatch.setenv("ANALISE_PASTA_DADOS", str(tmp_path / "volume"))
    assert locais._base() == tmp_path / "volume"
    monkeypatch.delenv("ANALISE_PASTA_DADOS")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert locais._base() == tmp_path / "xdg" / "AnaliseGrafica"


def test_chave_mestra_nova_tem_32_bytes():
    assert len(base64.b64decode(cofre.nova_chave_mestra())) == 32
    assert importlib.import_module("analisegrafica.acesso.cofre") is cofre
