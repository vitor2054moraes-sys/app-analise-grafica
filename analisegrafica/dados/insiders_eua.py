"""EUA: negociações de insiders (SEC Form 4) e posições institucionais (13F).

Fonte: yfinance (que lê os formulários da SEC já consolidados pelo Yahoo).
O "tipo de operação" vem do código do Form 4:
  P = compra no mercado (sinal mais forte: dinheiro do próprio bolso)
  S = venda no mercado
  A = concessão (remuneração), M = exercício de opção, G = doação,
  F = retenção de ações para pagar imposto.
Só P e S entram no saldo "dinheiro entrando/saindo".
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
import yfinance as yf

from .. import cache

_REGRAS = [
    (r"^purchase", "Compra no mercado", "P", 1),
    (r"^sale", "Venda no mercado", "S", -1),
    (r"award|grant", "Concessão (remuneração)", "A", 0),
    (r"exercise|conversion", "Exercício de opção", "M", 0),
    (r"gift", "Doação", "G", 0),
    (r"tax|payment of exercise", "Retenção p/ imposto", "F", 0),
]


def _classificar(texto: str) -> tuple[str, str, int]:
    t = (texto or "").strip().lower()
    for padrao, nome, cod, sinal in _REGRAS:
        if re.search(padrao, t):
            return nome, cod, sinal
    return ("Outro / não informado", "?", 0)


def _preco(texto: str) -> float:
    nums = re.findall(r"(\d+(?:\.\d+)?)", (texto or "").replace(",", ""))
    if not nums:
        return np.nan
    vals = [float(n) for n in nums[:2]]
    return float(np.mean(vals))


def transacoes(ticker: str) -> pd.DataFrame:
    def baixar():
        df = yf.Ticker(ticker).insider_transactions
        return df if df is not None else pd.DataFrame()

    bruto = cache.memo(f"insiders_eua_{ticker}", 12, baixar)
    if bruto is None or bruto.empty:
        return pd.DataFrame()
    linhas = []
    for _, r in bruto.iterrows():
        nome, cod, sinal = _classificar(str(r.get("Text", "")))
        acoes = float(r.get("Shares") or 0)
        valor = float(r.get("Value") or 0) if pd.notna(r.get("Value")) else np.nan
        linhas.append(
            {
                "data": pd.to_datetime(r.get("Start Date")),
                "insider": str(r.get("Insider", "")).title(),
                "cargo": str(r.get("Position", "")),
                "tipo": nome,
                "codigo": cod,
                "sinal": sinal,
                "acoes": acoes,
                "valor": valor,
                "preco_medio": _preco(str(r.get("Text", ""))),
                "propriedade": "Direta" if str(r.get("Ownership", "")) == "D" else "Indireta",
                "texto": str(r.get("Text", "")),
            }
        )
    df = pd.DataFrame(linhas).sort_values("data", ascending=False)
    df["valor_assinado"] = df["valor"].fillna(0) * df["sinal"]
    return df.reset_index(drop=True)


def institucionais(ticker: str) -> pd.DataFrame:
    def baixar():
        t = yf.Ticker(ticker)
        partes = []
        for attr, origem in (("institutional_holders", "Institucional (13F)"), ("mutualfund_holders", "Fundo mútuo")):
            try:
                x = getattr(t, attr)
                if x is not None and len(x):
                    x = x.copy()
                    x["origem"] = origem
                    partes.append(x)
            except Exception:
                pass
        return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()

    df = cache.memo(f"inst_{ticker}", 24, baixar)
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.rename(
        columns={
            "Date Reported": "data_ref",
            "Holder": "detentor",
            "pctHeld": "pct_capital",
            "Shares": "acoes",
            "Value": "valor",
            "pctChange": "variacao_trimestre",
        }
    )
    return df.sort_values("variacao_trimestre", ascending=False).reset_index(drop=True)


def resumo(df: pd.DataFrame, dias: int = 90, hoje: pd.Timestamp | None = None) -> dict:
    if df is None or df.empty:
        return {"disponivel": False}
    hoje = hoje or pd.Timestamp.today().normalize()
    rec = df[df["data"] >= hoje - pd.Timedelta(days=dias)]
    mercado = rec[rec["sinal"] != 0]
    return {
        "disponivel": True,
        "janela_dias": dias,
        "n_compras": int((mercado["sinal"] > 0).sum()),
        "n_vendas": int((mercado["sinal"] < 0).sum()),
        "valor_compras": float(mercado.loc[mercado["sinal"] > 0, "valor"].sum()),
        "valor_vendas": float(mercado.loc[mercado["sinal"] < 0, "valor"].sum()),
        "saldo": float(mercado["valor_assinado"].sum()),
        "insiders_distintos": int(mercado["insider"].nunique()),
    }
