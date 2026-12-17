"""Política de controle de acesso (ISO 27001 A.5.15 / A.8.2 / A.8.3) — fonte ÚNICA de verdade.

Negado por padrão: toda rota `/api` exige sessão válida, exceto as poucas públicas abaixo.
Áreas do administrador (privilegiadas) ficam por prefixo; o middleware aplica esta tabela
antes de qualquer rota, e `tests/test_acesso.py` percorre TODAS as rotas do app para provar
que nenhuma ficou aberta por engano.

| Área                                   | Cliente | Admin |
|----------------------------------------|:-------:|:-----:|
| Visão geral, Gráfico, Setups, Radar, Valor de mercado | ✓ | ✓ |
| Verificar um site                      |    ✓    |   ✓   |
| Minha conta (senha, 2º fator, LGPD)    |    ✓    |   ✓   |

Admin sem segundo fator: a sessão só serve para cadastrá-lo (pendência, como a senha provisória).
| Bilhetes (cartas do projeto)           |    —    |   ✓   |
| Agenda da análise gráfica              |    —    |   ✓   |
| Auditoria das fontes, configuração .env|    —    |   ✓   |
| Usuários, registro de auditoria, varredura do código | — | ✓ |
| Documentação da API (/docs)            |    —    |   ✓   |
"""
from __future__ import annotations

PUBLICAS = {
    ("GET", "/api/saude"),
    ("GET", "/api/auth/estado"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/primeiro-acesso"),
    ("GET", "/api/privacidade"),
}

# com senha provisória, sem ciência do aviso de privacidade ou admin sem segundo fator (sessão 40), só isto
# (ISO 27002 5.17 e 8.5): o que resolve a pendência, sair e os dados do titular
PENDENCIA_LIBERA = ("/api/auth/", "/api/conta/senha", "/api/conta/aviso", "/api/conta/dados", "/api/privacidade",
                    "/api/conta/totp/iniciar", "/api/conta/totp/confirmar", "/api/conta/segundo-fator")

ADMIN = ("/api/admin", "/api/bilhetes", "/api/agenda", "/api/config", "/api/seguranca/fontes",
         "/api/seguranca/auditar", "/docs", "/redoc", "/openapi.json")


def _dentro(caminho: str, prefixo: str) -> bool:
    return caminho == prefixo or caminho.startswith(prefixo.rstrip("/") + "/") or (
        prefixo.endswith("/") and caminho.startswith(prefixo))


def classificar(metodo: str, caminho: str) -> str:
    """'publica' | 'usuario' | 'admin' | 'estatico'."""
    if any(_dentro(caminho, p) for p in ADMIN):
        return "admin"
    if not caminho.startswith("/api/") and caminho != "/api":
        return "estatico"
    if (metodo.upper(), caminho.rstrip("/") or "/") in PUBLICAS:
        return "publica"
    return "usuario"


def liberado_com_pendencia(caminho: str) -> bool:
    return any(_dentro(caminho, p) for p in PENDENCIA_LIBERA)
