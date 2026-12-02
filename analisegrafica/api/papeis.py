"""Papel exigido DECLARADO em cada rota — segunda camada, além do middleware (`acesso/politica.py`).

O middleware decide pelo caminho (negado por padrão). Esta camada faz cada rota dizer o que exige e
também aplica: uma rota de admin criada por engano sob um caminho de usuário continua fechada para o
cliente. `tests/test_acesso.py` exige que TODA rota declare exatamente um papel e que ele bata com a
política do middleware — rota nova sem declaração, ou divergente, derruba o teste.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request

PAPEIS = ("publico", "usuario", "admin")


def papel(nome: str):
    if nome not in PAPEIS:
        raise ValueError(f"papel desconhecido: {nome}")

    async def exigir(request: Request) -> None:
        if nome == "publico":
            return
        u = getattr(request.state, "usuario", None)
        if u is None:
            raise HTTPException(401, "faça login para continuar")
        if nome == "admin" and u.get("papel") != "admin":
            raise HTTPException(403, "área do administrador")

    exigir.papel = nome  # lido pelo teste
    return Depends(exigir)
