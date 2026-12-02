"""RSI (Índice de Força Relativa) com configuração fácil — e o que aconteceu DEPOIS, contra o acaso.

Cálculo (J. Welles Wilder, 1978), idêntico ao `ta.rsi` do TradingView:
  variações d_t = C_t − C_{t−1}; ganhos G = max(d, 0), perdas P = max(−d, 0);
  médias iniciais = média SIMPLES das n primeiras variações; depois a média de Wilder (RMA):
  m_t = (m_{t−1}·(n−1) + x_t)/n;  RSI = 100 − 100/(1 + mG/mP).
  Bordas: sem perdas e com ganhos → 100; sem ganhos e com perdas → 0; nenhum movimento → 50
  (o TradingView mostraria 100; 50 é a leitura honesta de "parado").
  Buraco (NaN) no meio do fechamento: o cálculo RECOMEÇA depois dele — nunca inventa preço.

Sinais estudados (sempre datados no dia em que seriam conhecidos):
  - entrar/sair das zonas de sobrecompra e sobrevenda (cruzamento no fechamento da barra);
  - divergências regulares: dois fundos (topos) do FECHAMENTO, o 2º mais baixo (alto) com o RSI
    mais alto (baixo). Um pivô só existe k barras depois (confirmação) — antes disso não se sabe.

Estudo contra o acaso (o mesmo critério dos setups, ver analise/backtest.py):
  retorno de h barras a partir do fechamento do sinal × o de um dia QUALQUER do mesmo histórico
  (taxa-base); eventos sem sobreposição; teste binomial da direção; Benjamini-Hochberg sobre todos
  os testes; estabilidade nas duas metades do histórico; ganho na direção da leitura clássica
  depois do custo. Sem as quatro coisas, o veredito é "sem vantagem" — e isso aparece na tela.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .backtest import benjamini_hochberg
from .probabilidade import wilson

PRESETS = [
    {"id": "padrao", "nome": "Padrão (Wilder)", "n": 14, "sobrecompra": 70, "sobrevenda": 30,
     "descricao": "O original de J. Welles Wilder (1978): 14 barras, zonas 70/30."},
    {"id": "curto", "nome": "Curto prazo", "n": 7, "sobrecompra": 80, "sobrevenda": 20,
     "descricao": "Mais rápido e mais nervoso: zonas mais largas para não disparar a toda hora."},
    {"id": "longo", "nome": "Longo prazo", "n": 21, "sobrecompra": 70, "sobrevenda": 30,
     "descricao": "Mais lento e suave: menos sinais, mais atrasados."},
    {"id": "volatil", "nome": "Ativos voláteis (cripto)", "n": 14, "sobrecompra": 80, "sobrevenda": 20,
     "descricao": "Em ativos que oscilam muito, 70/30 é atingido a toda hora; 80/20 filtra."},
    {"id": "connors", "nome": "RSI(2) de Connors", "n": 2, "sobrecompra": 90, "sobrevenda": 10,
     "descricao": "Larry Connors: RSI de 2 barras, extremos 90/10, para recuos curtos."},
]

SINAIS = {
    "entrou_sobrevenda": ("Entrou na sobrevenda", "alta"),
    "saiu_sobrevenda": ("Saiu da sobrevenda", "alta"),
    "entrou_sobrecompra": ("Entrou na sobrecompra", "baixa"),
    "saiu_sobrecompra": ("Saiu da sobrecompra", "baixa"),
    "divergencia_alta": ("Divergência de alta", "alta"),
    "divergencia_baixa": ("Divergência de baixa", "baixa"),
}
MIN_EVENTOS = 30
MIN_POR_METADE = 5
FDR_MAX = 0.10


# ------------------------------------------------------------------ configuração
def validar_config(n, sobrecompra, sobrevenda) -> tuple[int, float, float]:
    try:
        n_int, sc, sv = int(n), float(sobrecompra), float(sobrevenda)
    except (TypeError, ValueError):
        raise ValueError("configuração do RSI inválida: use números") from None
    if n_int != float(n) or not 2 <= n_int <= 50:
        raise ValueError("o período do RSI deve ser um número inteiro entre 2 e 50")
    if not 5 <= sv <= 50:
        raise ValueError("a sobrevenda deve ficar entre 5 e 50")
    if not 50 <= sc <= 95:
        raise ValueError("a sobrecompra deve ficar entre 50 e 95")
    if sv >= sc:
        raise ValueError("a sobrevenda tem de ser menor que a sobrecompra")
    return n_int, sc, sv


# ------------------------------------------------------------------ cálculo
def _valor(mg: float, mp: float) -> float:
    if mp == 0:
        return 100.0 if mg > 0 else 50.0
    if mg == 0:
        return 0.0
    return 100.0 - 100.0 / (1.0 + mg / mp)


def _rsi_trecho(x: np.ndarray, n: int) -> np.ndarray:
    r = np.full(len(x), np.nan)
    if len(x) <= n:
        return r
    d = np.diff(x)
    g, p = np.clip(d, 0, None), np.clip(-d, 0, None)
    mg, mp = float(g[:n].mean()), float(p[:n].mean())
    r[n] = _valor(mg, mp)
    for k in range(n, len(d)):
        mg = (mg * (n - 1) + g[k]) / n
        mp = (mp * (n - 1) + p[k]) / n
        r[k + 1] = _valor(mg, mp)
    return r


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    x = close.astype(float).to_numpy()
    out = np.full(len(x), np.nan)
    ok = np.isfinite(x)
    i = 0
    while i < len(x):
        if not ok[i]:
            i += 1
            continue
        j = i
        while j < len(x) and ok[j]:
            j += 1
        out[i:j] = _rsi_trecho(x[i:j], n)  # cada trecho sem buraco recomeça a média
        i = j
    return pd.Series(out, index=close.index, name=f"rsi{n}")


# ------------------------------------------------------------------ sinais
def _iso(ts) -> str:
    return pd.Timestamp(ts).isoformat()


def _mascaras(r: pd.Series, sc: float, sv: float) -> dict[str, np.ndarray]:
    a, b = r.shift(1), r  # comparações com NaN dão False: sem sinal sem RSI dos dois lados
    return {
        "entrou_sobrevenda": ((a >= sv) & (b < sv)).to_numpy(),
        "saiu_sobrevenda": ((a < sv) & (b >= sv)).to_numpy(),
        "entrou_sobrecompra": ((a <= sc) & (b > sc)).to_numpy(),
        "saiu_sobrecompra": ((a > sc) & (b <= sc)).to_numpy(),
    }


def cruzamentos(r: pd.Series, sobrecompra: float = 70, sobrevenda: float = 30) -> list[dict]:
    out = []
    for tipo, m in _mascaras(r, sobrecompra, sobrevenda).items():
        for i in np.flatnonzero(m):
            out.append({"data": _iso(r.index[i]), "tipo": tipo, "rsi": float(r.iloc[i])})
    return sorted(out, key=lambda e: e["data"])


def _pivos(c: np.ndarray, k: int, fundo: bool) -> list[int]:
    """Fundo em i: menor que as k barras antes (estrito) e não maior que as k depois (o 1º de um
    fundo plano). Topo: o espelho. Só existe se há k barras dos dois lados."""
    out = []
    for i in range(k, len(c) - k):
        v, esq, dir_ = c[i], c[i - k:i], c[i + 1:i + k + 1]
        if not np.isfinite(v) or not (np.isfinite(esq).all() and np.isfinite(dir_).all()):
            continue
        if fundo and (v < esq).all() and (v <= dir_).all():
            out.append(i)
        elif not fundo and (v > esq).all() and (v >= dir_).all():
            out.append(i)
    return out


def divergencias(close: pd.Series, r: pd.Series, k: int = 5, min_distancia: int = 5,
                 max_distancia: int = 60) -> list[dict]:
    c, rv, idx = close.astype(float).to_numpy(), r.to_numpy(), close.index
    out = []
    for fundo, tipo in ((True, "alta"), (False, "baixa")):
        pivos = [i for i in _pivos(c, k, fundo) if np.isfinite(rv[i])]
        for i1, i2 in zip(pivos, pivos[1:]):
            if not min_distancia <= i2 - i1 <= max_distancia:
                continue
            preco_div = c[i2] < c[i1] if fundo else c[i2] > c[i1]
            rsi_div = rv[i2] > rv[i1] if fundo else rv[i2] < rv[i1]
            if preco_div and rsi_div:
                out.append({"tipo": tipo, "data_1": _iso(idx[i1]), "data_2": _iso(idx[i2]),
                            "confirmada_em": _iso(idx[i2 + k]), "indice_confirmacao": i2 + k,
                            "preco_1": float(c[i1]), "preco_2": float(c[i2]),
                            "rsi_1": float(rv[i1]), "rsi_2": float(rv[i2])})
    return sorted(out, key=lambda e: e["confirmada_em"])


# ------------------------------------------------------------------ estudo contra o acaso
def _sem_sobreposicao(posicoes: np.ndarray, h: int) -> list[int]:
    out, ultimo = [], -10 ** 9
    for i in posicoes:
        if i >= ultimo + h:
            out.append(int(i))
            ultimo = i
    return out


def _motivo(n: int, q: float, estavel: bool, ganho: float, a_favor: bool) -> tuple[str, str]:
    if n < MIN_EVENTOS:
        return "poucos", f"só {n} casos — não dá para concluir"
    if not q < FDR_MAX:
        return "sem_vantagem", "não se distingue de um dia qualquer (taxa-base)"
    if not a_favor:
        return "sem_vantagem", "vai contra a leitura clássica: o preço seguiu na direção do movimento"
    if not estavel:
        return "sem_vantagem", "muda entre as metades do histórico"
    if not ganho > 0:
        return "sem_vantagem", "perde para os custos"
    return "vantagem", "bate o acaso (corrigido), nas duas metades, e ganha depois do custo"


def estudo(close: pd.Series, r: pd.Series, sobrecompra: float = 70, sobrevenda: float = 30,
           horizontes: tuple[int, ...] = (5, 10, 20), custo: float = 0.001,
           divergencias_: list[dict] | None = None) -> dict:
    c = close.astype(float).to_numpy()
    n_total = len(c)
    meio = n_total // 2  # metades pelo MEIO DO HISTÓRICO (não pela mediana dos eventos)
    posicoes = {t: np.flatnonzero(m) for t, m in _mascaras(r, sobrecompra, sobrevenda).items()}
    divs = divergencias_ if divergencias_ is not None else divergencias(close, r)
    for tipo in ("alta", "baixa"):
        posicoes[f"divergencia_{tipo}"] = np.array(sorted(d["indice_confirmacao"] for d in divs if d["tipo"] == tipo),
                                                   dtype=int)
    base, linhas, pvals = {}, [], {}
    for h in horizontes:
        fwd = np.full(n_total, np.nan)
        if n_total > h:
            with np.errstate(divide="ignore", invalid="ignore"):
                fwd[:-h] = c[h:] / c[:-h] - 1
        valido = np.isfinite(fwd)
        tb = fwd[valido]
        p_base = float((tb > 0).mean()) if len(tb) else float("nan")
        m_base = float(tb.mean()) if len(tb) else float("nan")
        base[str(h)] = {"p_sobe": p_base, "media": m_base, "n": int(len(tb))}
        bases_metade = [fwd[:meio][valido[:meio]], fwd[meio:][valido[meio:]]]
        for sinal, (nome, direcao) in SINAIS.items():
            pos = [i for i in _sem_sobreposicao(posicoes[sinal], h) if valido[i]]
            rets = fwd[pos]
            n = len(rets)
            k = int((rets > 0).sum())
            p, lo, hi = wilson(k, n)
            media = float(rets.mean()) if n else float("nan")
            excesso = media - m_base if n else float("nan")
            p_dir = float(stats.binomtest(k, n, p_base).pvalue) if n and 0 < p_base < 1 else float("nan")
            p_med = float(stats.ttest_1samp(rets, m_base).pvalue) if n >= 3 and rets.std() > 0 else float("nan")
            metades = []
            for parte, (sel, b) in enumerate(((np.array(pos) < meio, bases_metade[0]),
                                              (np.array(pos) >= meio, bases_metade[1]))):
                rs = rets[sel] if n else np.array([])
                metades.append(float(rs.mean() - b.mean()) if len(rs) >= MIN_POR_METADE and len(b) else None)
            estavel = (None not in metades and np.sign(metades[0]) == np.sign(metades[1]) != 0)
            sentido = 1.0 if direcao == "alta" else -1.0
            ganho = float((sentido * rets - custo).mean()) if n else float("nan")
            chave = f"{sinal}|{h}"
            if np.isfinite(p_dir):
                pvals[chave] = p_dir
            linhas.append({
                "sinal": sinal, "nome": nome, "direcao_esperada": direcao, "horizonte": h, "n": n,
                "p_sobe": p, "ic": [lo, hi], "media": media, "mediana": float(np.median(rets)) if n else float("nan"),
                "excesso": excesso, "p_valor": p_dir, "p_valor_media": p_med, "estavel": bool(estavel),
                "metades": metades, "ganho_liquido": ganho, "_chave": chave,
                "_a_favor": bool(n and np.sign(excesso) == sentido),
            })
    q = benjamini_hochberg(pvals)
    for ln in linhas:
        ln["q"] = q.get(ln.pop("_chave"), float("nan"))
        a_favor = ln.pop("_a_favor")
        ln["veredito"], ln["motivo"] = _motivo(ln["n"], ln["q"], ln["estavel"], ln["ganho_liquido"], a_favor)
    return {
        "base": base, "sinais": linhas, "custo": custo, "testes": len(pvals),
        "observacao": ("Cada sinal conta uma vez por horizonte (sem sobreposição) e é comparado com o que "
                       "aconteceu depois de um dia qualquer do mesmo histórico. Só há vantagem quando bate o acaso "
                       f"depois da correção para os {len(pvals)} testes, vale nas duas metades e ganha depois do custo."),
    }


# ------------------------------------------------------------------ leitura de agora
def _zona(v: float, sc: float, sv: float) -> str:
    return "sobrecompra" if v > sc else "sobrevenda" if v < sv else "neutro"


def atual(close: pd.Series, r: pd.Series, sobrecompra: float = 70, sobrevenda: float = 30) -> dict | None:
    rv = r.dropna()
    if rv.empty:
        return None
    v = float(rv.iloc[-1])
    zona = _zona(v, sobrecompra, sobrevenda)
    zonas = [_zona(float(x), sobrecompra, sobrevenda) for x in rv.to_numpy()[::-1]]
    barras = next((i for i, z in enumerate(zonas) if z != zona), len(zonas))
    antes = float(rv.iloc[-4]) if len(rv) >= 4 else v
    tendencia = "subindo" if v - antes > 2 else "caindo" if v - antes < -2 else "de lado"
    cruz = cruzamentos(r, sobrecompra, sobrevenda)
    ultimo = cruz[-1] if cruz else None
    nomes = {"neutro": "zona neutra", "sobrecompra": f"sobrecompra (acima de {sobrecompra:g})",
             "sobrevenda": f"sobrevenda (abaixo de {sobrevenda:g})"}
    leitura = f"RSI {v:.0f} em {nomes[zona]}, {tendencia}"
    if zona != "neutro":
        leitura += f", há {barras} barra{'s' if barras != 1 else ''}"
    if ultimo:
        leitura += f". Último cruzamento: {SINAIS[ultimo['tipo']][0].lower()} em {pd.Timestamp(ultimo['data']):%d/%m/%Y}"
    return {"valor": v, "zona": zona, "barras_na_zona": barras, "tendencia": tendencia, "data": _iso(rv.index[-1]),
            "ultimo_cruzamento": ultimo, "leitura": leitura + "."}


def analisar(close: pd.Series, n: int = 14, sobrecompra: float = 70, sobrevenda: float = 30,
             horizontes: tuple[int, ...] = (5, 10, 20), custo: float = 0.001) -> dict:
    n, sobrecompra, sobrevenda = validar_config(n, sobrecompra, sobrevenda)
    r = rsi(close, n)
    divs = divergencias(close, r)
    return {
        "config": {"n": n, "sobrecompra": sobrecompra, "sobrevenda": sobrevenda},
        "serie": [{"data": _iso(i), "valor": float(v)} for i, v in r.dropna().items()],
        "atual": atual(close, r, sobrecompra, sobrevenda),
        "cruzamentos": cruzamentos(r, sobrecompra, sobrevenda),
        "divergencias": divs,
        "estudo": estudo(close, r, sobrecompra, sobrevenda, horizontes, custo, divs),
    }


# usados também pelo estudo do SOPR (analise/sopr.py): mesmo critério de "vantagem"
sem_sobreposicao = _sem_sobreposicao
motivo_veredito = _motivo
