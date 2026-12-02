"""Topos e fundos iguais — regiões CANDIDATAS de stops (sessão 18) — puro, sem I/O.

Pedido do usuário: das leituras de "região de liquidez", a 3 ("onde estariam os stops"), do único jeito que dá com dados
públicos: marcar TOPOS e FUNDOS IGUAIS. Onde as ordens de stop estão de fato não é público; o mapa de liquidações
estimadas continua fora (ADR-21).

- **Topo (fundo)** = pivô de PIVO_K barras de cada lado: a máxima (mínima) da barra é maior (menor) que as PIVO_K antes
  e não é superada nas PIVO_K depois. Só fica conhecido PIVO_K pregões depois (confirmação) — sem olhar o futuro.
- Um topo fica **de pé** enquanto nenhuma máxima posterior o alcança. Se um topo novo se forma ABAIXO de um topo de pé, a
  no máximo TOL_ATR × ATR(14) dele e a pelo menos MIN_SEP pregões, os dois são **topos iguais**: o preço voltou ao mesmo
  lugar e não passou. A leitura corrente é que logo acima deles se juntam stops (de quem vendeu) e ordens de entrada na
  rompida. Fundos iguais são o espelho. Um nível vale por até `janela` pregões depois do último pivô.
- **Chegada**: o primeiro pregão cuja máxima alcança o nível (topos) ou cuja mínima alcança o nível (fundos). Depois disso
  o nível foi tocado (os stops, se havia, foram acionados) e sai da lista.

Teste contra o acaso (princípio 2), com o mesmo desfecho das regiões de liquidez: barreira dupla SIMÉTRICA de
K_ATR × ATR em volta do nível, pelos fechamentos, até HORIZONTE pregões — "reagiu" = voltou para o lado de onde veio;
"atravessou" = seguiu além. Duas comparações para cada lado:
- contra **um nível qualquer**: as bordas das N_FAIXAS faixas da janela (o mesmo "nível qualquer" das regiões),
  tocadas nos mesmos dias e na mesma direção;
- contra **um topo (fundo) isolado**: o primeiro toque de um pivô que não fez par — separa o efeito de ser "igual".
Casos sem sobreposição (um a cada HORIZONTE pregões), binomial, Benjamini-Hochberg nos 4 testes, metades do histórico.
As duas leituras correntes vão em sentidos opostos ("varre os stops e volta" × "rompe e segue"), então o teste é
BILATERAL: há vantagem quando a diferença passa na correção e tem o mesmo sinal nas duas metades; a tela diz para que lado.
Descreve o que aconteceu; não diz o que fazer.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from scipy import stats

from .backtest import benjamini_hochberg
from .indicadores import atr as atr_wilder
from .probabilidade import wilson
from .regioes_liquidez import (FDR_MAX, HORIZONTE, K_ATR, MIN_EVENTOS, MIN_POR_METADE, N_ATR, N_FAIXAS, _desfechos,
                               _sem_sobreposicao)

PIVO_K = 2            # barras de cada lado do pivô (o "fractal" de 5 barras)
TOL_ATR = 0.5         # "iguais" = a no máximo meio ATR(14) um do outro
# calibrado num passeio aleatório de 10 anos (sessão 18): com 3 barras e 1/4 de ATR saíam 12–19 chegadas sem
# sobreposição — abaixo dos 30 casos do teste; com 2 barras e meio ATR, 30–39
MIN_SEP = 5           # pregões entre os dois pivôs (senão é o mesmo movimento)
SENTIDO = {"topos": -1.0, "fundos": 1.0}   # topos: o preço chega por baixo (reagir = voltar para baixo); fundos: o espelho
REFERENCIA = {("topos", "qualquer"): "um nível qualquer", ("fundos", "qualquer"): "um nível qualquer",
              ("topos", "isolado"): "um topo isolado", ("fundos", "isolado"): "um fundo isolado"}
TESTES = {
    ("topos", "qualquer"): ("Topos iguais × um nível qualquer", "chegou por baixo"),
    ("fundos", "qualquer"): ("Fundos iguais × um nível qualquer", "chegou por cima"),
    ("topos", "isolado"): ("Topos iguais × um topo isolado", "chegou por baixo"),
    ("fundos", "isolado"): ("Fundos iguais × um fundo isolado", "chegou por cima"),
}


@dataclass
class Nivel:
    tipo: str                  # "topos" | "fundos"
    nivel: float               # o extremo do grupo: a maior máxima (topos) ou a menor mínima (fundos)
    outro: float               # o outro extremo dos pivôs (a faixa do grupo é [min, max] dos dois)
    pivos: list                # [(barra, preço)]
    confirmado: int            # barra em que o último pivô foi confirmado
    formado: int | None = None # barra em que virou "iguais" (2º pivô confirmado)
    tol: float = 0.0           # a tolerância usada quando virou "iguais"
    tocado: int | None = None

    @property
    def iguais(self) -> bool:
        return len(self.pivos) >= 2


def _pivos(x: np.ndarray, k: int, topo: bool) -> np.ndarray:
    """Barra i é pivô se é o extremo estrito das k anteriores e não é superada nas k seguintes (empate: vale a 1ª)."""
    n = len(x)
    out = np.zeros(n, dtype=bool)
    if n < 2 * k + 1:
        return out
    w = sliding_window_view(np.asarray(x, float), 2 * k + 1)
    centro, esq, dir_ = w[:, k], w[:, :k], w[:, k + 1:]
    with np.errstate(invalid="ignore"):
        ok = ((centro > esq.max(axis=1)) & (centro >= dir_.max(axis=1)) if topo
              else (centro < esq.min(axis=1)) & (centro <= dir_.min(axis=1)))
    out[k:n - k] = ok
    return out


def varrer(h: np.ndarray, l: np.ndarray, a: np.ndarray, janela: int, k: int = PIVO_K, tol_atr: float = TOL_ATR,
           min_sep: int = MIN_SEP) -> tuple[list[Nivel], list[Nivel]]:
    """Percorre as barras em ordem, só com o que já se sabia em cada uma. Devolve (tocados, de_pé): os níveis na ordem
    em que foram tocados (iguais e isolados) e os que estão de pé no fim."""
    n = len(h)
    pt, pf = _pivos(h, k, True), _pivos(l, k, False)
    vivos: dict[str, list[Nivel]] = {"topos": [], "fundos": []}
    tocados: list[Nivel] = []
    for t in range(n):
        # 1) toques de hoje — só níveis confirmados ANTES de hoje (os de hoje nascem no passo 2)
        for tipo in ("topos", "fundos"):
            resta = []
            for nv in vivos[tipo]:
                if (h[t] >= nv.nivel) if tipo == "topos" else (l[t] <= nv.nivel):
                    nv.tocado = t
                    tocados.append(nv)
                elif t - nv.pivos[-1][0] <= janela:
                    resta.append(nv)          # passou da janela sem ser tocado: sai sem evento
            vivos[tipo] = resta
        # 2) pivô confirmado hoje (a barra t − k)
        i = t - k
        if i < k:
            continue
        tol = tol_atr * a[t] if np.isfinite(a[t]) else np.nan
        for tipo, eh, x in (("topos", pt[i], h), ("fundos", pf[i], l)):
            if not eh:
                continue
            p = float(x[i])
            par = None
            if np.isfinite(tol) and tol > 0:
                # os de pé estão todos além de p (senão teriam sido tocados): basta a distância
                perto = [nv for nv in vivos[tipo] if abs(nv.nivel - p) <= tol]
                cands = [nv for nv in perto if i - nv.pivos[-1][0] >= min_sep]
                if perto and not cands:
                    continue      # colado no último pivô do mesmo nível (< min_sep pregões): é o mesmo movimento
                if cands:
                    par = min(cands, key=lambda nv: abs(nv.nivel - p))
            if par is None:
                vivos[tipo].append(Nivel(tipo, p, p, [(i, p)], t))
                continue
            par.pivos.append((i, p))
            par.outro = min(par.outro, p) if tipo == "topos" else max(par.outro, p)
            par.confirmado = t
            if par.formado is None:
                par.formado, par.tol = t, float(tol)
    return tocados, vivos["topos"] + vivos["fundos"]


def desfecho_ate_agora(c: np.ndarray, t: int, nivel: float, tipo: str, passo: float, horizonte: int = HORIZONTE) -> str:
    """'reagiu' | 'atravessou' | 'em_aberto' (o horizonte ainda não acabou) | 'sem_desfecho' (acabou sem barreira)."""
    if not (np.isfinite(passo) and passo > 0):
        return "sem_desfecho"
    z = (c[t:t + horizonte] - nivel) * SENTIDO[tipo] / passo
    volta, passa = np.flatnonzero(z >= 1), np.flatnonzero(z <= -1)
    iv = volta[0] if len(volta) else np.inf
    ip = passa[0] if len(passa) else np.inf
    if iv < ip:
        return "reagiu"
    if ip < iv:
        return "atravessou"
    return "em_aberto" if t + horizonte > len(c) else "sem_desfecho"


# ------------------------------------------------------------------ situação de agora
def niveis_de(df: pd.DataFrame, janela: int) -> dict:
    """Topos e fundos iguais de pé no último pregão (pregões FECHADOS em `df`) e os tocados dentro da janela."""
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    n = len(c)
    a = atr_wilder(h, l, c, N_ATR)
    tocados, vivos = varrer(h, l, a, janela)
    idx = df.index
    ref = float(c[-1])

    def base(nv: Nivel) -> dict:
        return {"tipo": nv.tipo, "nivel": nv.nivel, "de": min(nv.nivel, nv.outro), "ate": max(nv.nivel, nv.outro),
                "n_pivos": len(nv.pivos), "pivos": [{"quando": idx[i], "preco": p} for i, p in nv.pivos],
                "formado_em": idx[nv.formado], "tolerancia": nv.tol}

    de_pe = [base(nv) | {"distancia": nv.nivel / ref - 1, "lado": "acima" if nv.nivel > ref else "abaixo"}
             for nv in vivos if nv.iguais]
    de_pe.sort(key=lambda x: -x["nivel"])
    recentes = []
    for nv in tocados:
        if nv.iguais and nv.tocado >= n - janela:
            passo = K_ATR * a[nv.tocado - 1] if nv.tocado > 0 else np.nan
            recentes.append(base(nv) | {"tocado_em": idx[nv.tocado],
                                        "desfecho": desfecho_ate_agora(c, nv.tocado, nv.nivel, nv.tipo, passo)})
    recentes.sort(key=lambda x: x["tocado_em"], reverse=True)
    return {"de_pe": de_pe, "tocados": recentes, "preco": ref, "atr": float(a[-1]) if np.isfinite(a[-1]) else None}


# ------------------------------------------------------------------ o que aconteceu depois (contra o acaso)
def _motivo(n: int, q: float, estavel: bool, diferenca: float, referencia: str) -> tuple[str, str]:
    if n < MIN_EVENTOS:
        return "poucos", f"só {n} casos — não dá para concluir"
    if not q < FDR_MAX:
        return "sem_vantagem", f"não se distingue de {referencia}"
    if not estavel:
        return "sem_vantagem", "muda entre as metades do histórico"
    if diferenca > 0:
        return "vantagem", f"reagiu MAIS que {referencia}: o preço voltou mais vezes (bate o acaso corrigido, nas duas metades)"
    return "vantagem", f"atravessou MAIS que {referencia}: o preço seguiu além mais vezes (bate o acaso corrigido, nas duas metades)"


def estudo(df: pd.DataFrame, janela: int, k_atr: float = K_ATR, horizonte: int = HORIZONTE) -> dict:
    """O que aconteceu depois de chegar a topos e fundos iguais, em todo o histórico de `df` (pregões fechados)."""
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    n = len(c)
    a = atr_wilder(h, l, c, N_ATR)
    meio = n // 2
    tocados, _ = varrer(h, l, a, janela)
    grupos: dict[tuple[str, str], list[tuple[int, float]]] = {(t, g): [] for t in SENTIDO for g in ("iguais", "isolado")}
    for nv in tocados:
        t = nv.tocado
        if t < janela or t >= n - 1:                   # mesmo começo do "nível qualquer", que precisa da janela
            continue
        passo = k_atr * a[t - 1]
        if not (np.isfinite(passo) and passo > 0):
            continue
        r = float(_desfechos(c, t, np.array([nv.nivel]), np.array([SENTIDO[nv.tipo]]), passo, horizonte)[0])
        grupos[(nv.tipo, "iguais" if nv.iguais else "isolado")].append((t, r))

    # um nível qualquer: as bordas das faixas da janela (mínima a máxima dos `janela` pregões anteriores)
    qualquer: dict[str, list[tuple[int, float]]] = {"topos": [], "fundos": []}
    lo_w = pd.Series(l).rolling(janela).min().shift(1).to_numpy()
    hi_w = pd.Series(h).rolling(janela).max().shift(1).to_numpy()
    for t in range(janela, n - 1):
        passo = k_atr * a[t - 1]
        if not (np.isfinite(passo) and passo > 0 and np.isfinite(lo_w[t]) and hi_w[t] > lo_w[t]):
            continue
        bordas = np.linspace(lo_w[t], hi_w[t], N_FAIXAS + 1)
        ant = c[t - 1]
        for tipo, toca in (("topos", (ant < bordas) & (h[t] >= bordas)), ("fundos", (ant > bordas) & (l[t] <= bordas))):
            niv = bordas[toca]
            if len(niv):
                for r in _desfechos(c, t, niv, np.full(len(niv), SENTIDO[tipo]), passo, horizonte):
                    qualquer[tipo].append((t, float(r)))

    def taxa(lista, sel=lambda t: True) -> tuple[float, int]:
        r = np.array([x for t, x in lista if sel(t) and np.isfinite(x)])
        return (float(r.mean()) if len(r) else float("nan")), len(r)

    refs = {}
    for tipo in SENTIDO:
        for nome, lista in (("qualquer", qualquer[tipo]), ("isolado", grupos[(tipo, "isolado")])):
            p0, n0 = taxa(lista)
            refs[f"{tipo}|{nome}"] = {"p_reagiu": p0, "n": n0, "nome": REFERENCIA[(tipo, nome)],
                                      "metades": [taxa(lista, lambda t: t < meio)[0], taxa(lista, lambda t: t >= meio)[0]]}
    linhas, pvals = [], {}
    for (tipo, ref), (nome, chegada) in TESTES.items():
        brutos = grupos[(tipo, "iguais")]
        validos = _sem_sobreposicao(sorted((t, r) for t, r in brutos if np.isfinite(r)), horizonte)
        indefinidos = sum(1 for _, r in brutos if not np.isfinite(r))
        nn = len(validos)
        k = int(sum(r for _, r in validos))
        p, ic_lo, ic_hi = wilson(k, nn)
        rb = refs[f"{tipo}|{ref}"]
        p0 = rb["p_reagiu"]
        pval = float(stats.binomtest(k, nn, p0).pvalue) if nn and 0 < p0 < 1 else float("nan")
        diferenca = p - p0 if nn and np.isfinite(p0) else float("nan")
        metades = []
        for parte, sel in enumerate((lambda t: t < meio, lambda t: t >= meio)):
            rs = [r for t, r in validos if sel(t)]
            b = rb["metades"][parte]
            metades.append(float(np.mean(rs) - b) if len(rs) >= MIN_POR_METADE and np.isfinite(b) else None)
        sinal = np.sign(diferenca) if np.isfinite(diferenca) else 0
        estavel = bool(None not in metades and sinal != 0 and np.sign(metades[0]) == np.sign(metades[1]) == sinal)
        chave = f"{tipo}|{ref}"
        if np.isfinite(pval):
            pvals[chave] = pval
        linhas.append({"tipo": tipo, "referencia": ref, "nome": nome, "chegada": chegada, "n": nn, "reagiu": k,
                       "p_reagiu": p, "ic": [ic_lo, ic_hi], "p_base": p0, "n_base": rb["n"], "diferenca": diferenca,
                       "p_valor": pval, "metades": metades, "estavel": estavel, "indefinidos": indefinidos,
                       "_chave": chave})
    q = benjamini_hochberg(pvals)
    for ln in linhas:
        ln["q"] = q.get(ln.pop("_chave"), float("nan"))
        ln["veredito"], ln["motivo"] = _motivo(ln["n"], ln["q"], ln["estavel"], ln["diferenca"],
                                               REFERENCIA[(ln["tipo"], ln["referencia"])])
    return {"testes": linhas, "referencias": refs, "k_atr": k_atr, "horizonte": horizonte, "janela_barras": janela,
            "pivo_k": PIVO_K, "tol_atr": TOL_ATR, "min_sep": MIN_SEP,
            "inicio": df.index[janela] if n > janela else None, "fim": df.index[-1] if n else None,
            "n_testes": len(pvals),
            "observacao": (f"Cada chegada a topos (fundos) iguais conta uma vez a cada {horizonte} pregões. Barreiras de "
                           f"{k_atr:g} ATR para os dois lados do nível: \"reagiu\" = fechou {k_atr:g} ATR de volta antes de "
                           f"fechar {k_atr:g} ATR além. Comparado com um nível qualquer da janela (nos mesmos dias e na mesma "
                           f"direção) e com o primeiro toque de um topo (fundo) que não fez par. Teste nos dois sentidos — há "
                           f"leituras de que o preço \"varre os stops e volta\" e de que \"rompe e segue\" —, corrigido para os "
                           f"{len(pvals)} testes e conferido nas duas metades do histórico.")}
