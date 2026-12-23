"""Índice de Risco Geopolítico diário (GPR), de Dario Caldara e Matteo Iacoviello — arquivo público, sem chave.

O índice conta, em 10 jornais de língua inglesa, a parte das notícias que fala de tensão geopolítica; 100 = a média de
1985 a 2019. Vem separado em AMEAÇAS (tensão, preparativos) e ATOS (guerra, ataque). Os autores permitem usar,
distribuir e reproduzir os dados com crédito: Caldara e Iacoviello (2022), "Measuring Geopolitical Risk", American
Economic Review 112(4), 1194–1225. O crédito aparece na tela (`CREDITO`).

Lido no formato do Stata (.dta) porque o pandas já lê; o .xls pediria uma dependência nova. O arquivo novo sai às
segundas-feiras e pode REVISAR dias passados: serve para descrever, não para testar sinal (o valor de um dia não era
conhecido naquele dia).
"""
from __future__ import annotations

import io

import pandas as pd

from .. import cache
from . import http

URL = "https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.dta"
PAGINA = "https://www.matteoiacoviello.com/gpr.htm"
CREDITO = "Caldara e Iacoviello (2022), “Measuring Geopolitical Risk”, American Economic Review 112(4)"
COLUNAS = {"GPRD": "indice", "GPRD_THREAT": "ameacas", "GPRD_ACT": "atos"}
MAX_BYTES = 20_000_000


def _ler(conteudo: bytes) -> pd.DataFrame:
    df = pd.read_stata(io.BytesIO(conteudo))
    faltam = [c for c in ("DAY", *COLUNAS) if c not in df.columns]
    if faltam:
        raise ValueError(f"GPR: o arquivo mudou de formato (faltam {', '.join(faltam)})")
    dias = pd.to_datetime(df["DAY"].astype(str), format="%Y%m%d", errors="coerce")
    out = df[list(COLUNAS)].rename(columns=COLUNAS).apply(pd.to_numeric, errors="coerce").astype(float)
    out.index = pd.DatetimeIndex(dias)
    out = out[out.index.notna()].sort_index()
    return out[~out.index.duplicated(keep="last")].dropna(subset=["indice"])


def diario() -> pd.DataFrame:
    """Uma linha por dia: indice, ameacas, atos."""
    def baixar():
        r = http.get(URL, timeout=40)
        r.raise_for_status()
        if len(r.content) > MAX_BYTES:
            raise ValueError("GPR: arquivo grande demais")
        return _ler(r.content)

    return cache.memo("gpr_diario", 12, baixar)
