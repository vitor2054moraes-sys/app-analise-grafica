"""Códigos de recuperação do segundo fator (sessão 40, ADR-42): quem perdeu o celular entra uma vez com um deles.

- 10 códigos por conta, 120 bits cada (24 letras/números em 6 grupos), mostrados UMA vez (ao ativar o segundo fator
  ou ao gerar novos).
- No banco só o HMAC-SHA256 com uma chave própria, cifrada pelo DPAPI ao lado do banco (`chave-recuperacao.dpapi`,
  como a da auditoria). Com 120 bits de entropia o scrypt é desnecessário; a chave impede conferir um código a partir
  do banco copiado.
- Uso único: marcar como usado é um UPDATE condicionado a `usado_em IS NULL`, dentro da transação de quem chama (dois
  pedidos com o mesmo código: só um passa).
- Mesma ideia do `segundo_fator` do kit-seguranca, COPIADA (o app não depende do kit).
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

from . import banco, cofre

QUANTOS = 10
_ALFABETO = "abcdefghijklmnopqrstuvwxyz234567"     # base32 minúsculo: 5 bits por caractere, 24 × 5 = 120 bits
_chaves: dict[str, bytes] = {}


def arquivo_chave() -> Path:
    return banco.CAMINHO.parent / "chave-recuperacao.dpapi"


def _chave() -> bytes:
    arq = arquivo_chave()
    if str(arq) not in _chaves:
        if arq.exists():
            _chaves[str(arq)] = cofre.abrir(arq.read_bytes())
        else:
            chave = secrets.token_bytes(32)
            arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = arq.with_name(arq.name + ".tmp")
            tmp.write_bytes(cofre.proteger(chave))
            tmp.replace(arq)
            _chaves[str(arq)] = chave
    return _chaves[str(arq)]


def novo_codigo() -> str:
    c = "".join(secrets.choice(_ALFABETO) for _ in range(24))
    return "-".join(c[i:i + 4] for i in range(0, 24, 4))


def normalizar(informado: str) -> str | None:
    """Sem espaços, hífens e maiúsculas, ou None se não tem a cara de um código de recuperação."""
    c = re.sub(r"[\s\-]", "", (informado or "").lower())
    return c if re.fullmatch(f"[{_ALFABETO}]{{24}}", c) else None


def parece_codigo(informado: str) -> bool:
    return normalizar(informado) is not None


def _hmac(uid: str, normal: str) -> str:
    # o id da conta entra no HMAC: o mesmo código (improvável) em duas contas teria hashes diferentes
    return hmac.new(_chave(), f"{uid}:{normal}".encode("ascii"), hashlib.sha256).hexdigest()


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def gerar(con, uid: str) -> list[str]:
    """Troca TODOS os códigos da conta (os antigos deixam de valer). Em claro só no retorno."""
    con.execute("DELETE FROM codigos_recuperacao WHERE usuario_id = ?", (uid,))
    novos = [novo_codigo() for _ in range(QUANTOS)]
    agora = _iso()
    con.executemany("INSERT INTO codigos_recuperacao (codigo_hmac, usuario_id, criado_em) VALUES (?, ?, ?)",
                    [(_hmac(uid, normalizar(c)), uid, agora) for c in novos])
    return novos


def usar(con, uid: str, informado: str) -> bool:
    """True se o código era desta conta e ainda não tinha sido usado (e agora fica marcado)."""
    normal = normalizar(informado)
    if normal is None:
        return False
    feito = con.execute("UPDATE codigos_recuperacao SET usado_em = ? WHERE codigo_hmac = ? AND usuario_id = ? "
                        "AND usado_em IS NULL", (_iso(), _hmac(uid, normal), uid)).rowcount
    return feito == 1


def restantes(con, uid: str) -> int:
    return con.execute("SELECT COUNT(*) FROM codigos_recuperacao WHERE usuario_id = ? AND usado_em IS NULL",
                       (uid,)).fetchone()[0]


def apagar(con, uid: str) -> None:
    con.execute("DELETE FROM codigos_recuperacao WHERE usuario_id = ?", (uid,))
