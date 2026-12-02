"""Suporte e resistência (sessão 25) — puro, sem I/O.

Pedido do usuário: "no alerta, pontos de suporte e resistência".

- **Pivô** = topo (fundo) de PIVO_K pregões de cada lado: a máxima (mínima) da barra é maior (menor) que as PIVO_K antes
  e não é superada nas PIVO_K depois — o mesmo critério dos topos e fundos iguais, com um swing maior (5 de cada lado =
  11 pregões). Só fica conhecido PIVO_K pregões depois: nada olha o futuro.
- **Nível** = pivôs próximos (até TOL_ATR × ATR(14) um do outro) viram UM nível, no preço médio deles; `toques` = quantos
  pivôs formaram o nível (2 ou mais = o preço virou ali mais de uma vez).
- **Papel** pela posição de agora: nível ABAIXO do fechamento anterior = suporte; ACIMA = resistência. Por isso um topo
  rompido passa a contar como suporte (a "troca de papel" que a análise gráfica descreve).
- **Janela** = os últimos N meses de pregões ANTES do pregão de agora (3, 6 ou 12; as mesmas das regiões de liquidez).
- **Chegada** no pregão: a resistência mais perto acima e o suporte mais perto abaixo do fechamento anterior; o preço
  "chegou" a um deles como nos alertas de média (cruzou, tocou ou — com margem — chegou perto). Se os dois foram
  alcançados no mesmo pregão, vale o mais perto do preço de agora.

Descreve onde o preço virou antes; não diz que vai virar de novo nem o que fazer. (O teste contra o acaso de "nível
tocado reage" já existe para topos e fundos iguais e regiões de liquidez; este alerta é um aviso de condição.)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import alertas_media as am
from .indicadores import atr as atr_wilder
from .topos_fundos_iguais import _pivos

PIVO_K = 5
TOL_ATR = 0.5
N_ATR = 14
MAX_NIVEIS = 12      # os mais fortes (mais toques; empate: o mais recente)


def niveis(df: pd.DataFrame, k: int = PIVO_K, tol_atr: float = TOL_ATR) -> list[dict]:
    """Níveis de suporte/resistência da janela `df` (OHLC diário, só pregões FECHADOS), do mais baixo ao mais alto.
    Cada um: preco, toques, topos, fundos, primeiro, ultimo (datas dos pivôs)."""
    if len(df) < 2 * k + 1 + N_ATR:
        return []
    h, l, c = (df[x].to_numpy(float) for x in ("high", "low", "close"))
    a = atr_wilder(h, l, c, N_ATR)
    tol = float(np.nanmedian(a[-N_ATR * 4:])) * tol_atr if np.isfinite(a).any() else 0.0
    pivos = [(float(h[i]), "topo", df.index[i]) for i in np.flatnonzero(_pivos(h, k, True))]
    pivos += [(float(l[i]), "fundo", df.index[i]) for i in np.flatnonzero(_pivos(l, k, False))]
    if not pivos:
        return []
    pivos.sort(key=lambda p: p[0])
    grupos: list[list[tuple]] = [[pivos[0]]]
    for p in pivos[1:]:
        g = grupos[-1]
        if tol > 0 and p[0] - np.mean([x[0] for x in g]) <= tol:
            g.append(p)
        else:
            grupos.append([p])
    out = []
    for g in grupos:
        datas = [x[2] for x in g]
        out.append({"preco": float(np.mean([x[0] for x in g])), "toques": len(g),
                    "topos": sum(1 for x in g if x[1] == "topo"), "fundos": sum(1 for x in g if x[1] == "fundo"),
                    "primeiro": min(datas).strftime("%Y-%m-%d"), "ultimo": max(datas).strftime("%Y-%m-%d")})
    if len(out) > MAX_NIVEIS:
        out = sorted(out, key=lambda n: (n["toques"], n["ultimo"]), reverse=True)[:MAX_NIVEIS]
    return sorted(out, key=lambda n: n["preco"])


def mais_perto(nivs: list[dict], ref: float) -> tuple[dict | None, dict | None]:
    """(suporte mais perto abaixo de `ref`, resistência mais perto acima de `ref`)."""
    abaixo = [n for n in nivs if n["preco"] < ref]
    acima = [n for n in nivs if n["preco"] > ref]
    return (max(abaixo, key=lambda n: n["preco"]) if abaixo else None,
            min(acima, key=lambda n: n["preco"]) if acima else None)


def chegada(nivs: list[dict], anterior: float, preco: float, minima: float | None = None, maxima: float | None = None,
            margem_pct: float = 0.0) -> tuple[dict, str, str] | None:
    """(nível, papel 'suporte'|'resistencia', como) do nível que o preço alcançou neste pregão — ou None.
    O papel é pela posição no fechamento ANTERIOR (de onde o preço veio)."""
    sup, res = mais_perto(nivs, anterior)
    achados = []
    for n, papel in ((sup, "suporte"), (res, "resistencia")):
        if n is None:
            continue
        como = am.avaliar(n["preco"], anterior, preco, minima, maxima, margem_pct)
        if como:
            achados.append((abs(preco - n["preco"]), n, papel, como))
    if not achados:
        return None
    _, n, papel, como = min(achados, key=lambda x: x[0])
    return n, papel, como
