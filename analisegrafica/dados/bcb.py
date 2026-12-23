"""Séries do Banco Central do Brasil pelo SGS (Sistema Gerenciador de Séries Temporais), JSON público, sem chave.

Entrou no macro (sessão 43) para o lado Brasil, agora que a B3 e o câmbio estão no escopo. Ex.: 432 = meta da taxa
Selic definida pelo Copom (% a.a., diária), o análogo brasileiro da meta dos Fed Funds (DFF, FRED).

Séries DIÁRIAS só saem com `dataInicial` e no máximo 10 anos por consulta (sem isso, 406). O pedido leva sempre a
janela de 10 anos, que serve também para as mensais (sessão 49).

A API aceita só o código NUMÉRICO da série e devolve [{"data": "dd/mm/aaaa", "valor": "13.75"}, ...].
Os valores são os ATUAIS do SGS (podem ter revisão desde a divulgação).
"""
from __future__ import annotations

import pandas as pd

from .. import cache
from . import http

URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
ANOS = 10     # o limite do SGS por consulta de série diária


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
        hoje = pd.Timestamp.now(tz="America/Sao_Paulo").tz_localize(None).normalize()
        inicio = hoje - pd.DateOffset(years=ANOS) + pd.Timedelta(days=1)
        r = http.get(URL.format(codigo=codigo), timeout=20, headers={"Accept": "application/json"},
                     params={"formato": "json", "dataInicial": inicio.strftime("%d/%m/%Y"), "dataFinal": hoje.strftime("%d/%m/%Y")})
        r.raise_for_status()
        if r.status_code != 200:     # o SGS às vezes responde 304 sem corpo a um pedido comum
            raise RuntimeError(f"SGS {codigo}: resposta {r.status_code} sem dados")
        s = _ler(r.json())
        s.name = f"sgs{codigo}"
        return s

    return cache.memo(f"bcb_{codigo}", 12, baixar)
