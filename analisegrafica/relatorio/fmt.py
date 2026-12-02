"""Formatação de números no padrão brasileiro."""
from __future__ import annotations

import math

import pandas as pd


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def num(x, casas: int = 2) -> str:
    if not _ok(x):
        return "—"
    s = f"{x:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x, casas: int = 0, sinal: bool = False) -> str:
    """x em fração (0,31 -> 31%)."""
    if not _ok(x):
        return "—"
    v = x * 100
    s = num(v, casas)
    return (("+" if v > 0 else "") if sinal else "") + s + "%"


def pp(x, casas: int = 1, sinal: bool = True) -> str:
    """x já em pontos percentuais."""
    if not _ok(x):
        return "—"
    return (("+" if x > 0 else "") if sinal else "") + num(x, casas) + "%"


def moeda_simbolo(moeda: str) -> str:
    return {"BRL": "R$", "USD": "US$", "EUR": "€"}.get((moeda or "").upper(), moeda or "")


def dinheiro(x, moeda: str = "BRL", sinal: bool = False) -> str:
    if not _ok(x):
        return "—"
    s = moeda_simbolo(moeda)
    a = abs(x)
    for lim, suf in ((1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if a >= lim:
            txt = f"{s} {num(a / lim, 1)} {suf}"
            break
    else:
        txt = f"{s} {num(a, 2)}"
    if x < 0:
        return "−" + txt
    return ("+" if sinal and x > 0 else "") + txt


def data(x, hora: bool = False) -> str:
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return "—"
    t = pd.Timestamp(x)
    return t.strftime("%d/%m/%Y %H:%M" if hora else "%d/%m/%Y")
