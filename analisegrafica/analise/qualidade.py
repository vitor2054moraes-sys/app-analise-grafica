"""Qualidade de dados: reconcilia o intraday com o volume OFICIAL diário.

Problema encontrado na sessão 1: no Yahoo, as barras de 1 min de ações dos EUA
(AAPL, MSFT) somam 1,5x–3,5x o volume oficial do dia, com barras "fantasma" de
15–18 milhões de ações em UM minuto (US$ 6 bi — impossível). Sem tratar isso,
a ferramenta apontaria "operações de grande capital" que não existiram.
B3 (PETR4) veio consistente (soma ~0,75x o oficial, normal porque os leilões
e o after-market não entram nas barras).

Regras (por dia) — o volume OFICIAL é o juiz:
  0. Se a soma das barras do dia é compatível com o oficial (<= 1,15x),
     barras enormes (> fração máxima abaixo) são REAIS: marcadas como
     "bloco" (negócio direto / cruzamento) — grande capital confirmado.
  1. Se a soma NÃO é compatível, barra com volume > fração máxima do
     volume oficial do dia (1m: 8%, 5m: 15%, 60m: 50%) -> suspeita.
  2. Se a soma do dia ainda passa de 1,15x o oficial, as barras mais
     anômalas (volume / mediana do mesmo horário) são cortadas uma a uma até
     a soma voltar a <= 1,0x o oficial.
Barras suspeitas têm o volume substituído pela mediana daquele horário e são
listadas no relatório ("prints suspeitos").
Se o dia ainda não tem volume oficial (pregão de hoje), usa a mediana dos
últimos 20 dias como referência, com tolerância maior (1,5x).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FRACAO_MAX = {"1m": 0.08, "2m": 0.10, "5m": 0.15, "15m": 0.25, "30m": 0.35, "60m": 0.50}


def reconciliar(intr: pd.DataFrame, vol_diario: pd.Series, intervalo: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Retorna (intraday_limpo, barras_suspeitas, conferencia_por_dia)."""
    if intr is None or intr.empty:
        return intr, pd.DataFrame(), pd.DataFrame()
    x = intr.copy()
    x["volume"] = x["volume"].astype(float)
    x["volume_original"] = x["volume"]
    x["suspeito"] = False
    x["bloco"] = False
    slot = x.index.strftime("%H:%M")
    med_slot = x.groupby(slot)["volume"].transform("median").clip(lower=1)
    dias = pd.Series(x.index.date, index=x.index)
    oficial = vol_diario.copy()
    oficial.index = pd.Index([pd.Timestamp(i).date() for i in oficial.index])
    ref_mediana = float(vol_diario.tail(20).median()) if len(vol_diario) else np.nan
    fmax = FRACAO_MAX.get(intervalo, 0.15)
    # razão TÍPICA intraday/oficial do papel (o intraday do Yahoo deixa de fora
    # leilões e parte do fora-de-bolsa: ~0,75). Bloco REAL entra no intraday E no
    # oficial -> razão não muda; print FANTASMA só no intraday -> razão sobe.
    somas = x.groupby(dias.values)["volume"].sum()
    razoes = [somas[d] / oficial[d] for d in somas.index if d in oficial.index and oficial[d] > 0]
    r_tip = float(np.clip(np.median(razoes), 0.5, 1.0)) if len(razoes) >= 3 else 0.85

    conf = []
    for dia, idx in x.groupby(dias.values).groups.items():
        ref = oficial.get(dia, np.nan)
        estimado = not (pd.notna(ref) and ref > 0)
        if estimado:
            ref = ref_mediana
        if not (pd.notna(ref) and ref > 0):
            continue
        tol = 1.5 if estimado else 1.15
        alvo = r_tip * ref  # quanto o intraday DEVERIA somar neste dia
        bloco = x.loc[idx]
        grande = bloco.index[bloco["volume"] > fmax * ref]
        soma = bloco["volume"].sum()
        inconsistente = soma > tol * alvo
        if not inconsistente:
            # o oficial CONFIRMA o volume do dia -> barra enorme é negócio real
            # (bloco / negócio direto / cruzamento): é exatamente o grande capital
            x.loc[grande, "bloco"] = True
        else:
            # regra 1: barra individualmente impossível num dia inconsistente ->
            # limita ao máximo plausível (não à mediana: num dia de evento real,
            # como a queda da NVDA em 12/11/2026, isso apagaria o volume legítimo)
            x.loc[grande, "volume"] = fmax * ref
            x.loc[grande, "suspeito"] = True
            soma = x.loc[idx, "volume"].sum()
        # regra 2: dia inconsistente -> apara as barras mais anômalas até a soma
        # bater com o esperado (alvo = razão típica x oficial; senão um fantasma limitado na regra 1
        # ainda apareceria como "grande negócio" falso)
        if inconsistente:
            anomalia = (x.loc[idx, "volume"] / med_slot[idx]).sort_values(ascending=False)
            for i in anomalia.index:
                if soma <= alvo:
                    break
                excesso = x.at[i, "volume"] - med_slot[i]
                if excesso <= 0:
                    break
                corte = min(excesso, soma - alvo)  # só o necessário: não apaga a barra real inteira
                x.at[i, "volume"] -= corte
                x.at[i, "suspeito"] = True
                soma -= corte
        # regra 3: se nem cortando as barras anômalas a soma fecha, o dia
        # inteiro veio em escala errada -> reescala proporcionalmente
        reescalado = False
        if soma > tol * alvo:
            x.loc[idx, "volume"] = x.loc[idx, "volume"] * (alvo / soma)
            reescalado = True
        conf.append(
            {
                "dia": dia,
                "volume_oficial": ref if not estimado else np.nan,
                "referencia": "mediana 20d" if estimado else "oficial",
                "soma_original": float(x.loc[idx, "volume_original"].sum()),
                "soma_limpa": float(x.loc[idx, "volume"].sum()),
                "razao_original": float(x.loc[idx, "volume_original"].sum() / ref),
                "razao_limpa": float(x.loc[idx, "volume"].sum() / ref),
                "barras_suspeitas": int(x.loc[idx, "suspeito"].sum()),
                "blocos_confirmados": int(x.loc[idx, "bloco"].sum()),
                "dia_reescalado": reescalado,
                "razao_tipica": r_tip,
            }
        )
    susp = x[x["suspeito"]][["open", "high", "low", "close", "volume_original", "volume"]].rename(
        columns={"volume_original": "volume_informado", "volume": "volume_usado"}
    )
    return x.drop(columns=["volume_original"]), susp, pd.DataFrame(conf)


def completar_diario(diario: pd.DataFrame, intr: pd.DataFrame, vol_oficial: pd.Series | None = None) -> tuple[pd.DataFrame, list]:
    """Se o intraday já tem pregões que o diário oficial ainda não publicou,
    monta o candle diário a partir do intraday. Volume: o OFICIAL, se o Yahoo
    já publicou; senão a soma intraday ajustada pela razão típica
    oficial/intraday dos dias anteriores."""
    if intr is None or intr.empty or diario.empty:
        return diario, []
    dias_i = pd.Series(intr.index.date, index=intr.index)
    ultimo = diario.index.max().date()
    novos = sorted(d for d in set(dias_i) if d > ultimo)
    if not novos:
        return diario, []
    soma = intr["volume"].groupby(dias_i.values).sum()
    comuns = [d for d in soma.index if pd.Timestamp(d) in diario.index][-10:]
    razao = float(np.median([diario.loc[pd.Timestamp(d), "volume"] / soma[d] for d in comuns])) if comuns else 1.0
    linhas = []
    for d in novos:
        b = intr[dias_i.values == d]
        vol = b["volume"].sum() * razao
        if vol_oficial is not None and pd.Timestamp(d) in vol_oficial.index:
            vol = float(vol_oficial[pd.Timestamp(d)])
        linhas.append(
            pd.Series(
                {"open": b["open"].iloc[0], "high": b["high"].max(), "low": b["low"].min(), "close": b["close"].iloc[-1],
                 "volume": vol},
                name=pd.Timestamp(d),
            )
        )
    extra = pd.DataFrame(linhas)
    extra.index.name = diario.index.name
    return pd.concat([diario, extra]).sort_index(), [str(d) for d in novos]
