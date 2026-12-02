"""Métricas on-chain do Bitcoin JÁ CALCULADAS por um modelo existente: a API pública da BGeometrics
(bitcoin-data.com). Calcular o SOPR do zero exigiria um nó completo do Bitcoin (todas as transações);
usamos o modelo pronto, como pedido ("se utilize de modelos já criados").

- SOPR (Spent Output Profit Ratio, R. Shirakashi, 2019): valor de VENDA ÷ valor de COMPRA das moedas
  que se moveram no dia. > 1: em média, quem moveu moedas vendeu no lucro; < 1: no prejuízo.
- STH-SOPR: só moedas de detentores de curto prazo (< ~155 dias); LTH-SOPR: de longo prazo.
Plano grátis (testado em 19/11/2026): 10 pedidos/h e 15/dia; cada pedido traz ~4 anos diários, com
alguns dias de atraso. Por isso: cache de 12 h e o histórico é ACUMULADO (cresce com o uso); se a
fonte recusar (limite), vale o último histórico salvo.
"""
from __future__ import annotations

import pandas as pd

from .. import cache
from . import http

UA = {"User-Agent": "analise-grafica/0.9 (metricas on-chain)", "Accept": "application/json"}
SERIES = {"sopr": ("sopr", "sopr"), "sth": ("sth-sopr", "sthSopr"), "lth": ("lth-sopr", "lthSopr")}


def _baixar(nome: str) -> pd.Series:
    caminho, campo = SERIES[nome]
    r = http.get(f"https://bitcoin-data.com/v1/{caminho}", headers=UA, timeout=30)
    r.raise_for_status()
    pontos = {pd.Timestamp(x["d"]): float(x[campo]) for x in r.json() if x.get(campo) is not None and x.get("d")}
    return pd.Series(pontos, dtype=float).sort_index()


def serie(nome: str) -> pd.Series:
    if nome not in SERIES:
        raise ValueError(f"série on-chain desconhecida: {nome!r}")
    try:
        novo = cache.memo(f"onchain_{nome}_recente", 12, lambda: _baixar(nome))
    except Exception:  # noqa: BLE001 — limite do plano grátis ou fonte fora: vale o histórico salvo
        novo = None
    if novo is not None and len(novo):
        hist = cache.acumular_serie(f"onchain_{nome}_historico", novo.to_frame("v"))
    else:
        hist = cache.ler(f"onchain_{nome}_historico")
    if hist is None or len(hist) == 0:
        raise RuntimeError("SOPR indisponível agora (limite diário do plano grátis da BGeometrics ou fonte fora)")
    return hist["v"].astype(float)
