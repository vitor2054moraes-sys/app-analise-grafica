"""Análise gráfica: figuras clássicas + probabilidade HISTÓRICA de subir × descer.

Como funciona (sem olhar o futuro — princípio 1 do projeto)
-----------------------------------------------------------
1. **Topos e fundos (zigue-zague causal).** Um topo só é "conhecido" quando o
   preço cai LIMIAR_ZIGZAG ATRs a partir dele (e o espelho para fundos). Cada
   pivô guarda a barra em que FOI CONFIRMADO; toda detecção usa só pivôs já
   confirmados naquela barra.
2. **Figuras.** A cada pivô confirmado, os últimos pivôs são testados contra os
   moldes: OCO / OCO invertido, topo / fundo duplo e as figuras de LINHAS
   (cunhas, triângulos, canais, retângulo, alargamento, bandeiras), com retas
   ajustadas aos topos e aos fundos, tolerância de ajuste e de contenção do preço.
3. **Probabilidade (barreira tripla, López de Prado).** A partir da barra da
   detecção: o preço andou PRIMEIRO +BARREIRA_ATR ATRs (subiu) ou −BARREIRA_ATR
   (desceu), em até HORIZONTE barras? A mesma pergunta é feita em barras
   comuns do mesmo universo → **taxa-base**. A figura só "tem vantagem" se a
   diferença para a taxa-base for significativa DEPOIS da correção para
   comparações múltiplas (binomial + Benjamini-Hochberg, q < 0,10, n ≥ 30) e
   tiver o mesmo sinal nas duas metades do histórico. Senão o app diz
   "sem vantagem estatística — trate como a taxa-base".

O "viés clássico" (ex.: cunha ascendente = de baixa) é a leitura dos livros de
análise técnica, mostrada ao lado do número medido para comparação. O "alvo
clássico" (medida da figura) é desenhado como referência, não é validado.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from .. import cache
from .probabilidade import wilson

LIMIAR_ZIGZAG = 1.5   # ATRs de reversão para confirmar um topo/fundo
BARREIRA_ATR = 2.0    # tamanho do movimento (ATRs) que define "subiu"/"desceu"
HORIZONTE = 20        # barras para o movimento acontecer
PASSO_BASE = 5        # amostra da taxa-base: 1 barra a cada 5 (menos autocorrelação)
VERSAO = "v3"  # v2: correção de Benjamini-Hochberg; v3 (sessão 19): guarda os casos (ativo, data) de cada figura

NOMES = {
    "oco": "Ombro-cabeça-ombro (OCO)",
    "oco_invertido": "OCO invertido",
    "topo_duplo": "Topo duplo",
    "fundo_duplo": "Fundo duplo",
    "cunha_ascendente": "Cunha ascendente",
    "cunha_descendente": "Cunha descendente",
    "triangulo_ascendente": "Triângulo ascendente",
    "triangulo_descendente": "Triângulo descendente",
    "triangulo_simetrico": "Triângulo simétrico",
    "canal_alta": "Canal de alta",
    "canal_baixa": "Canal de baixa",
    "retangulo": "Retângulo (lateral)",
    "alargamento": "Alargamento (megafone)",
    "bandeira_alta": "Bandeira de alta",
    "bandeira_baixa": "Bandeira de baixa",
}
VIES_CLASSICO = {
    "oco": "baixa", "oco_invertido": "alta", "topo_duplo": "baixa", "fundo_duplo": "alta",
    "cunha_ascendente": "baixa", "cunha_descendente": "alta", "triangulo_ascendente": "alta",
    "triangulo_descendente": "baixa", "triangulo_simetrico": "neutro", "canal_alta": "alta",
    "canal_baixa": "baixa", "retangulo": "neutro", "alargamento": "neutro", "bandeira_alta": "alta",
    "bandeira_baixa": "baixa",
}
# período do gráfico -> escala de calibração
ESCALA_DO_PERIODO = {"1d": "intraday", "1s": "intraday", "1m": "intraday", "6m": "diario", "1a": "diario",
                     "5a": "semanal", "10a": "semanal"}


@dataclass(frozen=True)
class Pivo:
    i: int        # barra do extremo
    c: int        # barra em que foi CONFIRMADO (conhecido)
    preco: float
    tipo: str     # "H" topo | "L" fundo


@dataclass
class Deteccao:
    tipo: str
    T: int                       # barra da detecção
    pivos: list                  # pivôs que formam a figura
    linhas: dict                 # nome -> (inclinação, intercepto) em preço por barra
    altura: float                # altura da figura (para o alvo clássico)
    extra: dict


# ------------------------------------------------------------------ básicos
def atr(df: pd.DataFrame, n: int = 14) -> np.ndarray:
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, min_periods=n, adjust=False).mean().to_numpy()


def zigzag(h: np.ndarray, l: np.ndarray, a: np.ndarray, limiar: float = LIMIAR_ZIGZAG) -> list[Pivo]:
    """Topos/fundos alternados; cada um confirmado quando o preço reverte `limiar` ATRs."""
    n = len(h)
    if n < 3:
        return []
    piv: list[Pivo] = []
    modo = 0  # 0 indefinido, 1 subindo (procura topo), -1 caindo (procura fundo)
    hi, hi_i, lo, lo_i = h[0], 0, l[0], 0
    for i in range(1, n):
        if modo >= 0 and h[i] > hi:
            hi, hi_i = h[i], i
        if modo <= 0 and l[i] < lo:
            lo, lo_i = l[i], i
        ai = a[i]
        if not np.isfinite(ai) or ai <= 0:
            continue
        lim = limiar * ai
        if modo in (0, 1) and hi - l[i] >= lim and (modo == 1 or hi_i < i):
            piv.append(Pivo(hi_i, i, float(hi), "H"))
            modo, lo, lo_i = -1, l[i], i
        elif modo in (0, -1) and h[i] - lo >= lim and (modo == -1 or lo_i < i):
            piv.append(Pivo(lo_i, i, float(lo), "L"))
            modo, hi, hi_i = 1, h[i], i
    return piv


def _reta(pts: list[Pivo]) -> tuple[float, float, float]:
    xs = np.array([p.i for p in pts], float)
    ys = np.array([p.preco for p in pts], float)
    if len(pts) == 2:
        m = (ys[1] - ys[0]) / (xs[1] - xs[0]) if xs[1] != xs[0] else 0.0
        b = ys[0] - m * xs[0]
        return float(m), float(b), 0.0
    m, b = np.polyfit(xs, ys, 1)
    return float(m), float(b), float(np.max(np.abs(ys - (m * xs + b))))


def _valor(linha: tuple[float, float], i: float) -> float:
    return linha[0] * i + linha[1]


# ------------------------------------------------------------------ moldes
def classificar(ps: list[Pivo], c: np.ndarray, h: np.ndarray, l: np.ndarray, a: np.ndarray, T: int) -> Deteccao | None:
    """Tenta reconhecer uma figura usando SÓ os pivôs confirmados até T."""
    A = a[T]
    if len(ps) < 3 or not np.isfinite(A) or A <= 0:
        return None

    # 1) OCO / OCO invertido — 5 pivôs
    if len(ps) >= 5:
        p = ps[-5:]
        tipos = "".join(x.tipo for x in p)
        if tipos == "HLHLH":
            e1, n1, cab, n2, e2 = p
            if (cab.preco > max(e1.preco, e2.preco) + 0.5 * A and abs(e1.preco - e2.preco) <= 1.0 * A
                    and min(e1.preco, e2.preco) > max(n1.preco, n2.preco) + 0.5 * A):
                pescoco = _reta([n1, n2])[:2]
                return Deteccao("oco", T, p, {"pescoço": pescoco}, cab.preco - _valor(pescoco, cab.i), {})
        if tipos == "LHLHL":
            e1, n1, cab, n2, e2 = p
            if (cab.preco < min(e1.preco, e2.preco) - 0.5 * A and abs(e1.preco - e2.preco) <= 1.0 * A
                    and max(e1.preco, e2.preco) < min(n1.preco, n2.preco) - 0.5 * A):
                pescoco = _reta([n1, n2])[:2]
                return Deteccao("oco_invertido", T, p, {"pescoço": pescoco}, _valor(pescoco, cab.i) - cab.preco, {})

    # 2) topo / fundo duplo — 3 pivôs
    p = ps[-3:]
    tipos = "".join(x.tipo for x in p)
    if tipos == "HLH":
        t1, vale, t2 = p
        if abs(t1.preco - t2.preco) <= 0.5 * A and t2.i - t1.i >= 6 and min(t1.preco, t2.preco) - vale.preco >= 2 * A:
            return Deteccao("topo_duplo", T, p, {"pescoço": (0.0, vale.preco), "resistência": (0.0, max(t1.preco, t2.preco))},
                            max(t1.preco, t2.preco) - vale.preco, {})
    if tipos == "LHL":
        f1, pico, f2 = p
        if abs(f1.preco - f2.preco) <= 0.5 * A and f2.i - f1.i >= 6 and pico.preco - max(f1.preco, f2.preco) >= 2 * A:
            return Deteccao("fundo_duplo", T, p, {"pescoço": (0.0, pico.preco), "suporte": (0.0, min(f1.preco, f2.preco))},
                            pico.preco - min(f1.preco, f2.preco), {})

    # 3) figuras de linhas — últimos 5 (ou 4) pivôs
    for m in (5, 4):
        if len(ps) < m:
            continue
        p = ps[-m:]
        topos = [x for x in p if x.tipo == "H"]
        fundos = [x for x in p if x.tipo == "L"]
        if len(topos) < 2 or len(fundos) < 2:
            continue
        mu, bu, ru = _reta(topos)
        ml, bl, rl = _reta(fundos)
        if max(ru, rl) > 0.6 * A:
            continue
        i0 = p[0].i
        L = T - i0
        if L < 10 or L > 150:
            continue
        sup, inf = (mu, bu), (ml, bl)
        w0, w1 = _valor(sup, i0) - _valor(inf, i0), _valor(sup, T) - _valor(inf, T)
        if w0 <= 0.5 * A or w1 <= 0.25 * A:
            continue
        idx = np.arange(i0, T + 1)
        cc = c[i0:T + 1]
        fora = ((cc > mu * idx + bu + 0.5 * A) | (cc < ml * idx + bl - 0.5 * A)).mean()
        if fora > 0.10:
            continue
        du, dl = mu * L / A, ml * L / A
        plano = 0.6
        razao = w1 / w0
        tipo = None
        if razao < 0.75:
            if du > plano and dl > plano and dl > du:
                tipo = "cunha_ascendente"
            elif du < -plano and dl < -plano and du < dl:
                tipo = "cunha_descendente"
            elif abs(du) <= plano and dl > plano:
                tipo = "triangulo_ascendente"
            elif du < -plano and abs(dl) <= plano:
                tipo = "triangulo_descendente"
            elif du < -plano and dl > plano:
                tipo = "triangulo_simetrico"
        elif razao <= 1.33:
            mastro = _mastro(c, i0, A)
            if abs(du) <= plano and abs(dl) <= plano:
                tipo = "retangulo"
            elif du > plano and dl > plano:
                tipo = "canal_alta"
            elif du < -plano and dl < -plano:
                tipo = "canal_baixa"
            if L <= 30 and mastro > 0 and tipo in ("retangulo", "canal_baixa"):
                tipo = "bandeira_alta"
            elif L <= 30 and mastro < 0 and tipo in ("retangulo", "canal_alta"):
                tipo = "bandeira_baixa"
        elif du > plano and dl < -plano:
            tipo = "alargamento"
        if tipo:
            return Deteccao(tipo, T, p, {"superior": sup, "inferior": inf}, w0,
                            {"du_atr": du, "dl_atr": dl, "razao_largura": razao})
    return None


def _mastro(c: np.ndarray, i0: int, A: float, barras: int = 12, minimo_atr: float = 4.0) -> int:
    """+1/-1 se houve um movimento forte (mastro) logo antes da figura."""
    ini = max(0, i0 - barras)
    if i0 - ini < 3:
        return 0
    mov = c[i0] - c[ini]
    return int(np.sign(mov)) if abs(mov) >= minimo_atr * A else 0


def barreira(c: np.ndarray, h: np.ndarray, l: np.ndarray, a: np.ndarray, T: int, b: float = BARREIRA_ATR,
             horizonte: int = HORIZONTE) -> int | None:
    """+1 subiu primeiro, -1 desceu primeiro, 0 nenhum/ambíguo, None janela incompleta."""
    n = len(c)
    if T + 1 >= n or not np.isfinite(a[T]) or a[T] <= 0:
        return None
    cima, baixo = c[T] + b * a[T], c[T] - b * a[T]
    fim = min(T + horizonte, n - 1)
    for k in range(T + 1, fim + 1):
        sobe, desce = h[k] >= cima, l[k] <= baixo
        if sobe and desce:
            return 0
        if sobe:
            return 1
        if desce:
            return -1
    return 0 if T + horizonte <= n - 1 else None


# ------------------------------------------------------------------ calibração
def _varrer(df: pd.DataFrame) -> tuple[list[tuple[str, int, pd.Timestamp]], int, int]:
    """Detecções (não sobrepostas por tipo) e contagem da taxa-base em uma série."""
    if len(df) < 120:
        return [], 0, 0
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(df)
    ps = zigzag(h, l, a)
    regs = []
    ultimo: dict[str, int] = {}
    for j in range(2, len(ps)):
        T = ps[j].c
        d = classificar(ps[:j + 1], c, h, l, a, T)
        if d is None or T < ultimo.get(d.tipo, -10 ** 9) + HORIZONTE:
            continue
        ultimo[d.tipo] = T
        r = barreira(c, h, l, a, T)
        if r is not None:
            regs.append((d.tipo, r, df.index[T]))
    sobe = desce = 0
    for T in range(30, len(c) - 1, PASSO_BASE):
        r = barreira(c, h, l, a, T)
        if r == 1:
            sobe += 1
        elif r == -1:
            desce += 1
    return regs, sobe, desce


def calibrar(series: dict[str, pd.DataFrame]) -> dict:
    """Estatística por figura num universo de séries (todas na mesma escala)."""
    regs, base_sobe, base_desce = [], 0, 0
    for t, df in series.items():
        r, s, d = _varrer(df)
        regs += [(tipo, res, data, t) for tipo, res, data in r]
        base_sobe += s
        base_desce += d
    p0 = base_sobe / (base_sobe + base_desce) if base_sobe + base_desce else 0.5
    tab = pd.DataFrame(regs, columns=["tipo", "resultado", "data", "ticker"])
    out = {"taxa_base_sobe": p0, "n_base": base_sobe + base_desce, "n_series": len(series), "figuras": {}}
    if tab.empty:
        return out
    meio = tab["data"].quantile(0.5) if len(tab) else None
    for tipo, g in tab.groupby("tipo"):
        sobe, desce = int((g["resultado"] == 1).sum()), int((g["resultado"] == -1).sum())
        nao = int((g["resultado"] == 0).sum())
        n = sobe + desce
        p, lo, hi = wilson(sobe, n)
        pval = float(stats.binomtest(sobe, n, p0).pvalue) if n else 1.0
        metades = []
        for parte in (g[g["data"] <= meio], g[g["data"] > meio]):
            s2, d2 = int((parte["resultado"] == 1).sum()), int((parte["resultado"] == -1).sum())
            metades.append(s2 / (s2 + d2) if s2 + d2 else None)
        estavel = all(x is not None for x in metades) and (np.sign(metades[0] - p0) == np.sign(metades[1] - p0))
        out["figuras"][tipo] = {
            "n": n, "sobe": sobe, "desce": desce, "nao_resolvidos": nao,
            "p_sobe": p, "ic95_sobe": [lo, hi], "p_valor": pval,
            "metades_p_sobe": metades, "estavel": bool(estavel),
            # sessão 19: as referências — de qual ativo e de quando veio cada caso (o mais recente primeiro)
            "casos": [{"ticker": str(x.ticker), "data": pd.Timestamp(x.data).isoformat(),
                       "resultado": {1: "subiu", -1: "desceu"}.get(int(x.resultado), "nenhum")}
                      for x in g.sort_values("data", ascending=False).itertuples()],
        }
    # ~15 figuras testadas de uma vez: sem correção, ~1 "vantagem" por universo sairia por acaso.
    # Benjamini-Hochberg controla a fração de falsos achados (FDR) em FDR_MAX.
    q = _benjamini_hochberg({t: f["p_valor"] for t, f in out["figuras"].items()})
    for t, f in out["figuras"].items():
        f["q_valor"] = q[t]
        f["vantagem"] = bool(f["n"] >= 30 and q[t] < FDR_MAX and f["estavel"])
    out["n_testes"] = len(out["figuras"])
    return out


FDR_MAX = 0.10


def _benjamini_hochberg(pvals: dict[str, float]) -> dict[str, float]:
    """q-valores de Benjamini-Hochberg (monótonos, limitados a 1)."""
    if not pvals:
        return {}
    chaves = sorted(pvals, key=pvals.get)
    m = len(chaves)
    q, menor = {}, 1.0
    for pos in range(m - 1, -1, -1):
        k = chaves[pos]
        menor = min(menor, pvals[k] * m / (pos + 1))
        q[k] = min(1.0, menor)
    return q


def estatistica_texto(tipo: str, est: dict | None, base: float) -> dict:
    """Resumo pronto para a interface."""
    if not est or not est.get("n"):   # n = 0 (só casos sem desfecho): não dá "nan%" no texto
        return {"disponivel": False, "texto": "Figura sem ocorrências suficientes no histórico calibrado.",
                "taxa_base_sobe": base}
    p = est["p_sobe"]
    q = est.get("q_valor", est["p_valor"])
    if est["vantagem"]:
        lado = "subir" if p > base else "descer"
        classico = VIES_CLASSICO[tipo]
        bate = (classico == "alta" and lado == "subir") or (classico == "baixa" and lado == "descer")
        txt = (f"No histórico, depois de {NOMES[tipo].lower()} o preço andou primeiro {BARREIRA_ATR:.0f} ATR para "
               f"cima em {p * 100:.0f}% dos casos (taxa-base {base * 100:.0f}%, n={est['n']}, q={q:.3f} já corrigido "
               f"pelas {len(NOMES)} figuras testadas): vantagem estatística para {lado}, estável nas duas metades. "
               + ("Coincide com a leitura clássica." if bate else
                  "Atenção: é o CONTRÁRIO ou diferente da leitura clássica." if classico != "neutro" else ""))
    else:
        motivo = "" if est["n"] >= 30 and est["estavel"] else (
            " (poucas ocorrências)" if est["n"] < 30 else " (o resultado muda de lado entre as metades do histórico)")
        txt = (f"Sem vantagem estatística{motivo}: depois de {NOMES[tipo].lower()} o preço subiu primeiro em "
               f"{p * 100:.0f}% dos casos contra {base * 100:.0f}% em barras comuns (n={est['n']}, "
               f"q={q:.2f} corrigido para comparações múltiplas). Trate como a taxa-base.")
    return {"disponivel": True, "texto": txt, "taxa_base_sobe": base, **est,
            "p_desce": 1 - p, "ic95_desce": [1 - est["ic95_sobe"][1], 1 - est["ic95_sobe"][0]]}


# ------------------------------------------------------------------ leitura ao vivo
def _epoch(ts: pd.Timestamp) -> int:
    """Segundos 'como se fosse UTC' no horário LOCAL da bolsa (o gráfico mostra a hora da bolsa)."""
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return int(pd.Timestamp(ts).value // 10 ** 9)


def _br(x: float) -> str:
    """1234.5 -> '1.234,50' (o app é em português)."""
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_data(ts: pd.Timestamp, intraday: bool) -> str:
    return ts.strftime("%d/%m %H:%M") if intraday else ts.strftime("%d/%m/%Y")


def estrutura(ps: list[Pivo], idx: pd.DatetimeIndex, intraday: bool) -> dict:
    """Como o movimento está sendo construído: topos/fundos mais altos ou mais baixos."""
    ult = ps[-8:]
    rotulos = []
    ultimo = {"H": None, "L": None}
    for p in ult:
        ant = ultimo[p.tipo]
        if p.tipo == "H":
            r = "Topo" if ant is None else ("Topo mais alto" if p.preco > ant else "Topo mais baixo")
        else:
            r = "Fundo" if ant is None else ("Fundo mais alto" if p.preco > ant else "Fundo mais baixo")
        ultimo[p.tipo] = p.preco
        rotulos.append({"tempo": _epoch(idx[p.i]), "preco": p.preco, "tipo": p.tipo, "rotulo": r,
                        "data": _fmt_data(idx[p.i], intraday)})
    tops = [p.preco for p in ult if p.tipo == "H"][-2:]
    funds = [p.preco for p in ult if p.tipo == "L"][-2:]
    if len(tops) == 2 and len(funds) == 2:
        if tops[1] > tops[0] and funds[1] > funds[0]:
            veredito = "Estrutura de ALTA: topos e fundos mais altos"
        elif tops[1] < tops[0] and funds[1] < funds[0]:
            veredito = "Estrutura de BAIXA: topos e fundos mais baixos"
        elif tops[1] < tops[0] and funds[1] > funds[0]:
            veredito = "Compressão: topos mais baixos e fundos mais altos"
        else:
            veredito = "Expansão: topos mais altos e fundos mais baixos"
    else:
        veredito = "Poucos topos/fundos confirmados para ler a estrutura"
    return {"pivos": rotulos, "veredito": veredito}


def _status(d: Deteccao, c: np.ndarray, a: np.ndarray, idx: pd.DatetimeIndex, intraday: bool) -> dict:
    """O que aconteceu DEPOIS da detecção até a última barra."""
    n = len(c)
    A = a[d.T]
    cima_lin = d.linhas.get("superior") or d.linhas.get("resistência")
    baixo_lin = d.linhas.get("inferior") or d.linhas.get("suporte")
    if d.tipo in ("oco", "topo_duplo"):
        baixo_lin = d.linhas["pescoço"]
        cima_lin = (0.0, max(p.preco for p in d.pivos if p.tipo == "H"))
    elif d.tipo in ("oco_invertido", "fundo_duplo"):
        cima_lin = d.linhas["pescoço"]
        baixo_lin = (0.0, min(p.preco for p in d.pivos if p.tipo == "L"))
    for k in range(d.T + 1, n):
        if cima_lin and c[k] > _valor(cima_lin, k) + 0.25 * A:
            return {"estado": "rompido_cima", "texto": f"Rompeu para CIMA em {_fmt_data(idx[k], intraday)}",
                    "barra": int(k)}
        if baixo_lin and c[k] < _valor(baixo_lin, k) - 0.25 * A:
            return {"estado": "rompido_baixo", "texto": f"Rompeu para BAIXO em {_fmt_data(idx[k], intraday)}",
                    "barra": int(k)}
    return {"estado": "em_formacao", "texto": "Em formação (preço ainda dentro da figura)", "barra": None,
            "nivel_cima": float(_valor(cima_lin, n - 1)) if cima_lin else None,
            "nivel_baixo": float(_valor(baixo_lin, n - 1)) if baixo_lin else None}


def _geometria(d: Deteccao, df: pd.DataFrame, a: np.ndarray, intraday: bool) -> dict:
    idx = df.index
    c, v = df["close"].to_numpy(float), df["volume"].to_numpy(float)
    n = len(c)
    st = _status(d, c, a, idx, intraday)
    fim = st["barra"] if st["barra"] is not None else n - 1
    i0 = d.pivos[0].i
    linhas = []
    for nome, lin in d.linhas.items():
        x0 = i0 if nome not in ("pescoço",) else min(p.i for p in d.pivos if p.tipo == ("L" if d.tipo in ("oco", "topo_duplo") else "H"))
        linhas.append({"nome": nome, "de": {"tempo": _epoch(idx[x0]), "preco": float(_valor(lin, x0))},
                       "ate": {"tempo": _epoch(idx[fim]), "preco": float(_valor(lin, fim))}})
    pivos = [{"tempo": _epoch(idx[p.i]), "preco": p.preco, "tipo": p.tipo, "ordem": k + 1,
              "data": _fmt_data(idx[p.i], intraday)} for k, p in enumerate(d.pivos)]
    A = float(a[d.T])
    # ápice das figuras convergentes (em barras a partir da última)
    apice = None
    if "superior" in d.linhas:
        (mu, bu), (ml, bl) = d.linhas["superior"], d.linhas["inferior"]
        if mu != ml:
            xa = (bl - bu) / (mu - ml)
            if xa > n - 1:
                apice = int(round(xa - (n - 1)))
    # volume dentro da figura: 2ª metade × 1ª metade
    meio = (i0 + d.T) // 2
    v1, v2 = np.nanmean(v[i0:meio + 1]), np.nanmean(v[meio + 1:d.T + 1])
    var_vol = float(v2 / v1 - 1) if v1 and np.isfinite(v1) and np.isfinite(v2) else None

    construcao = []
    for p in pivos:
        nome = "topo" if p["tipo"] == "H" else "fundo"
        construcao.append(f"{p['ordem']}º ponto — {nome} em {p['data']} a {_br(p['preco'])}")
    if "du_atr" in d.extra:
        def sentido(x):
            return "subindo" if x > 0.6 else "caindo" if x < -0.6 else "horizontal"
        def atrs(x):
            return f"{x:+.1f}".replace(".", ",")
        construcao.append(f"Linha de cima {sentido(d.extra['du_atr'])} ({atrs(d.extra['du_atr'])} ATR); "
                          f"linha de baixo {sentido(d.extra['dl_atr'])} ({atrs(d.extra['dl_atr'])} ATR).")
    if apice is not None:
        construcao.append(f"As linhas se encontram (ápice) em ~{apice} barras.")
    if var_vol is not None:
        construcao.append(f"Volume {'contraindo' if var_vol < -0.15 else 'expandindo' if var_vol > 0.15 else 'estável'} "
                          f"dentro da figura ({var_vol * 100:+.0f}% na 2ª metade).")
    if st["estado"] == "em_formacao":
        if st.get("nivel_cima") is not None:
            construcao.append(f"Rompimento para cima: fechamento acima de {_br(st['nivel_cima'])}.")
        if st.get("nivel_baixo") is not None:
            construcao.append(f"Rompimento para baixo: fechamento abaixo de {_br(st['nivel_baixo'])}.")
    else:
        construcao.append(st["texto"] + ".")

    ref = float(c[fim])
    alvo = {"cima": ref + d.altura, "baixo": ref - d.altura} if d.altura > 0 else None
    return {
        "tipo": d.tipo, "nome": NOMES[d.tipo], "vies_classico": VIES_CLASSICO[d.tipo],
        "detectado_em": _fmt_data(idx[d.T], intraday), "detectado_tempo": _epoch(idx[d.T]),
        "status": st, "linhas": linhas, "pivos": pivos, "apice_barras": apice,
        "volume_variacao": var_vol, "altura": float(d.altura), "atr": A,
        "alvo_classico": alvo, "construcao": construcao,
        "barreira": {"cima": float(c[d.T] + BARREIRA_ATR * A), "baixo": float(c[d.T] - BARREIRA_ATR * A)},
    }


def analisar(df: pd.DataFrame, intraday: bool, calibracao: dict | None, max_figuras: int = 3) -> dict:
    """Leitura ao vivo das barras do gráfico + estatística da calibração."""
    if df is None or len(df) < 40:
        return {"disponivel": False, "motivo": "poucas barras para reconhecer figuras (mínimo 40)"}
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(df)
    ps = zigzag(h, l, a)
    estr = estrutura(ps, df.index, intraday)
    achados: dict[str, Deteccao] = {}
    candidatos = [p.c for p in ps[-8:]] + [len(c) - 1]
    for T in candidatos:
        validos = [p for p in ps if p.c <= T]
        d = classificar(validos, c, h, l, a, T)
        if d is not None:
            achados[f"{d.tipo}:{d.pivos[0].i}"] = d  # a mesma figura vista em T maiores substitui a anterior
    # a mesma figura reconhecida com pivôs iniciais diferentes conta uma vez só
    # (fica a leitura mais recente)
    figuras: list[Deteccao] = []
    for d in sorted(achados.values(), key=lambda d: d.T, reverse=True):
        usados = {p.i for p in d.pivos}
        if any(f.tipo == d.tipo and usados & {p.i for p in f.pivos} for f in figuras):
            continue
        figuras.append(d)
    figuras = figuras[:max_figuras]
    base = (calibracao or {}).get("taxa_base_sobe", 0.5)
    saida = []
    for d in figuras:
        g = _geometria(d, df, a, intraday)
        g["estatistica"] = estatistica_texto(d.tipo, (calibracao or {}).get("figuras", {}).get(d.tipo), base)
        saida.append(g)
    return {
        "disponivel": True, "figuras": saida, "estrutura": estr,
        "calibracao": {k: (calibracao or {}).get(k) for k in ("taxa_base_sobe", "n_base", "n_series")},
        "metodo": {"limiar_zigzag_atr": LIMIAR_ZIGZAG, "barreira_atr": BARREIRA_ATR, "horizonte_barras": HORIZONTE},
    }


# ------------------------------------------------------------------ universo
def semanal(df: pd.DataFrame) -> pd.DataFrame:
    return df.resample("W-FRI").agg({"open": "first", "high": "max", "low": "min", "close": "last",
                                     "volume": "sum"}).dropna()


def calibracao_cacheada(universo: list[str], escala: str, carregar) -> dict:
    """`carregar(ticker, escala)` -> DataFrame. Cache de 7 dias por universo/escala."""
    # MD5 só como NOME de arquivo de cache (não é uso de segurança)
    chave = hashlib.md5(f"{VERSAO}{sorted(universo)}{escala}{pd.Timestamp.today():%G%V}".encode(),  # nosemgrep: insecure-hash-algorithm-md5
                        usedforsecurity=False).hexdigest()[:10]

    def construir():
        series = {}
        for t in universo:
            try:
                df = carregar(t, escala)
            except Exception:  # noqa: BLE001 — um papel fora não derruba a calibração
                continue
            if df is not None and len(df) >= 120:
                series[t] = df
        # sessão 22 (revisão ECC): com a internet subindo, 0 de 25 séries viravam uma calibração VAZIA guardada a semana
        # toda ("sem ocorrências" + taxa-base 50%); abaixo de 80% do universo não grava (None) e tenta de novo depois
        if len(series) < 0.8 * len(universo):
            return None
        return calibrar(series)

    return cache.memo(f"padroes_calib_{escala}_{chave}", 24 * 7, construir)
