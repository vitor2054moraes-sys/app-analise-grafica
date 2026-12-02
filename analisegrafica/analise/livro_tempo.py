"""Livro no tempo e regiões do livro (sessão 18) — puro, sem I/O.

Pedido do usuário: das leituras de "região de liquidez", a 2 ("onde há ordens paradas no livro"), só para cripto (para
ações dos EUA o livro é pago). O coletor guarda o livro INTEIRO lido da Hyperliquid em médias de 5 min (blocos) por até
30 dias; aqui ele vira:

- **Mapa preço × tempo**: o dinheiro parado em cada faixa de preço, por coluna de tempo (blocos vizinhos se juntam em
  períodos longos), separado em ordens de compra e de venda.
- **Regiões do livro**: faixas onde ordens GRANDES ficaram paradas por muito tempo. O livro é sempre mais grosso colado no
  preço; para não confundir isso com "região", cada faixa é comparada com o TÍPICO à mesma distância do preço (mediana do
  período, por lado, em degraus de DIST_PASSO). Num bloco, a faixa é "forte" se tem pelo menos FORTE_MULT × o típico.
  A persistência de um preço = blocos em que estava forte ÷ blocos em que foi lido. Região = faixas vizinhas com
  persistência ≥ PERSISTE_MIN, lidas em pelo menos MEDIDO_MIN blocos.

Mede onde havia ordens; NÃO diz que o preço reage ali — com poucos dias de livro guardado, não há teste contra o acaso
(princípio 2), e a tela diz isso. Ordem parada pode ser cancelada a qualquer momento (as paredes retiradas da sessão 13).
"""
from __future__ import annotations

import math

import numpy as np

from .. import config_cripto as cfg
from .cripto_vivo import passo_bonito

LADOS = ("compra", "venda")


def _grade(lo: float, hi: float, passo_min: float, preco: float, linhas_max: int) -> tuple[float, float, int]:
    """(início, passo, nº de linhas) da grade de preço: passo "bonito", nunca menor que o maior passo guardado
    (senão sobrariam linhas vazias entre as faixas) e com no máximo ~`linhas_max` linhas."""
    passo = max(passo_min, passo_bonito(preco))
    while (hi - lo) / passo > linhas_max:
        passo = max(passo * 2, passo_bonito(preco, passo * 2 / preco))
    inicio = math.floor(lo / passo) * passo
    return inicio, passo, max(1, math.ceil((hi - inicio) / passo - 1e-9))


def tipico(dist_idx: np.ndarray, lado: np.ndarray, dens: np.ndarray, vizinhos: int = cfg.DIST_VIZINHOS) -> np.ndarray:
    """Mediana da densidade (US$ por fração de preço) do mesmo lado a até `vizinhos` degraus de distância, em todo o
    período, devolvida linha a linha. Os vizinhos importam: com o preço parado, cada degrau tem UM preço só, e uma parede
    que nunca sai viraria o próprio "típico" (achado no teste sintético)."""
    out = np.full(len(dens), np.nan)
    for ld in (0, 1):
        do_lado = lado == ld
        for d in np.unique(dist_idx[do_lado]):
            perto = do_lado & (np.abs(dist_idx - d) <= vizinhos)
            out[do_lado & (dist_idx == d)] = np.median(dens[perto])
    return out


def montar(blocos: list[tuple], faixas: list[tuple], preco: float, desde_ms: int, ate_ms: int,
           colunas_max: int = cfg.LIVRO_COLUNAS_MAX, linhas_max: int = cfg.LIVRO_LINHAS_MAX) -> dict:
    """blocos = [(ts, preço médio, fotos)]; faixas = [(ts, lado, início, passo, US$ médio)] — o que a base guardou."""
    bloco_ms = cfg.LIVRO_TEMPO_S * 1000
    span = max(bloco_ms, ate_ms - desde_ms)
    col_ms = max(bloco_ms, math.ceil(span / colunas_max / bloco_ms) * bloco_ms)
    n_col = max(1, math.ceil(span / col_ms))
    base = {"desde": desde_ms, "ate": ate_ms, "coluna_ms": col_ms, "blocos": len(blocos),
            "horas_lidas": len(blocos) * cfg.LIVRO_TEMPO_S / 3600, "cobertura": min(1.0, len(blocos) * bloco_ms / span),
            "primeiro": blocos[0][0] if blocos else None, "ultimo": blocos[-1][0] if blocos else None,
            "preco": preco, "regioes": [], "colunas": [], "bordas": [], "max_celula": 0.0}
    if not blocos or not faixas:
        return base

    bts = np.array([b[0] for b in blocos], dtype=np.int64)
    bpreco = np.array([b[1] for b in blocos], float)
    ts = np.array([f[0] for f in faixas], dtype=np.int64)
    lado = np.array([0 if f[1] == "compra" else 1 for f in faixas], dtype=np.int64)
    ini = np.array([f[2] for f in faixas], float)
    passo = np.array([f[3] for f in faixas], float)
    usd = np.array([f[4] for f in faixas], float)
    bi = np.searchsorted(bts, ts)                      # bloco de cada faixa (as faixas sem bloco ficam de fora)
    ok = (bi < len(bts)) & (bts[np.minimum(bi, len(bts) - 1)] == ts)
    bi, lado, ini, passo, usd = bi[ok], lado[ok], ini[ok], passo[ok], usd[ok]
    if not len(bi):
        return base
    meio = bpreco[bi]
    centro = ini + passo / 2
    dist_idx = np.minimum((np.abs(centro / meio - 1) / cfg.DIST_PASSO).astype(np.int64), 999)
    dens = usd / (passo / meio)                        # US$ por fração do preço: passos diferentes ficam comparáveis
    tip = tipico(dist_idx, lado, dens)
    with np.errstate(divide="ignore", invalid="ignore"):
        razao = np.where(tip > 0, dens / tip, 0.0)
    forte = razao >= cfg.FORTE_MULT

    # grade de preço (cada faixa vai para a linha do seu centro: a grade nunca é mais fina que as faixas)
    g0, gp, n_lin = _grade(float(ini.min()), float((ini + passo).max()), float(passo.max()), preco, linhas_max)
    lin = np.clip(((centro - g0) / gp).astype(np.int64), 0, n_lin - 1)
    bordas = [g0 + gp * k for k in range(n_lin + 1)]

    # mapa: média por coluna de tempo (US$ somados no bloco ÷ blocos da coluna)
    col_bloco = np.clip((bts - desde_ms) // col_ms, 0, n_col - 1)
    blocos_por_col = np.bincount(col_bloco, minlength=n_col)
    mapa = np.zeros((n_col, n_lin, 2))
    np.add.at(mapa, (col_bloco[bi], lin, lado), usd)
    medido = np.zeros((n_col, n_lin, 2), dtype=bool)
    medido[col_bloco[bi], lin, lado] = True
    with np.errstate(invalid="ignore"):
        mapa = mapa / np.maximum(blocos_por_col, 1)[:, None, None]
    meio_col = np.bincount(col_bloco, weights=bpreco, minlength=n_col) / np.maximum(blocos_por_col, 1)
    colunas = []
    for c in range(n_col):
        if not blocos_por_col[c]:
            continue
        colunas.append({"inicio": int(desde_ms + c * col_ms), "fim": int(min(ate_ms, desde_ms + (c + 1) * col_ms)),
                        "meio": float(meio_col[c]), "blocos": int(blocos_por_col[c]),
                        **{nome: [round(float(mapa[c, r, k]), 0) if medido[c, r, k] else None for r in range(n_lin)]
                           for k, nome in enumerate(LADOS)}})

    # persistência por linha de preço (blocos de 5 min: lido × forte), juntando os dois lados
    nb = len(bts)
    par = bi * n_lin + lin
    lidos = np.unique(par)
    n_medido = np.bincount(lidos % n_lin, minlength=n_lin)
    fortes = np.unique(par[forte])
    n_forte = np.bincount(fortes % n_lin, minlength=n_lin)
    lado_forte = [np.bincount(np.unique(par[forte & (lado == k)]) % n_lin, minlength=n_lin) for k in (0, 1)]
    usd_forte = np.bincount(lin[forte], weights=usd[forte], minlength=n_lin)
    with np.errstate(divide="ignore", invalid="ignore"):
        persist = np.where(n_medido >= cfg.MEDIDO_MIN, n_forte / np.maximum(n_medido, 1), 0.0)
    ultimo_forte = np.full(n_lin, -1, dtype=np.int64)
    np.maximum.at(ultimo_forte, lin[forte], bi[forte])
    primeiro_forte = np.full(n_lin, nb, dtype=np.int64)
    np.minimum.at(primeiro_forte, lin[forte], bi[forte])

    # regiões = linhas vizinhas persistentes (um buraco de uma linha não quebra a região)
    boas = persist >= cfg.PERSISTE_MIN
    grupos, r = [], 0
    while r < n_lin:
        if not boas[r]:
            r += 1
            continue
        a = b = r
        while b + 1 < n_lin and (boas[b + 1] or (b + 2 < n_lin and boas[b + 2])):
            b += 1
        while not boas[b]:
            b -= 1
        grupos.append((a, b))
        r = b + 1
    regioes = []
    for a, b in grupos:
        sl = slice(a, b + 1)
        nf = int(n_forte[sl].sum())
        compra, venda = int(lado_forte[0][sl].sum()), int(lado_forte[1][sl].sum())
        de, ate = bordas[a], bordas[b + 1]
        lado_txt = "compra" if compra >= 2 * venda else "venda" if venda >= 2 * compra else "os_dois"
        if de <= preco <= ate:
            onde, dist = "dentro", 0.0
        elif preco > ate:
            onde, dist = "acima", preco / ate - 1      # o preço está acima da região
        else:
            onde, dist = "abaixo", preco / de - 1
        ult = int(ultimo_forte[sl].max())
        regioes.append({"de": de, "ate": ate, "persistencia": float(persist[sl].max()),
                        "persistencia_media": float(n_forte[sl].sum() / max(1, n_medido[sl].sum())),
                        "horas_lidas": float(n_medido[sl].max() * cfg.LIVRO_TEMPO_S / 3600),
                        "usd_tipico": float(usd_forte[sl].sum() / max(1, nf)), "lado": lado_txt,
                        "blocos_compra": compra, "blocos_venda": venda,
                        "primeira_vez": int(bts[int(primeiro_forte[sl].min())]) if nf else None,
                        "ultima_vez": int(bts[ult]) if ult >= 0 else None, "agora": bool(ult == nb - 1),
                        "onde": onde, "distancia": dist})
    regioes.sort(key=lambda z: -(z["persistencia_media"] * z["usd_tipico"]))
    regioes = sorted(regioes[:cfg.MAX_REGIOES_LIVRO], key=lambda z: -z["de"])
    mx = max((v for c in colunas for k in LADOS for v in c[k] if v is not None), default=0.0)
    return base | {"colunas": colunas, "bordas": bordas, "max_celula": float(mx), "regioes": regioes,
                   "persistencia": [float(x) for x in persist], "lido_blocos": [int(x) for x in n_medido]}
