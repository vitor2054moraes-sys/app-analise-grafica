"""Variáveis de ambiente do projeto, lidas do `.env` LOCAL (nunca versionado, fora do OneDrive):
`%LOCALAPPDATA%/AnaliseGrafica/.env` (ver `analisegrafica/locais.py`; até 17/11/2026 ficava na raiz do projeto).

Sem dependência extra: o formato é o simples `CHAVE=valor` por linha. Uma
variável já definida no ambiente do sistema tem prioridade sobre o arquivo.
"""
from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

from . import locais

PASTA: Path = locais.PASTA


def caminho_env() -> Path:
    return PASTA / ".env"


def migrar_env(antigo: Path | None = None) -> bool:
    """Move o `.env` da raiz do projeto (pasta sincronizada) para a pasta local, se ainda não houver lá."""
    antigo = antigo or locais.ENV_ANTIGO
    if antigo.exists() and not caminho_env().exists():
        caminho_env().parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(antigo), str(caminho_env()))
        _arquivo.cache_clear()
        return True
    return False


@lru_cache(maxsize=1)
def _arquivo() -> dict[str, str]:
    caminho = caminho_env()
    if not caminho.exists():
        return {}
    valores: dict[str, str] = {}
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        valores[chave.strip()] = valor.strip().strip('"').strip("'")
    return valores


def ler(chave: str, padrao: str | None = None) -> str | None:
    return os.environ.get(chave) or _arquivo().get(chave) or padrao


def sec_user_agent() -> str | None:
    """User-Agent exigido pela SEC ("Nome email@dominio"). None se não configurado.

    Usado SOMENTE em pedidos a *.sec.gov (ver dados/sec13f.py)."""
    ua = (ler("SEC_USER_AGENT") or "").strip()
    if "@" not in ua or "seu@email.com" in ua or "you@example.com" in ua:
        return None
    return ua


# ------------------------------------------------------------------ configuração pelo app
# O usuário digita os valores na tela (aba Segurança); eles vão SÓ para o .env deste
# computador (ignorado pelo git e bloqueado pela guarda de privacidade). A API nunca
# devolve os valores — só se cada chave está configurada.
EDITAVEIS = ("SEC_USER_AGENT", "VIRUSTOTAL_API_KEY", "GOOGLE_SAFE_BROWSING_KEY", "URLSCAN_API_KEY",
             # sessão 20: e-mail dos relatórios (conta do PRÓPRIO usuário; senha de app; ver analisegrafica/email_envio.py)
             "SMTP_SERVIDOR", "SMTP_PORTA", "SMTP_USUARIO", "SMTP_SENHA", "EMAIL_PARA",
             # sessão 26: "1" = os alertas do administrador também vão por e-mail (analisegrafica/alertas_email.py)
             "EMAIL_ALERTAS",
             # sessão 27: "1" = os clientes que escolherem recebem os alertas DELES no e-mail da própria conta
             "EMAIL_CLIENTES")


def configurado() -> dict[str, bool]:
    est = {k: bool((ler(k) or "").strip()) for k in EDITAVEIS}
    est["SEC_USER_AGENT"] = sec_user_agent() is not None
    return est


def gravar(valores: dict[str, str | None]) -> None:
    """Grava/remove chaves no .env de forma atômica, preservando o resto do arquivo.
    Valor None ou vazio remove a chave."""
    for k, v in valores.items():
        if k not in EDITAVEIS:
            raise ValueError(f"chave não editável pelo app: {k}")
        limite = 2000 if k == "SMTP_SENHA" else 200   # a senha de app vai cifrada (DPAPI em base64: mais longa)
        if v is not None and (len(v) > limite or any(ch in v for ch in "\r\n\0") or not v.isprintable()):
            raise ValueError(f"valor inválido para {k}")
    caminho = caminho_env()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    linhas = caminho.read_text(encoding="utf-8").splitlines() if caminho.exists() else [
        "# Análise Gráfica — configuração DESTE computador (nunca vai para o git)"]
    feitas: set[str] = set()
    novas: list[str] = []
    for linha in linhas:
        chave = linha.split("=", 1)[0].strip() if "=" in linha and not linha.lstrip().startswith("#") else None
        if chave in valores:
            if chave not in feitas and valores[chave]:
                novas.append(f"{chave}={valores[chave]}")
            feitas.add(chave)
            continue
        novas.append(linha)
    novas += [f"{k}={v}" for k, v in valores.items() if k not in feitas and v]
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text("\n".join(novas) + "\n", encoding="utf-8")
    os.replace(tmp, caminho)
    _arquivo.cache_clear()
