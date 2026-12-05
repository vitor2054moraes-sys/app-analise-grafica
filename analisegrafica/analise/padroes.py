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

CONTEXTO DO PERÍODO (sessão 35, pedido do usuário)
--------------------------------------------------
A leitura acima olha os últimos topos/fundos: é o que se forma AGORA, na escala fina. O contexto é a figura GRANDE que
atravessa o período (ex.: o ano inteiro), inclusive a que começou ANTES dele. Ver `contexto`:
- o mesmo molde, numa escala maior (`Escala`): tolerâncias × fator, figuras do tamanho do período, sem bandeiras;
- a escala sai do próprio período: a menor em que sobram até 4 topos/fundos dentro dele (a figura de 4–5 pontos tem
  então o tamanho do período e pega o que veio antes);
- as barras de ANTES do período entram (um período a mais), senão a figura que já vinha se formando fica cortada;
- é uma leitura em RETROSPECTO: o rompimento conta do último ponto da figura, e a data em que ela ficou reconhecível
  (o último ponto confirmado) aparece ao lado. Numa escala grande, isso pode ser DEPOIS do rompimento.
- Sessão 36: a proporção histórica também é medida NESTA escala (`calibrar_contexto`, mesma conta da fina), com a
  barreira e o horizonte escalados (`ParamsContexto`): ± 2 ATR × fator em até 20 × fator² barras, a partir do
  RECONHECIMENTO. Resultado no universo de ações (10 anos): nenhuma figura com vantagem depois da correção. E a escala
  pode ser escolhida à mão (`limiar`).
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterator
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
class Escala:
    """Tolerâncias do molde. A escala fina (padrão) é a da leitura de agora; a do contexto é um "zoom out": o ATR das
    tolerâncias vezes `fator`, figuras entre `barras_min` e `barras_max` barras e sem bandeiras (figuras curtas)."""
    fator: float = 1.0
    barras_min: int = 10
    barras_max: int = 150
    bandeiras: bool = True


ESCALA_FINA = Escala()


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
def classificar(ps: list[Pivo], c: np.ndarray, h: np.ndarray, l: np.ndarray, a: np.ndarray, T: int,
                escala: Escala = ESCALA_FINA) -> Deteccao | None:
    """Tenta reconhecer uma figura usando SÓ os pivôs confirmados até T (a 1ª que encaixa, na ordem dos moldes)."""
    return next(candidatas(ps, c, h, l, a, T, escala), None)


def candidatas(ps: list[Pivo], c: np.ndarray, h: np.ndarray, l: np.ndarray, a: np.ndarray, T: int,
               escala: Escala = ESCALA_FINA) -> Iterator[Deteccao]:
    """TODAS as figuras que encaixam em T, na ordem dos moldes (o contexto usa todas: os mesmos pontos podem ser um topo
    duplo E o fim de uma cunha maior)."""
    A = a[T] * escala.fator
    if len(ps) < 3 or not np.isfinite(A) or A <= 0:
        return

    # 1) OCO / OCO invertido — 5 pivôs
    if len(ps) >= 5:
        p = ps[-5:]
        tipos = "".join(x.tipo for x in p)
        if tipos == "HLHLH":
            e1, n1, cab, n2, e2 = p
            if (cab.preco > max(e1.preco, e2.preco) + 0.5 * A and abs(e1.preco - e2.preco) <= 1.0 * A
                    and min(e1.preco, e2.preco) > max(n1.preco, n2.preco) + 0.5 * A):
                pescoco = _reta([n1, n2])[:2]
                yield Deteccao("oco", T, p, {"pescoço": pescoco}, cab.preco - _valor(pescoco, cab.i), {})
        if tipos == "LHLHL":
            e1, n1, cab, n2, e2 = p
            if (cab.preco < min(e1.preco, e2.preco) - 0.5 * A and abs(e1.preco - e2.preco) <= 1.0 * A
                    and max(e1.preco, e2.preco) < min(n1.preco, n2.preco) - 0.5 * A):
                pescoco = _reta([n1, n2])[:2]
                yield Deteccao("oco_invertido", T, p, {"pescoço": pescoco}, _valor(pescoco, cab.i) - cab.preco, {})

    # 2) topo / fundo duplo — 3 pivôs
    p = ps[-3:]
    tipos = "".join(x.tipo for x in p)
    if tipos == "HLH":
        t1, vale, t2 = p
        if abs(t1.preco - t2.preco) <= 0.5 * A and t2.i - t1.i >= 6 and min(t1.preco, t2.preco) - vale.preco >= 2 * A:
            yield Deteccao("topo_duplo", T, p, {"pescoço": (0.0, vale.preco), "resistência": (0.0, max(t1.preco, t2.preco))},
                           max(t1.preco, t2.preco) - vale.preco, {})
    if tipos == "LHL":
        f1, pico, f2 = p
        if abs(f1.preco - f2.preco) <= 0.5 * A and f2.i - f1.i >= 6 and pico.preco - max(f1.preco, f2.preco) >= 2 * A:
            yield Deteccao("fundo_duplo", T, p, {"pescoço": (0.0, pico.preco), "suporte": (0.0, min(f1.preco, f2.preco))},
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
        if L < escala.barras_min or L > escala.barras_max:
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
            if escala.bandeiras and L <= 30 and mastro > 0 and tipo in ("retangulo", "canal_baixa"):
                tipo = "bandeira_alta"
            elif escala.bandeiras and L <= 30 and mastro < 0 and tipo in ("retangulo", "canal_alta"):
                tipo = "bandeira_baixa"
        elif du > plano and dl < -plano:
            tipo = "alargamento"
        if tipo:
            yield Deteccao(tipo, T, p, {"superior": sup, "inferior": inf}, w0,
                           {"du_atr": du, "dl_atr": dl, "razao_largura": razao})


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
    return _estatisticas(regs, base_sobe, base_desce, len(series))


def _estatisticas(regs: list, base_sobe: int, base_desce: int, n_series: int) -> dict:
    """Figura × taxa-base: Wilson, binomial, metades e Benjamini-Hochberg (a mesma conta nas duas escalas)."""
    p0 = base_sobe / (base_sobe + base_desce) if base_sobe + base_desce else 0.5
    tab = pd.DataFrame(regs, columns=["tipo", "resultado", "data", "ticker"])
    out = {"taxa_base_sobe": p0, "n_base": base_sobe + base_desce, "n_series": n_series, "figuras": {}}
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


def estatistica_texto(tipo: str, est: dict | None, base: float, barreira_atr: float = BARREIRA_ATR) -> dict:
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
        txt = (f"No histórico, depois de {NOMES[tipo].lower()} o preço andou primeiro {_br1(barreira_atr)} ATR para "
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


def _br1(x: float) -> str:
    return f"{x:.1f}".replace(".", ",").removesuffix(",0")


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


def _status(d: Deteccao, c: np.ndarray, a: np.ndarray, idx: pd.DatetimeIndex, intraday: bool,
            desde: int | None = None, fator: float = 1.0) -> dict:
    """O que aconteceu DEPOIS da detecção (ou de `desde`, no contexto: o último ponto da figura) até a última barra."""
    n = len(c)
    A = a[d.T] * fator
    cima_lin = d.linhas.get("superior") or d.linhas.get("resistência")
    baixo_lin = d.linhas.get("inferior") or d.linhas.get("suporte")
    if d.tipo in ("oco", "topo_duplo"):
        baixo_lin = d.linhas["pescoço"]
        cima_lin = (0.0, max(p.preco for p in d.pivos if p.tipo == "H"))
    elif d.tipo in ("oco_invertido", "fundo_duplo"):
        cima_lin = d.linhas["pescoço"]
        baixo_lin = (0.0, min(p.preco for p in d.pivos if p.tipo == "L"))
    for k in range((d.T if desde is None else desde) + 1, n):
        if cima_lin and c[k] > _valor(cima_lin, k) + 0.25 * A:
            return {"estado": "rompido_cima", "texto": f"Rompeu para CIMA em {_fmt_data(idx[k], intraday)}",
                    "barra": int(k)}
        if baixo_lin and c[k] < _valor(baixo_lin, k) - 0.25 * A:
            return {"estado": "rompido_baixo", "texto": f"Rompeu para BAIXO em {_fmt_data(idx[k], intraday)}",
                    "barra": int(k)}
    def nivel(lin):    # a reta prolongada até hoje; abaixo de zero (megafone que se abre) não é um nível de preço
        v = float(_valor(lin, n - 1)) if lin else None
        return v if v is not None and v > 0 else None
    return {"estado": "em_formacao", "texto": "Em formação (preço ainda dentro da figura)", "barra": None,
            "nivel_cima": nivel(cima_lin), "nivel_baixo": nivel(baixo_lin)}


def _geometria(d: Deteccao, df: pd.DataFrame, a: np.ndarray, intraday: bool, desde: int | None = None,
               fator: float = 1.0) -> dict:
    idx = df.index
    c, v = df["close"].to_numpy(float), df["volume"].to_numpy(float)
    n = len(c)
    st = _status(d, c, a, idx, intraday, desde, fator)
    fim = st["barra"] if st["barra"] is not None else n - 1
    i0 = d.pivos[0].i
    linhas = []
    for nome, lin in d.linhas.items():
        if nome == "pescoço":
            x0 = min(p.i for p in d.pivos if p.tipo == ("L" if d.tipo in ("oco", "topo_duplo") else "H"))
        elif nome in ("superior", "inferior"):      # sessão 35: cada reta nasce no seu 1º toque (topo / fundo)
            x0 = min(p.i for p in d.pivos if p.tipo == ("H" if nome == "superior" else "L"))
        else:
            x0 = i0
        linhas.append({"nome": nome, "de": {"tempo": _epoch(idx[x0]), "preco": float(_valor(lin, x0))},
                       "ate": {"tempo": _epoch(idx[fim]), "preco": float(_valor(lin, fim))}})
    pivos = [{"tempo": _epoch(idx[p.i]), "preco": p.preco, "tipo": p.tipo, "ordem": k + 1,
              "data": _fmt_data(idx[p.i], intraday)} for k, p in enumerate(d.pivos)]
    A = float(a[d.T])
    # ápice das figuras convergentes (em barras a partir da última)
    apice = None
    if "superior" in d.linhas and d.extra.get("razao_largura", 1.0) < 0.75:   # só nas que convergem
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
        # o molde mede as inclinações no ATR da escala (× fator); o texto mostra em ATR do ativo
        construcao.append(f"Linha de cima {sentido(d.extra['du_atr'])} ({atrs(d.extra['du_atr'] * fator)} ATR); "
                          f"linha de baixo {sentido(d.extra['dl_atr'])} ({atrs(d.extra['dl_atr'] * fator)} ATR).")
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


# ------------------------------------------------------------------ contexto do período (sessões 35 e 36)
CONTEXTO_LIMIARES = (2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 7.0, 8.0)   # ATRs de reversão testados, do menor
CONTEXTO_PIVOS_NO_PERIODO = 4   # a escala automática deixa até 4 topos/fundos dentro do período
CONTEXTO_MAX_FIGURAS = 4
VERSAO_CONTEXTO = "c1"          # mude para refazer a calibração do contexto
NOTA_CONTEXTO = (
    "Contexto = as figuras GRANDES que atravessam o período, inclusive as que começaram antes dele (o cálculo usa também "
    "um período de barras anterior). Escala: topos e fundos confirmados com {lim} ATR de reversão{como}. É uma leitura em "
    "retrospecto: o rompimento conta do último ponto da figura, e 'reconhecível em' é a data em que esse ponto se "
    "confirmou (pode ser depois do rompimento). A proporção histórica, quando há, mede o que aconteceu DEPOIS do "
    "reconhecimento, nesta mesma escala: {barreira} ATR para cima ou para baixo em até {horizonte} barras. Não é "
    "recomendação."
)


@dataclass(frozen=True)
class ParamsContexto:
    """Tudo o que muda com a escala do contexto, num lugar só: a figura mostrada e a medida usam a MESMA régua."""
    limiar: float
    escala: Escala
    barreira_atr: float     # BARREIRA_ATR × fator: o mesmo "2 ATR" da escala fina, medido no ATR da escala
    horizonte: int          # HORIZONTE × fator²: no passeio aleatório, o tempo para andar d cresce com d²
    passo_base: int         # a taxa-base amostra 1 barra a cada horizonte/4 (como a fina: 20 barras, passo 5)


def barras_tipicas(barras_periodo: int) -> int:
    """O tamanho do período de 25 em 25 barras: 251 e 252 pregões usam a mesma régua (e a mesma calibração em cache)."""
    return max(50, int(round(barras_periodo / 25.0)) * 25)


def params_contexto(limiar: float, barras_periodo: int) -> ParamsContexto:
    if limiar not in CONTEXTO_LIMIARES:
        raise ValueError(f"escala do contexto inválida: {limiar!r} (use uma de {CONTEXTO_LIMIARES})")
    barras_periodo = barras_tipicas(barras_periodo)
    fator = limiar / LIMIAR_ZIGZAG
    horizonte = int(round(HORIZONTE * fator ** 2))
    return ParamsContexto(limiar, Escala(fator=fator, barras_min=max(10, barras_periodo // 4),
                                         barras_max=2 * barras_periodo, bandeiras=False),
                          BARREIRA_ATR * fator, horizonte, max(PASSO_BASE, horizonte // 4))


def limiar_automatico(h: np.ndarray, l: np.ndarray, a: np.ndarray, inicio: int) -> float:
    """A menor escala em que o período fica com até CONTEXTO_PIVOS_NO_PERIODO topos/fundos: a figura de 4–5 pontos tem
    então o tamanho do período e pega o que veio antes. Sai do próprio período, não de um número ajustado a um ativo."""
    for lim in CONTEXTO_LIMIARES:
        if sum(p.i >= inicio for p in zigzag(h, l, a, lim)) <= CONTEXTO_PIVOS_NO_PERIODO:
            return lim
    return CONTEXTO_LIMIARES[-1]


def _primeiras(ps: list[Pivo], c, h, l, a, Ts, esc: Escala) -> dict[tuple[int, ...], Deteccao]:
    """Cada conjunto de pontos vale uma vez: a 1ª barra em que foi reconhecido (só com pivôs confirmados até ela)."""
    primeiro: dict[tuple[int, ...], Deteccao] = {}
    for T in Ts:
        for d in candidatas([p for p in ps if p.c <= T], c, h, l, a, T, esc):
            primeiro.setdefault(tuple(p.i for p in d.pivos), d)
    return primeiro


def contexto(df: pd.DataFrame, inicio: int, intraday: bool = False, max_figuras: int = CONTEXTO_MAX_FIGURAS,
             limiar: float | None = None) -> dict:
    """Figuras GRANDES que atravessam o período `df.iloc[inicio:]`; `df` traz também as barras de ANTES do período.

    Pedido do usuário (sessão 35): "de 3/12/25 a 3/12/26 na NVIDIA se formou uma cunha ascendente que virou para baixo,
    mas ela já estava se formando desde antes" — a leitura de agora (últimos topos/fundos, escala fina) não enxerga isso.
    `limiar` (sessão 36): a escala escolhida à mão; sem ele, a automática.
    """
    n = len(df)
    periodo = n - inicio
    if periodo < 40 or n < 60:
        return {"disponivel": False, "motivo": "poucas barras para ler o contexto do período (mínimo 40 no período)"}
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(df)
    auto = limiar_automatico(h, l, a, inicio)
    pc = params_contexto(auto if limiar is None else limiar, periodo)
    ps = zigzag(h, l, a, pc.limiar)
    primeiro = _primeiras(ps, c, h, l, a, sorted({p.c for p in ps} | {n - 1}), pc.escala)
    # a mesma figura com mais pontos (ou vista depois) substitui a versão menor do mesmo tipo; e uma figura feita só de
    # pontos de outra maior (o topo duplo no fim de uma cunha) é detalhe dela: fica para a leitura de agora
    escolhidas: list[Deteccao] = []
    for d in sorted(primeiro.values(), key=lambda d: (len(d.pivos), d.T), reverse=True):
        usados = {p.i for p in d.pivos}
        if any((f.tipo == d.tipo and usados & {p.i for p in f.pivos}) or usados <= {p.i for p in f.pivos}
               for f in escolhidas):
            continue
        escolhidas.append(d)
    idx = df.index
    figuras = []
    for d in sorted(escolhidas, key=lambda d: d.pivos[0].i):
        g = _geometria(d, df, a, intraday, desde=d.pivos[-1].i, fator=pc.escala.fator)
        fim = g["status"]["barra"] if g["status"]["barra"] is not None else n - 1
        if fim < inicio:
            continue                                  # acabou antes do período: não é contexto DELE
        g.pop("barreira", None)                       # a barreira tripla da escala fina não vale aqui
        i0 = d.pivos[0].i
        g["comecou_antes"] = bool(i0 < inicio)
        g["inicio"] = _fmt_data(idx[i0], intraday)
        g["reconhecivel_em"] = _fmt_data(idx[d.T], intraday)
        g["reconhecivel_tempo"] = _epoch(idx[d.T])
        resumo = [f"Começou ANTES do período: o 1º ponto é de {g['inicio']}." if g["comecou_antes"]
                  else f"Começou dentro do período, em {g['inicio']}."]
        rompeu = g["status"]["barra"]
        if rompeu is not None and rompeu < d.T:
            resumo.append(f"{g['status']['texto']}, antes de a figura ficar reconhecível ({g['reconhecivel_em']}, "
                          "quando o último ponto se confirmou): em retrospecto, não como sinal na hora.")
        else:
            resumo.append(f"Ficou reconhecível em {g['reconhecivel_em']} (quando o último ponto se confirmou).")
            resumo.append(g["status"]["texto"] + ".")
        g["resumo"] = resumo
        figuras.append(g)
    omitidas = max(0, len(figuras) - max_figuras)
    no_periodo = sum(p.i >= inicio for p in ps)
    return {
        "disponivel": True, "figuras": figuras[omitidas:], "omitidas": omitidas,
        "limiar_atr": pc.limiar, "limiar_auto": auto, "automatico": limiar is None, "limiares": list(CONTEXTO_LIMIARES),
        "pivos_no_periodo": int(no_periodo), "barras_antes": int(inicio), "barras_periodo": int(periodo),
        "barras_tipicas": barras_tipicas(periodo),
        "inicio_periodo": _fmt_data(idx[inicio], intraday), "inicio_tempo": _epoch(idx[inicio]),
        "metodo": {"limiar_zigzag_atr": pc.limiar, "barreira_atr": pc.barreira_atr, "horizonte_barras": pc.horizonte},
        "nota": NOTA_CONTEXTO.format(
            lim=_br1(pc.limiar), barreira=_br1(pc.barreira_atr), horizonte=pc.horizonte,
            como=(f", a menor em que sobram até {CONTEXTO_PIVOS_NO_PERIODO} deles dentro do período (automática)"
                  if limiar is None else f", escolhida à mão (a automática seria {_br1(auto)} ATR)")),
    }


# ------------------------------------------------------------------ calibração na escala do contexto (sessão 36)
def _varrer_contexto(df: pd.DataFrame, pc: ParamsContexto) -> tuple[list[tuple[str, int, pd.Timestamp]], int, int]:
    """Como `_varrer`, na escala do contexto: em cada pivô confirmado, as figuras reconhecíveis ali (todas as
    candidatas; a 1ª barra de cada conjunto de pontos), sem sobrepor o mesmo tipo dentro do horizonte; o desfecho é a
    barreira da escala (± barreira_atr em até `horizonte` barras) a partir do RECONHECIMENTO — nada antes dele conta."""
    if len(df) < max(120, 2 * pc.escala.barras_min):
        return [], 0, 0
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(df)
    ps = zigzag(h, l, a, pc.limiar)
    primeiro = _primeiras(ps, c, h, l, a, sorted({p.c for p in ps}), pc.escala)
    regs, ultimo = [], {}
    for d in sorted(primeiro.values(), key=lambda d: d.T):
        if d.T < ultimo.get(d.tipo, -10 ** 9) + pc.horizonte:
            continue
        ultimo[d.tipo] = d.T
        r = barreira(c, h, l, a, d.T, b=pc.barreira_atr, horizonte=pc.horizonte)
        if r is not None:
            regs.append((d.tipo, r, df.index[d.T]))
    sobe = desce = 0
    for T in range(30, len(c) - 1, pc.passo_base):
        r = barreira(c, h, l, a, T, b=pc.barreira_atr, horizonte=pc.horizonte)
        if r == 1:
            sobe += 1
        elif r == -1:
            desce += 1
    return regs, sobe, desce


def calibrar_contexto(series: dict[str, pd.DataFrame], limiar: float, barras_periodo: int) -> dict:
    """Estatística por figura na escala do contexto (mesma conta da fina: taxa-base, metades, Benjamini-Hochberg)."""
    pc = params_contexto(limiar, barras_periodo)
    regs, base_sobe, base_desce = [], 0, 0
    for t, df in series.items():
        r, s, d = _varrer_contexto(df, pc)
        regs += [(tipo, res, data, t) for tipo, res, data in r]
        base_sobe += s
        base_desce += d
    out = _estatisticas(regs, base_sobe, base_desce, len(series))
    out["metodo"] = {"limiar_zigzag_atr": limiar, "barreira_atr": pc.barreira_atr, "horizonte_barras": pc.horizonte}
    return out


def calibracao_contexto_cacheada(universo: list[str], nome: str, limiar: float, barras_periodo: int, carregar) -> dict:
    """`carregar(ticker)` -> DataFrame. Cache de 7 dias por universo/escala/limiar/tamanho do período."""
    # MD5 só como NOME de arquivo de cache (não é uso de segurança)
    chave = hashlib.md5(f"{VERSAO_CONTEXTO}{sorted(universo)}{nome}{limiar}{barras_periodo}{pd.Timestamp.today():%G%V}".encode(),  # nosemgrep: insecure-hash-algorithm-md5
                        usedforsecurity=False).hexdigest()[:10]

    def construir():
        series = {}
        for t in universo:
            try:
                df = carregar(t)
            except Exception:  # noqa: BLE001 — um papel fora não derruba a calibração
                continue
            if df is not None and len(df) >= 120:
                series[t] = df
        if len(series) < 0.8 * len(universo):     # como a fina: com a fonte fora, não grava uma calibração vazia
            return None
        return calibrar_contexto(series, limiar, barras_periodo)

    return cache.memo(f"padroes_ctx_{nome}_{chave}", 24 * 7, construir)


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
