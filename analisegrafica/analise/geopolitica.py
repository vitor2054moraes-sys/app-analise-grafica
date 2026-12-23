"""Risco geopolítico (sessão 49) — puro: onde o índice GPR está hoje em relação ao próprio passado.

O dia a dia é ruidoso (o fim de semana tem poucas notícias), então a leitura usa a MÉDIA DE 30 DIAS. O percentil
compara a média de hoje com as médias dos 10 anos anteriores, só com dados até hoje. É descrição do noticiário: não
prevê o mercado, e o app não testa isso como sinal porque a fonte revisa dias passados.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

JANELA = 30
ANOS_PERCENTIL = 10
MIN_DIAS = 365
FAIXAS = ((90, "muito_alto"), (70, "alto"), (30, "normal"), (0, "baixo"))
DISTANCIA_PICOS = 45     # dias: dois picos mais próximos que isto são o mesmo episódio


def _faixa(percentil: float) -> str:
    return next(nome for piso, nome in FAIXAS if percentil >= piso)


def picos(media: pd.Series, quantos: int = 5) -> list[dict]:
    """Os maiores valores da média de 30 dias, um por episódio (separados por pelo menos DISTANCIA_PICOS dias)."""
    out: list[tuple[pd.Timestamp, float]] = []
    for dia, v in media.sort_values(ascending=False).items():
        if all(abs((dia - d).days) >= DISTANCIA_PICOS for d, _ in out):
            out.append((dia, float(v)))
        if len(out) == quantos:
            break
    return [{"data": d.strftime("%Y-%m-%d"), "valor": v} for d, v in sorted(out)]


def resumo(df: pd.DataFrame) -> dict:
    """`df`: por dia, indice / ameacas / atos. Devolve o que a tela mostra."""
    df = df.sort_index()
    if len(df) < MIN_DIAS:
        return {"ok": False, "motivo": "histórico curto"}
    medias = df.rolling(JANELA, min_periods=JANELA).mean().dropna(subset=["indice"])
    hoje = medias.index[-1]
    m = medias["indice"]
    passado = m[(m.index < hoje) & (m.index >= hoje - pd.DateOffset(years=ANOS_PERCENTIL))]
    agora = float(m.iloc[-1])
    percentil = float((passado < agora).mean() * 100)

    def ha(dias: int) -> float | None:
        antes = m[m.index <= hoje - pd.Timedelta(days=dias)]
        return float(agora / antes.iloc[-1] - 1) if len(antes) and antes.iloc[-1] > 0 else None

    cinco = medias[medias.index >= hoje - pd.DateOffset(years=5)]
    semanal = cinco.iloc[::-1].iloc[::7].iloc[::-1]     # uma leitura por semana, terminando na última
    ameacas, atos = float(medias["ameacas"].iloc[-1]), float(medias["atos"].iloc[-1])
    return {
        "ok": True, "ate": hoje.strftime("%Y-%m-%d"), "dia": float(df["indice"].iloc[-1]), "media30": agora,
        "percentil": percentil, "faixa": _faixa(percentil), "anos_percentil": ANOS_PERCENTIL,
        "var_30d": ha(30), "var_1a": ha(365),
        "ameacas": ameacas if np.isfinite(ameacas) else None, "atos": atos if np.isfinite(atos) else None,
        "serie": [[d.strftime("%Y-%m-%d"), float(v)] for d, v in semanal["indice"].items()],
        "picos": picos(cinco["indice"]),
    }
