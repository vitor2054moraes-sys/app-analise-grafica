"""Séries do Banco Central do Brasil pelo SGS (Sistema Gerenciador de Séries Temporais), JSON público, sem chave.

Entrou no macro (sessão 43) para o lado Brasil, agora que a B3 e o câmbio estão no escopo — a ideia de
"indicadores econômicos de fontes oficiais" veio do FinceptTerminal; o código é nosso. Ex.: 432 = meta da
taxa Selic definida pelo Copom (% a.a., diária), o análogo brasileiro da meta dos Fed Funds (DFF, FRED).

A API aceita só o código NUMÉRICO da série e devolve [{"data": "dd/mm/aaaa", "valor": "13.75"}, ...].
Os valores são os ATUAIS do SGS (podem ter revisão desde a divulgação).
"""
from __future__ import annotations

import pandas as pd

from .. import cache
from . import http

URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"


def _ler(dados: list[dict]) -> pd.Series:
    datas = pd.to_datetime([d.get("data") for d in dados], format="%d/%m/%Y", errors="coerce")
    valores = pd.to_numeric([d.get("valor") for d in dados], errors="coerce")  # "" ou None → NaN
    s = pd.Series(valores, index=pd.DatetimeIndex(datas), name="sgs")
    return s[s.index.notna()].sort_index()


def serie(codigo: int | str) -> pd.Series:
    codigo = str(codigo).strip()
    if not codigo.isdigit():
        raise ValueError(f"código SGS inválido: {codigo!r}")

    def baixar():
        r = http.get(URL.format(codigo=codigo), params={"formato": "json"}, timeout=20,
                     headers={"Accept": "application/json"})
        r.raise_for_status()
        s = _ler(r.json())
        s.name = f"sgs{codigo}"
        return s

    return cache.memo(f"bcb_{codigo}", 12, baixar)
