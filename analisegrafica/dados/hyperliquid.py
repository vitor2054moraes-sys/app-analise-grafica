"""Hyperliquid (perpétuos de cripto) — API pública, sem chave: POST https://api.hyperliquid.xyz/info.

Testado deste computador em 24/11/2026:
- `l2Book`: 20 níveis por lado; `nSigFigs` agrupa os preços (3 → faixas de US$ 100 no BTC ≈ ±3%; 4 → US$ 10 ≈ ±0,3%).
  Compra arredonda para baixo, venda para cima. O app pede DOIS agrupamentos: o fino (perto do preço) e um 10×
  mais largo (alcance).
- `metaAndAssetCtxs`: contratos em aberto (em moedas), financiamento (por hora), preço de marcação, preço de 24 h atrás.
- `candleSnapshot`: até 5.000 velas por pedido (15m, 1h, 4h, 1d…). A semanal deles começa na quinta (alinhada a
  1970); o app monta a semana de segunda a partir do diário, como o TradingView.
Peso por pedido: l2Book 2, os demais 20; limite público de 1.200 por minuto por IP.
"""
from __future__ import annotations

import math

import pandas as pd
from . import http

URL = "https://api.hyperliquid.xyz/info"
UA = {"User-Agent": "analise-grafica/0.9 (dados publicos)", "Content-Type": "application/json"}
MS = {"1m": 60_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


def _info(corpo: dict):
    r = http.post(URL, json=corpo, headers=UA, timeout=15)
    r.raise_for_status()
    return r.json()


def _sig(preco: float, passo: float) -> int:
    """nSigFigs cujo agrupamento (potência de 10) cabe dentro de `passo`."""
    e = math.floor(math.log10(preco))
    bucket = 10 ** math.floor(math.log10(passo))
    return max(2, min(5, int(e - math.log10(bucket) + 1)))


def _niveis(lado: list[dict]) -> list[tuple[float, float]]:
    return [(float(x["px"]), float(x["sz"])) for x in lado]


def livro(moeda: str, passo: float, preco_ref: float) -> dict:
    """Duas leituras do livro: `fino` (agrupado ≤ passo) e `largo` (10× mais largo, para o alcance).
    Cada uma: {"bids": [(preço, qtd)], "asks": [...], "agrupamento": US$ por nível}. Hora em ms."""
    k = _sig(preco_ref, passo)
    out = {"moeda": moeda}
    for nome, sig in (("fino", k), ("largo", max(2, k - 1))):
        b = _info({"type": "l2Book", "coin": moeda, "nSigFigs": sig})
        bids, asks = b["levels"]
        out[nome] = {"bids": _niveis(bids), "asks": _niveis(asks),
                     "agrupamento": 10 ** (math.floor(math.log10(preco_ref)) - sig + 1)}
        out["hora"] = int(b["time"])
    return out


def contextos() -> dict[str, dict]:
    """Por moeda: preço de marcação, meio do livro, preço de 24 h atrás, contratos em aberto (moedas e US$),
    financiamento por hora, volume de 24 h em US$ e alavancagem máxima."""
    meta, ctx = _info({"type": "metaAndAssetCtxs"})
    out = {}
    for u, c in zip(meta["universe"], ctx):
        try:
            mark = float(c["markPx"])
            oi = float(c["openInterest"])
            out[u["name"]] = {"mark": mark, "meio": float(c.get("midPx") or mark), "ontem": float(c["prevDayPx"]),
                              "oi_moedas": oi, "oi_usd": oi * mark, "funding_h": float(c["funding"]),
                              "volume_24h": float(c["dayNtlVlm"]), "alavancagem_max": int(u.get("maxLeverage") or 0)}
        except (KeyError, TypeError, ValueError):
            continue
    return out


def velas(moeda: str, intervalo: str, n: int = 5000, fim_ms: int | None = None) -> pd.DataFrame:
    """As últimas `n` velas (máx. 5.000). Colunas open/high/low/close/volume; índice = abertura em UTC (sem fuso).
    A última vela pode estar em andamento."""
    fim = fim_ms or int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    inicio = max(0, fim - n * MS[intervalo])
    brutos = _info({"type": "candleSnapshot", "req": {"coin": moeda, "interval": intervalo, "startTime": int(inicio), "endTime": int(fim)}})
    if not brutos:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = pd.DataFrame({"open": [float(x["o"]) for x in brutos], "high": [float(x["h"]) for x in brutos],
                       "low": [float(x["l"]) for x in brutos], "close": [float(x["c"]) for x in brutos],
                       "volume": [float(x["v"]) for x in brutos]},
                      index=pd.DatetimeIndex(pd.to_datetime([x["t"] for x in brutos], unit="ms"), name="data"))
    return df[~df.index.duplicated(keep="last")].sort_index()
