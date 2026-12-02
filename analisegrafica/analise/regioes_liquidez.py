"""Regiões de liquidez pelo volume negociado em cada faixa de preço (sessão 17) — puro, sem I/O.

Pedido do usuário: "o que falta para construir a região de liquidez" → "faça a 1": regiões a partir do mapa de
volume, para todos os ativos (ações, ETFs e cripto), com os dados que o app já baixa.

Perfil da janela: o dinheiro negociado em cada pregão FECHADO da janela (3, 6 ou 12 meses) é espalhado
uniformemente entre a mínima e a máxima do dia, em N_FAIXAS faixas de preço (a mesma aproximação do mapa de
liquidez, `liquidez._distribuir`), e suavizado de leve (núcleo 1-2-1) para que um dia isolado não crie um pico.

- **Região de negociação** (nó de alto volume): um pico do perfil com proeminência de pelo menos PROEMINENCIA_MIN
  do maior valor e acima da média por faixa. A região vai até onde o perfil cai à metade da proeminência (largura à
  meia proeminência, a ideia de `scipy.signal.peak_widths`). É onde o preço passou mais dinheiro: o preço "aceito".
- **Vazio** (nó de baixo volume): entre duas regiões, as faixas com menos de VAZIO_FRACAO do volume médio por
  faixa — onde o preço passou depressa.

Sem olhar o futuro: as regiões de um dia usam só os pregões ANTERIORES a ele.

Teste contra o acaso (princípio 2): "o preço reage ao chegar a uma região?"
- Evento: o pregão encosta na borda de uma região vindo de fora (o fechamento anterior estava do outro lado):
  vindo de cima, a mínima chega à borda de cima; vindo de baixo, a máxima chega à borda de baixo.
- Desfecho: barreira dupla SIMÉTRICA de K_ATR × ATR(14) em volta do nível tocado, pelos fechamentos, do próprio dia
  até HORIZONTE pregões: "reagiu" (fechou K_ATR × ATR de volta para o lado de onde veio) ou "atravessou" (fechou
  K_ATR × ATR além do nível). Se nenhuma for tocada, o caso fica de fora (indefinido).
- Taxa-base: o MESMO cálculo em todos os níveis do perfil (as bordas das faixas) tocados nos mesmos dias, na mesma
  direção — "um nível qualquer". Barreiras simétricas e iguais nos dois grupos: a largura da região não entra na conta.
- Casos de um mesmo tipo não se sobrepõem (um a cada HORIZONTE pregões); teste binomial contra a taxa-base;
  Benjamini-Hochberg para os 4 testes (região/vazio × de cima/de baixo); estabilidade nas metades do histórico.
  A leitura clássica é região = reage MAIS, vazio = reage MENOS; só há vantagem nessa direção.
Descreve o que aconteceu; não diz o que fazer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .backtest import benjamini_hochberg
from .indicadores import atr as atr_wilder
from .liquidez import _distribuir, area_de_valor
from .probabilidade import wilson

N_FAIXAS = 50
JANELAS = (3, 6, 12)                 # meses
JANELA_PADRAO = 6
BARRAS_POR_MES = {False: 21, True: 30.4}   # pregões da bolsa × dias corridos (cripto negocia todo dia)
PROEMINENCIA_MIN = 0.10              # do maior valor do perfil suavizado
MAX_REGIOES = 6
VAZIO_FRACAO = 0.5                   # vazio = menos da metade do volume médio por faixa
K_ATR = 1.0
HORIZONTE = 20
N_ATR = 14
MIN_EVENTOS = 30
MIN_POR_METADE = 5
FDR_MAX = 0.10
COMO = ("entrou_de_cima", "entrou_de_baixo", "atravessou_para_cima", "atravessou_para_baixo",
        "perto_de_cima", "perto_de_baixo")
TESTES = {
    ("regiao", "de_cima"): ("Região, vindo de cima", "a região como piso", +1),
    ("regiao", "de_baixo"): ("Região, vindo de baixo", "a região como teto", +1),
    ("vazio", "de_cima"): ("Vazio, vindo de cima", "o vazio como piso", -1),
    ("vazio", "de_baixo"): ("Vazio, vindo de baixo", "o vazio como teto", -1),
}


def n_barras(meses: int, cripto: bool) -> int:
    if meses not in JANELAS:
        raise ValueError(f"janela das regiões: {', '.join(str(j) for j in JANELAS)} meses")
    return int(round(meses * BARRAS_POR_MES[bool(cripto)]))


# ------------------------------------------------------------------ perfil e regiões
def perfil(high: np.ndarray, low: np.ndarray, close: np.ndarray, volume: np.ndarray,
           n_faixas: int = N_FAIXAS) -> tuple[np.ndarray, np.ndarray] | None:
    """(bordas, dinheiro por faixa) das barras dadas; None se não há volume ou amplitude."""
    ok = (volume > 0) & np.isfinite(high) & np.isfinite(low) & np.isfinite(close)
    if not ok.any():
        return None
    lo, hi = float(low[ok].min()), float(high[ok].max())
    if not hi > lo:
        return None
    bordas = np.linspace(lo, hi, n_faixas + 1)
    return bordas, _distribuir(low[ok], high[ok], close[ok], volume[ok], bordas).sum(axis=0)


def suavizar(p: np.ndarray) -> np.ndarray:
    q = np.pad(np.asarray(p, float), 1, mode="edge")
    return (q[:-2] + 2 * q[1:-1] + q[2:]) / 4


def _proeminencia(s: list[float], i: int) -> tuple[float, int, int]:
    """(proeminência, índice do vale à esquerda, índice do vale à direita) do pico i. `s` em lista (laço rápido).
    Fora do perfil não houve negócio (volume zero): se o caminho chega à ponta sem achar ponto mais alto, a base
    daquele lado é 0 — senão uma região encostada na máxima ou na mínima do período nunca seria achada."""
    n, topo = len(s), s[i]
    j, vale_e = i, i
    while j > 0 and s[j - 1] <= topo:
        j -= 1
        if s[j] < s[vale_e]:
            vale_e = j
    k, vale_d = i, i
    while k < n - 1 and s[k + 1] <= topo:
        k += 1
        if s[k] < s[vale_d]:
            vale_d = k
    base_e = 0.0 if j == 0 else s[vale_e]
    base_d = 0.0 if k == n - 1 else s[vale_d]
    return topo - max(base_e, base_d), vale_e, vale_d


def _picos(s: list[float]) -> list[int]:
    """Máximos locais (as pontas contam; num platô, o meio)."""
    n, out, i = len(s), [], 0
    while i < n:
        j = i
        while j + 1 < n and s[j + 1] == s[i]:
            j += 1
        esq = s[i - 1] if i > 0 else -np.inf
        dir_ = s[j + 1] if j + 1 < n else -np.inf
        if s[i] > esq and s[i] > dir_:
            out.append((i + j) // 2)
        i = j + 1
    return out


def detectar(bordas: np.ndarray, bruto: np.ndarray) -> dict:
    """Regiões (nós de alto volume) e vazios (nós de baixo volume) de um perfil."""
    s = suavizar(bruto)
    sl = s.tolist()
    total, media, maximo = float(bruto.sum()), float(s.mean()), float(s.max())
    achados = []
    for i in _picos(sl):
        if sl[i] < media:                      # filtro barato antes da proeminência
            continue
        prom, vale_e, vale_d = _proeminencia(sl, i)
        if prom < PROEMINENCIA_MIN * maximo:
            continue
        meia = sl[i] - prom / 2
        lo = i
        while lo > vale_e and sl[lo - 1] >= meia:
            lo -= 1
        hi = i
        while hi < vale_d and sl[hi + 1] >= meia:
            hi += 1
        achados.append({"pico": i, "lo": lo, "hi": hi, "prom": prom})
    # as maiores pelo dinheiro; nunca sobrepostas (empate na fronteira → o vale fica fora das duas)
    achados.sort(key=lambda r: -float(bruto[r["lo"]:r["hi"] + 1].sum()))
    escolhidas: list[dict] = []
    for r in achados:
        if len(escolhidas) >= MAX_REGIOES:
            break
        if all(r["hi"] < e["lo"] or r["lo"] > e["hi"] for e in escolhidas):
            escolhidas.append(r)
    escolhidas.sort(key=lambda r: r["lo"])
    regioes = [{"tipo": "regiao", "lo": r["lo"], "hi": r["hi"], "de": float(bordas[r["lo"]]), "ate": float(bordas[r["hi"] + 1]),
                "pico": float((bordas[r["pico"]] + bordas[r["pico"] + 1]) / 2),
                "volume_pct": float(bruto[r["lo"]:r["hi"] + 1].sum() / total) if total > 0 else 0.0,
                "forca": float(s[r["pico"]] / media) if media > 0 else None} for r in escolhidas]
    vazios = []
    limiar = VAZIO_FRACAO * media
    for a, b in zip(regioes, regioes[1:]):
        g0, g1 = a["hi"] + 1, b["lo"] - 1
        if g1 < g0:
            continue
        m = g0 + int(np.argmin(s[g0:g1 + 1]))
        if not s[m] < limiar:
            continue
        lo = hi = m
        while lo > g0 and s[lo - 1] < limiar:
            lo -= 1
        while hi < g1 and s[hi + 1] < limiar:
            hi += 1
        vazios.append({"tipo": "vazio", "lo": lo, "hi": hi, "de": float(bordas[lo]), "ate": float(bordas[hi + 1]),
                       "pico": None, "volume_pct": float(bruto[lo:hi + 1].sum() / total) if total > 0 else 0.0,
                       "forca": float(s[lo:hi + 1].mean() / media) if media > 0 else None})
    return {"regioes": regioes, "vazios": vazios, "suave": s}


def posicao(z: dict, preco: float) -> tuple[str, float]:
    """Onde o preço está frente à zona: ('dentro', 0) | ('acima', +x) | ('abaixo', −x), x = distância à borda mais perto."""
    if z["de"] <= preco <= z["ate"]:
        return "dentro", 0.0
    if preco > z["ate"]:
        return "acima", preco / z["ate"] - 1
    return "abaixo", preco / z["de"] - 1


def regioes_de(df: pd.DataFrame, preco: float | None = None) -> dict | None:
    """Regiões das barras dadas (já recortadas na janela e SÓ com pregões fechados). `volume` em dinheiro."""
    if df is None or df.empty:
        return None
    p = perfil(df["high"].to_numpy(float), df["low"].to_numpy(float), df["close"].to_numpy(float),
               df["volume"].to_numpy(float))
    if p is None:
        return None
    bordas, bruto = p
    det = detectar(bordas, bruto)
    poc, baixo, alto = area_de_valor(bruto, 0.7)
    ref = float(df["close"].iloc[-1]) if preco is None else float(preco)
    zonas = []
    for z in det["regioes"] + det["vazios"]:
        lado, dist = posicao(z, ref)
        zonas.append({k: v for k, v in z.items() if k not in ("lo", "hi")} | {"lado": lado, "distancia": dist})
    zonas.sort(key=lambda z: -z["de"])
    return {"bordas": bordas.tolist(), "perfil": bruto.tolist(), "poc": int(poc),
            "vah": float(bordas[alto + 1]), "val": float(bordas[baixo]), "total": float(bruto.sum()),
            "zonas": zonas, "preco": ref}


# ------------------------------------------------------------------ chegada (alertas)
def chegada(z: dict, anterior: float, preco: float, minima: float | None = None, maxima: float | None = None,
            margem_pct: float = 0.0) -> str | None:
    """Como o preço chegou à zona [de, ate] neste pregão — ou None. `anterior` = fechamento do pregão anterior.
    Se o fechamento anterior já estava dentro da zona, não é chegada."""
    a, b = z["de"], z["ate"]
    if a <= anterior <= b:
        return None
    lo = min(x for x in (minima, preco) if x is not None)
    hi = max(x for x in (maxima, preco) if x is not None)
    if anterior > b:
        if preco < a:
            return "atravessou_para_baixo"
        if lo <= b:
            return "entrou_de_cima"
        folga = b * margem_pct / 100
        return "perto_de_cima" if folga > 0 and lo - folga <= b else None
    if preco > b:
        return "atravessou_para_cima"
    if hi >= a:
        return "entrou_de_baixo"
    folga = a * margem_pct / 100
    return "perto_de_baixo" if folga > 0 and hi + folga >= a else None


def primeira_chegada(zonas: list[dict], anterior: float, preco: float, minima=None, maxima=None,
                     margem_pct: float = 0.0) -> tuple[dict, str] | None:
    """Entre as REGIÕES (não os vazios) a que o preço chegou hoje, a mais perto do fechamento anterior."""
    achadas = []
    for z in zonas:
        if z["tipo"] != "regiao":
            continue
        como = chegada(z, anterior, preco, minima, maxima, margem_pct)
        if como:
            achadas.append((min(abs(anterior - z["de"]), abs(anterior - z["ate"])), z, como))
    if not achadas:
        return None
    _, z, como = min(achadas, key=lambda x: x[0])
    return z, como


# ------------------------------------------------------------------ o que aconteceu depois (contra o acaso)
def _desfechos(c: np.ndarray, t: int, niveis: np.ndarray, sentido: np.ndarray, passo: float, horizonte: int) -> np.ndarray:
    """1 = reagiu, 0 = atravessou, NaN = nenhuma barreira em `horizonte` pregões (ou histórico acabou antes)."""
    fim = t + horizonte
    if fim > len(c):
        return np.full(len(niveis), np.nan)
    z = (c[None, t:fim] - niveis[:, None]) * sentido[:, None] / passo
    volta, passa = z >= 1, z <= -1
    iv = np.where(volta.any(axis=1), volta.argmax(axis=1), horizonte)
    ip = np.where(passa.any(axis=1), passa.argmax(axis=1), horizonte)
    out = np.where(iv < ip, 1.0, np.where(ip < iv, 0.0, np.nan))
    return out


def _sem_sobreposicao(eventos: list[tuple[int, float]], h: int) -> list[tuple[int, float]]:
    out, ultimo = [], -10 ** 9
    for t, r in eventos:
        if t >= ultimo + h:
            out.append((t, r))
            ultimo = t
    return out


def _motivo(n: int, q: float, estavel: bool, a_favor: bool, esperado: int) -> tuple[str, str]:
    if n < MIN_EVENTOS:
        return "poucos", f"só {n} casos — não dá para concluir"
    if not q < FDR_MAX:
        return "sem_vantagem", "não se distingue de um nível qualquer do perfil (taxa-base)"
    if not a_favor:
        return "sem_vantagem", ("vai contra a leitura clássica: reagiu MENOS que um nível qualquer" if esperado > 0
                                else "vai contra a leitura clássica: reagiu MAIS que um nível qualquer")
    if not estavel:
        return "sem_vantagem", "muda entre as metades do histórico"
    return "vantagem", ("reage mais que um nível qualquer (bate o acaso corrigido, nas duas metades)" if esperado > 0
                        else "reage menos que um nível qualquer (bate o acaso corrigido, nas duas metades)")


def estudo(df: pd.DataFrame, janela: int, k_atr: float = K_ATR, horizonte: int = HORIZONTE) -> dict:
    """O que aconteceu depois de chegar a regiões e vazios, em todo o histórico de `df` (pregões fechados,
    `volume` em dinheiro), com as regiões de cada dia montadas só com os `janela` pregões anteriores a ele."""
    h, lo_, c, v = (df[k].to_numpy(float) for k in ("high", "low", "close", "volume"))
    n = len(c)
    a = atr_wilder(h, lo_, c, N_ATR)
    meio = n // 2
    eventos: dict[tuple[str, str], list[tuple[int, float]]] = {k: [] for k in TESTES}
    base: dict[str, list[tuple[int, float]]] = {"de_cima": [], "de_baixo": []}
    for t in range(janela, n - 1):
        passo = k_atr * a[t - 1]
        if not np.isfinite(passo) or passo <= 0:
            continue
        p = perfil(h[t - janela:t], lo_[t - janela:t], c[t - janela:t], v[t - janela:t])
        if p is None:
            continue
        bordas, bruto = p
        ant = c[t - 1]
        # taxa-base: todos os níveis do perfil tocados hoje, em cada direção
        for chave, toca, sent in (("de_cima", (ant > bordas) & (lo_[t] <= bordas), 1.0),
                                  ("de_baixo", (ant < bordas) & (h[t] >= bordas), -1.0)):
            niv = bordas[toca]
            if len(niv):
                for r in _desfechos(c, t, niv, np.full(len(niv), sent), passo, horizonte):
                    base[chave].append((t, r))
        det = detectar(bordas, bruto)
        for tipo, zonas in (("regiao", det["regioes"]), ("vazio", det["vazios"])):
            for z in zonas:
                de, ate = z["de"], z["ate"]
                if ant > ate and lo_[t] <= ate:
                    eventos[(tipo, "de_cima")].append((t, float(_desfechos(c, t, np.array([ate]), np.array([1.0]), passo, horizonte)[0])))
                elif ant < de and h[t] >= de:
                    eventos[(tipo, "de_baixo")].append((t, float(_desfechos(c, t, np.array([de]), np.array([-1.0]), passo, horizonte)[0])))

    def taxa(lista, sel=lambda t: True):
        r = np.array([x for t, x in lista if sel(t) and np.isfinite(x)])
        return (float(r.mean()) if len(r) else float("nan")), len(r)

    linhas, pvals = [], {}
    taxas_base = {}
    for chave_dir in ("de_cima", "de_baixo"):
        p_b, n_b = taxa(base[chave_dir])
        taxas_base[chave_dir] = {"p_reagiu": p_b, "n": n_b,
                                 "metades": [taxa(base[chave_dir], lambda t: t < meio)[0],
                                             taxa(base[chave_dir], lambda t: t >= meio)[0]]}
    for (tipo, direcao), (nome, leitura, esperado) in TESTES.items():
        brutos = eventos[(tipo, direcao)]
        # um caso por vez: o próximo só depois do horizonte do anterior (mesmo tipo e direção)
        validos = _sem_sobreposicao(sorted((t, r) for t, r in brutos if np.isfinite(r)), horizonte)
        indefinidos = sum(1 for _, r in brutos if not np.isfinite(r))
        nn = len(validos)
        k = int(sum(r for _, r in validos))
        p, ic_lo, ic_hi = wilson(k, nn)
        tb = taxas_base[direcao]
        p0 = tb["p_reagiu"]
        pval = float(stats.binomtest(k, nn, p0).pvalue) if nn and 0 < p0 < 1 else float("nan")
        metades = []
        for parte, sel in enumerate((lambda t: t < meio, lambda t: t >= meio)):
            rs = [r for t, r in validos if sel(t)]
            b = tb["metades"][parte]
            metades.append(float(np.mean(rs) - b) if len(rs) >= MIN_POR_METADE and np.isfinite(b) else None)
        estavel = bool(None not in metades and np.sign(metades[0]) == np.sign(metades[1]) == esperado)
        diferenca = p - p0 if nn else float("nan")
        chave = f"{tipo}|{direcao}"
        if np.isfinite(pval):
            pvals[chave] = pval
        linhas.append({"tipo": tipo, "direcao": direcao, "nome": nome, "leitura": leitura, "esperado": esperado,
                       "n": nn, "reagiu": k, "p_reagiu": p, "ic": [ic_lo, ic_hi], "p_base": p0, "diferenca": diferenca,
                       "p_valor": pval, "metades": metades, "estavel": estavel, "indefinidos": indefinidos,
                       "_chave": chave, "_a_favor": bool(nn and np.isfinite(diferenca) and np.sign(diferenca) == esperado)})
    q = benjamini_hochberg(pvals)
    for ln in linhas:
        ln["q"] = q.get(ln.pop("_chave"), float("nan"))
        ln["veredito"], ln["motivo"] = _motivo(ln["n"], ln["q"], ln["estavel"], ln.pop("_a_favor"), ln["esperado"])
    inicio = df.index[janela] if n > janela else None
    return {"testes": linhas, "base": taxas_base, "k_atr": k_atr, "horizonte": horizonte, "janela_barras": janela,
            "inicio": inicio, "fim": df.index[-1] if n else None, "n_testes": len(pvals),
            "observacao": (f"Cada chegada conta uma vez a cada {horizonte} pregões e é comparada com o que aconteceu "
                           f"depois de tocar um nível qualquer do perfil, nos mesmos dias e na mesma direção. "
                           f"Barreiras de {k_atr:g} ATR para os dois lados do nível tocado. Só há vantagem quando bate o "
                           f"acaso depois da correção para os {len(pvals)} testes, na direção da leitura clássica, e vale "
                           f"nas duas metades do histórico.")}
