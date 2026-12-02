"""EUA: volume vendido a descoberto diário (FINRA Reg SHO, arquivo público).

ShortVolume / TotalVolume nas plataformas reportadas à FINRA (inclui boa parte
dos negócios "fora de bolsa"/dark pools). Grande parte é do formador de mercado,
então o NÍVEL é ruidoso — o que interessa é a MUDANÇA (z-score) em relação à
média do próprio papel: picos de venda a descoberto em topos estendidos são
compatíveis com distribuição.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from .. import cache
from . import http

URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{data}.txt"


def _arquivo(data: pd.Timestamp, user_agent: str) -> pd.DataFrame | None:
    chave = f"finra_{data:%Y%m%d}"
    obj = cache.ler(chave)
    if obj is not None:
        return obj
    try:
        r = http.get(URL.format(data=f"{data:%Y%m%d}"), timeout=30, headers={"User-Agent": user_agent})
    except requests.RequestException:
        return None
    if r.status_code != 200 or not r.text.startswith("Date"):
        return None
    df = pd.read_csv(io.StringIO(r.text), sep="|")
    df = df[df["Date"].astype(str).str.len() == 8]
    df = df[["Symbol", "ShortVolume", "ShortExemptVolume", "TotalVolume"]]
    if (pd.Timestamp.today().normalize() - data).days > 1:
        cache.gravar(chave, df)
    return df


def volume_vendido(ticker: str, dias: int = 30, user_agent: str = "analise-grafica/0.1") -> pd.DataFrame:
    simbolo = ticker.upper().replace("-", ".")
    linhas = []
    d = pd.Timestamp.today().normalize()
    tentativas = 0
    while len(linhas) < dias and tentativas < dias * 2:
        tentativas += 1
        if d.weekday() < 5:
            df = _arquivo(d, user_agent)
            if df is not None:
                x = df[df["Symbol"] == simbolo]
                if len(x):
                    r = x.iloc[0]
                    linhas.append({"data": d, "vendido": float(r.ShortVolume), "total": float(r.TotalVolume)})
        d -= pd.Timedelta(days=1)
    if not linhas:
        return pd.DataFrame()
    out = pd.DataFrame(linhas).set_index("data").sort_index()
    out["razao"] = out["vendido"] / out["total"]
    m, s = out["razao"].mean(), out["razao"].std()
    out["razao_z"] = (out["razao"] - m) / s if s else 0.0
    return out
