"""Onde ficam os dados DESTE computador: fora do git E fora da nuvem.

A pasta do projeto fica na Área de Trabalho, que o OneDrive sincroniza. Dados pessoais
(contas, sessões, auditoria, o `.env` com o e-mail da SEC) iriam para a nuvem da Microsoft —
transferência a terceiro que a LGPD exige declarar — e um banco SQLite numa pasta que sincroniza
pode corromper ou virar "cópia em conflito". Por isso (17/11/2026) tudo isso mora em
`%LOCALAPPDATA%\\AnaliseGrafica`, pasta só do usuário do Windows e que não sincroniza.

    acesso.db             contas, sessões (hash do token), auditoria
    .env                  identificação da SEC e chaves opcionais
    chave-auditoria.dpapi chave que assina o registro de auditoria (protegida pelo Windows)
    backups/              cópias do banco (verificadas)
    logs/                 log do servidor (com rotação)
"""
from __future__ import annotations

import os
from pathlib import Path

from .config import RAIZ


def _base() -> Path:
    """Windows: %LOCALAPPDATA%/AnaliseGrafica. Sessão 34: `ANALISE_PASTA_DADOS` (o volume do contêiner/servidor) vale em
    qualquer sistema; no Linux sem ela, `$XDG_DATA_HOME/AnaliseGrafica` ou `~/.local/share/AnaliseGrafica`."""
    pasta = os.environ.get("ANALISE_PASTA_DADOS")
    if pasta:
        return Path(pasta)
    la = os.environ.get("LOCALAPPDATA")
    if la:
        return Path(la) / "AnaliseGrafica"
    xdg = os.environ.get("XDG_DATA_HOME")
    return (Path(xdg) if xdg else Path.home() / ".local" / "share") / "AnaliseGrafica"


PASTA = _base()
LOGS = PASTA / "logs"
# onde os dados ficavam até 17/11/2026 (dentro da pasta sincronizada) — só para migrar
ANTIGA = RAIZ / "dados_app"
ENV_ANTIGO = RAIZ / ".env"
