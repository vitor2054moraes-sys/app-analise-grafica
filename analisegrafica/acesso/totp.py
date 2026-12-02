"""Segundo fator (TOTP, RFC 6238) — compatível com Google/Microsoft Authenticator, Authy etc.

Recomendado para o administrador (ISO 27002 8.5: autenticação forte para acesso
privilegiado). O código vale 30 s, com tolerância de ±1 passo, e não pode ser reusado.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

PASSO = 30
DIGITOS = 6


def novo_segredo() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _chave(segredo: str) -> bytes:
    return base64.b32decode(segredo + "=" * (-len(segredo) % 8), casefold=True)


def codigo(segredo: str, passo: int) -> str:
    h = hmac.new(_chave(segredo), struct.pack(">Q", passo), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    n = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITOS
    return f"{n:0{DIGITOS}d}"


def verificar(segredo: str, informado: str, ultimo_passo: int | None = None, agora: float | None = None) -> int | None:
    """Devolve o passo aceito (para impedir reuso) ou None."""
    informado = "".join(ch for ch in (informado or "") if ch.isdigit())
    if len(informado) != DIGITOS:
        return None
    atual = int((agora if agora is not None else time.time()) // PASSO)
    for passo in (atual - 1, atual, atual + 1):
        if ultimo_passo is not None and passo <= ultimo_passo:
            continue
        if hmac.compare_digest(codigo(segredo, passo), informado):
            return passo
    return None


def uri(segredo: str, conta: str, emissor: str = "Analise Grafica") -> str:
    return f"otpauth://totp/{quote(emissor)}:{quote(conta)}?secret={segredo}&issuer={quote(emissor)}&digits={DIGITOS}&period={PASSO}"
