"""Liquidez do ativo: quanto dinheiro passa por ele, quanto custa negociar e onde o volume se concentra.

Medidas (de dados diários públicos; não há livro de ofertas histórico grátis para ações dos EUA):
- Volume financeiro (US$): ações = volume × preço típico (H+L+C)/3; cripto = o volume do Yahoo, que JÁ
  vem em dólares (ver analise/capital.financeiro_por_barra).
- Impacto de Amihud (2002): |retorno do dia| ÷ volume financeiro, lido como "% de variação por US$ 1
  milhão negociado". Quanto MAIOR, MENOS líquido: o preço anda mais por dólar negociado.
- Spread estimado de Abdi & Ranaldo (2017, Review of Financial Studies), só com máxima, mínima e
  fechamento: η = (ln H + ln L)/2; s² do par (t−1, t) = 4·(c_{t−1} − η_{t−1})·(c_{t−1} − η_t);
  estimativa = √max(média de s², 0). O par só existe quando o dia t fecha: é datado em t (sem olhar
  o futuro). Em barras de 5 min, só pares dentro do mesmo pregão (o salto da noite não é spread).
- Capacidade a 10%: quanto dá para negociar por dia sem passar de 10% do volume (regra de mesa).
- Percentil: onde a liquidez do período está na história do próprio ativo (janelas móveis do mesmo
  tamanho). Descritivo — janelas vizinhas se sobrepõem.

Mapa de liquidez:
- `mapa_volume`: VOLUME NEGOCIADO por faixa de preço ao longo do tempo (todos os ativos), com perfil,
  POC e área de valor de 70% (método CBOT — a mesma regra de web/.../grafico/ferramentas.ts).
- `livro`: para cripto, o LIVRO DE OFERTAS agora (dinheiro parado em cada faixa de preço), profundidade
  por distância do preço, desequilíbrio compra × venda e as maiores "paredes".
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..ativos import PERIODOS, ROTULO_PERIODO, inicio_do_periodo

MIN_SPREAD = 10            # pares de barras para estimar o spread
MIN_JANELAS = 20           # janelas comparáveis para dar percentil
FAIXAS_LIVRO = (0.1, 0.5, 1, 2, 5)
MAX_PONTOS_CURVA = 120


# ------------------------------------------------------------------ medidas diárias
def financeiro(d: pd.DataFrame, volume_em_dolar: bool) -> pd.Series:
    v = d["volume"].astype(float)
    if volume_em_dolar:
        return v
    return v * (d["high"] + d["low"] + d["close"]).astype(float) / 3


def impacto_amihud(d: pd.DataFrame, volume_em_dolar: bool) -> pd.Series:
    fin = financeiro(d, volume_em_dolar)
    ret = d["close"].astype(float).pct_change().abs()
    return (ret * 100 / (fin / 1e6)).where(fin > 0)


def _s2_pares(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """s² de Abdi-Ranaldo do par (t−1, t), datado em t."""
    with np.errstate(divide="ignore", invalid="ignore"):
        h, lo, c = (np.log(x.astype(float).where(x > 0)) for x in (high, low, close))
    eta = (h + lo) / 2
    return 4 * (c.shift(1) - eta.shift(1)) * (c.shift(1) - eta)


def _raiz(media: float) -> float:
    return float(np.sqrt(max(media, 0.0)))


def _estimativa(s2: pd.Series) -> dict | None:
    """Spread + limite superior (IC 95%). Com dados diários o RUÍDO da medida cresce com a volatilidade:
    spreads de ações e cripto muito líquidas (~0,01%) ficam abaixo dele. Se a média de s² não se
    distingue de zero, `mensuravel` = False e o honesto é dizer "abaixo de spread_max".
    (Pares vizinhos compartilham um dia: o erro-padrão leva um fator √2.)"""
    s2 = s2.dropna()
    n = len(s2)
    if n < MIN_SPREAD:
        return None
    media = float(s2.mean())
    ep = float(s2.std(ddof=1) / np.sqrt(n) * np.sqrt(2))
    return {"spread": _raiz(media), "spread_max": _raiz(media + 1.96 * ep), "mensuravel": bool(media - 1.96 * ep > 0),
            "pares": n}


def spread_abdi_ranaldo(high: pd.Series, low: pd.Series, close: pd.Series) -> float | None:
    e = _estimativa(_s2_pares(high, low, close))
    return e["spread"] if e else None


def spread_movel(d: pd.DataFrame, janela: int = 21) -> pd.Series:
    s2 = _s2_pares(d["high"], d["low"], d["close"])
    media = s2.rolling(janela, min_periods=janela).mean()
    return np.sqrt(media.clip(lower=0))


def spread_intraday(barras: pd.DataFrame) -> tuple[dict | None, int]:
    """Abdi-Ranaldo em barras intraday, só com pares do MESMO pregão."""
    if barras is None or barras.empty:
        return None, 0
    dia = pd.Series(barras.index.date, index=barras.index)
    pares = [_s2_pares(g["high"], g["low"], g["close"]).dropna() for _, g in barras.groupby(dia.to_numpy())]
    s2 = pd.concat(pares) if pares else pd.Series(dtype=float)
    return _estimativa(s2), len(s2)


def _percentil(serie: pd.Series, atual: float | None) -> float | None:
    s = serie.dropna()
    if atual is None or not np.isfinite(atual) or len(s) < MIN_JANELAS:
        return None
    return float((s <= atual).mean() * 100)


def medidas(d: pd.DataFrame, inicio: pd.Timestamp, volume_em_dolar: bool, acoes_circulacao: float | None = None,
            intraday: pd.DataFrame | None = None) -> dict:
    """Medidas do recorte d[d.index >= inicio] (d = histórico diário inteiro, para comparar)."""
    fin_todo = financeiro(d, volume_em_dolar)
    ami_todo = impacto_amihud(d, volume_em_dolar)
    sel = d.index >= inicio
    rec, fin, ami = d[sel], fin_todo[sel], ami_todo[sel]
    n = len(rec)
    out: dict = {"n_pregoes": n, "dias_sem_volume": int((rec["volume"] <= 0).sum())}
    validos = fin[fin > 0]
    out["volume_medio"] = None if volume_em_dolar or not n else float(rec["volume"].mean())
    out["financeiro_medio"] = float(validos.mean()) if len(validos) else None
    out["financeiro_mediano"] = mediana = float(validos.median()) if len(validos) else None
    out["impacto_amihud"] = float(ami.mean()) if ami.notna().any() else None
    out["capacidade_10pct"] = 0.1 * mediana if mediana else None
    out["giro_diario_pct"] = (float(rec["volume"].mean()) / acoes_circulacao * 100
                              if acoes_circulacao and not volume_em_dolar and n else None)
    # spread: diário se houver pares suficientes; senão as barras de 5 min do mesmo período
    s2 = _s2_pares(d["high"], d["low"], d["close"])[sel].dropna()
    out.update(spread=None, spread_max=None, spread_mensuravel=None, spread_fonte=None, spread_motivo=None)
    est, fonte = _estimativa(s2), "diário"
    if est is None:
        est, pares = spread_intraday(intraday)
        fonte = "barras de 5 min"
        if est is None:
            out["spread_motivo"] = f"poucos dados para estimar ({max(len(s2), pares)} pares; mínimo {MIN_SPREAD})"
    if est is not None:
        out.update(spread=est["spread"], spread_max=est["spread_max"], spread_mensuravel=est["mensuravel"], spread_fonte=fonte)
        if not est["mensuravel"]:
            out["spread_motivo"] = "menor que o ruído da medida com estes dados: o spread real está abaixo do limite mostrado"
    # comparação com a janela anterior e com a própria história (mesmo nº de pregões)
    i0 = int(np.argmax(sel)) if n else len(d)
    ant = fin_todo.iloc[i0 - n:i0] if n and i0 >= n else None
    ant = ant[ant > 0] if ant is not None else None
    out["variacao_vs_anterior"] = (mediana / float(ant.median()) - 1
                                   if mediana and ant is not None and len(ant) and ant.median() > 0 else None)
    if n:
        out["percentil_historico"] = _percentil(fin_todo.where(fin_todo > 0).rolling(n, min_periods=n).median(), mediana)
        out["percentil_impacto"] = _percentil(ami_todo.rolling(n, min_periods=max(1, n // 2)).mean(), out["impacto_amihud"])
    else:
        out["percentil_historico"] = out["percentil_impacto"] = None
    return out


def por_periodos(d: pd.DataFrame, volume_em_dolar: bool, acoes_circulacao: float | None = None,
                 intraday: dict[str, pd.DataFrame] | None = None, fim: pd.Timestamp | None = None) -> list[dict]:
    fim = fim if fim is not None else d.index[-1]
    out = []
    for p in PERIODOS:
        ini = inicio_do_periodo(fim, p)
        m = medidas(d[d.index <= fim], ini, volume_em_dolar, acoes_circulacao, (intraday or {}).get(p))
        out.append({"periodo": p, "rotulo": ROTULO_PERIODO[p], "historico_completo": bool(d.index[0] <= ini), **m})
    return out


def historico(d: pd.DataFrame, volume_em_dolar: bool, janela: int = 21) -> pd.DataFrame:
    fin = financeiro(d, volume_em_dolar).where(lambda x: x > 0)
    return pd.DataFrame({
        "financeiro_mediano": fin.rolling(janela, min_periods=janela).median(),
        "impacto_amihud": impacto_amihud(d, volume_em_dolar).rolling(janela, min_periods=janela // 2).mean(),
        "spread": spread_movel(d, janela),
    }, index=d.index)


# ------------------------------------------------------------------ mapa de volume (tempo × preço)
def _distribuir(low: np.ndarray, high: np.ndarray, close: np.ndarray, vol: np.ndarray, bordas: np.ndarray) -> np.ndarray:
    """Volume de cada barra espalhado UNIFORMEMENTE entre a mínima e a máxima (proporcional à parte
    de cada faixa); barra sem amplitude vai inteira para a faixa do fechamento."""
    n_f = len(bordas) - 1
    sobre = np.clip(np.minimum(high[:, None], bordas[None, 1:]) - np.maximum(low[:, None], bordas[None, :-1]), 0, None)
    amp = high - low
    frac = np.divide(sobre, amp[:, None], out=np.zeros_like(sobre), where=amp[:, None] > 0)
    zero = np.flatnonzero(~(amp > 0))
    if len(zero):
        passo = (bordas[-1] - bordas[0]) / n_f
        faixa = np.clip(np.floor((close[zero] - bordas[0]) / passo).astype(int), 0, n_f - 1)
        frac[zero] = 0.0
        frac[zero, faixa] = 1.0
    return frac * vol[:, None]


def area_de_valor(perfil: np.ndarray, fracao: float = 0.7) -> tuple[int, int, int]:
    """(poc, faixa de baixo, faixa de cima) pelo método CBOT: a partir do POC, compara as DUAS faixas
    logo acima com as DUAS logo abaixo e incorpora o lado maior (empate → acima) até `fracao`."""
    n, total = len(perfil), float(perfil.sum())
    poc = int(np.argmax(perfil))
    baixo = alto = poc
    soma = float(perfil[poc])
    while soma < fracao * total and (baixo > 0 or alto < n - 1):
        acima = (perfil[alto + 1] if alto + 1 < n else 0) + (perfil[alto + 2] if alto + 2 < n else 0)
        abaixo = (perfil[baixo - 1] if baixo - 1 >= 0 else 0) + (perfil[baixo - 2] if baixo - 2 >= 0 else 0)
        if alto < n - 1 and (acima >= abaixo or baixo == 0):
            for _ in range(min(2, n - 1 - alto)):
                alto += 1
                soma += float(perfil[alto])
        else:
            for _ in range(min(2, baixo)):
                baixo -= 1
                soma += float(perfil[baixo])
    return poc, baixo, alto


def mapa_volume(df: pd.DataFrame, n_faixas: int = 40, n_colunas: int = 60, fracao_valor: float = 0.7) -> dict | None:
    if df is None or df.empty:
        return None
    x = df[(df["volume"] > 0) & np.isfinite(df["high"]) & np.isfinite(df["low"])]
    if x.empty:
        return None
    lo, hi = float(x["low"].min()), float(x["high"].max())
    if not hi > lo:
        return None
    bordas = np.linspace(lo, hi, n_faixas + 1)
    matriz = _distribuir(x["low"].to_numpy(float), x["high"].to_numpy(float), x["close"].to_numpy(float),
                         x["volume"].to_numpy(float), bordas)
    grupos = np.array_split(np.arange(len(x)), min(n_colunas, len(x)))
    colunas = [{"inicio": x.index[g[0]], "fim": x.index[g[-1]], "volumes": matriz[g].sum(axis=0).tolist()} for g in grupos]
    perfil = matriz.sum(axis=0)
    poc, baixo, alto = area_de_valor(perfil, fracao_valor)
    return {"bordas": bordas.tolist(), "colunas": colunas, "perfil": perfil.tolist(), "poc": poc,
            "vah": float(bordas[alto + 1]), "val": float(bordas[baixo]), "fracao_valor": fracao_valor,
            "total": float(perfil.sum()), "max_celula": float(max(max(c["volumes"]) for c in colunas))}


# ------------------------------------------------------------------ livro de ofertas (cripto, agora)
def _lado(ofertas) -> np.ndarray:
    arr = np.array([(float(p), float(q)) for p, q in ofertas], dtype=float).reshape(-1, 2)
    return arr[np.isfinite(arr).all(axis=1) & (arr[:, 0] > 0) & (arr[:, 1] > 0)]


def _reamostrar(precos: np.ndarray, acumulado: np.ndarray, maximo: int = MAX_PONTOS_CURVA) -> list[dict]:
    if len(precos) > maximo:
        idx = np.unique(np.linspace(0, len(precos) - 1, maximo).round().astype(int))  # inclui o último
        precos, acumulado = precos[idx], acumulado[idx]
    return [{"preco": float(p), "acumulado_usd": float(a)} for p, a in zip(precos, acumulado)]


def livro(bids, asks, faixas_pct=FAIXAS_LIVRO, n_bins: int = 80, faixa_mapa_pct: float = 5.0) -> dict:
    """bids/asks: (preço, quantidade em moeda base). Dinheiro = preço × quantidade."""
    b, a = _lado(bids), _lado(asks)
    if not len(b) or not len(a):
        raise ValueError("livro de ofertas vazio de um dos lados")
    b, a = b[np.argsort(-b[:, 0])], a[np.argsort(a[:, 0])]
    melhor_compra, melhor_venda = float(b[0, 0]), float(a[0, 0])
    if melhor_compra >= melhor_venda:
        raise ValueError("livro cruzado (melhor compra ≥ melhor venda): dado inconsistente")
    meio = (melhor_compra + melhor_venda) / 2
    usd_b, usd_a = b[:, 0] * b[:, 1], a[:, 0] * a[:, 1]
    profundidade = []
    for f in faixas_pct:
        cb = float(usd_b[b[:, 0] >= meio * (1 - f / 100)].sum())
        ca = float(usd_a[a[:, 0] <= meio * (1 + f / 100)].sum())
        profundidade.append({"faixa_pct": f, "compra_usd": cb, "venda_usd": ca,
                             "desequilibrio": (cb - ca) / (cb + ca) if cb + ca > 0 else None})
    lim_b, lim_a = meio * (1 - faixa_mapa_pct / 100), meio * (1 + faixa_mapa_pct / 100)
    sb, sa = b[:, 0] >= lim_b, a[:, 0] <= lim_a
    curvas = {"compra": _reamostrar(b[sb, 0], np.cumsum(usd_b[sb])), "venda": _reamostrar(a[sa, 0], np.cumsum(usd_a[sa]))}
    # paredes: maiores concentrações em baldes de 0,1% do preço
    passo = meio * 0.001
    paredes = []
    for lado, arr, usd, sel in (("compra", b, usd_b, sb), ("venda", a, usd_a, sa)):
        balde = np.floor((arr[sel, 0] - meio) / passo).astype(int)
        soma = pd.Series(usd[sel]).groupby(balde).sum()
        for k, v in soma.items():
            preco = meio + (k + 0.5) * passo
            paredes.append({"lado": lado, "preco": float(preco), "usd": float(v), "distancia_pct": float((preco / meio - 1) * 100)})
    paredes = sorted(paredes, key=lambda p: -p["usd"])[:6]
    bordas = np.linspace(lim_b, lim_a, n_bins + 1)
    precos = np.concatenate([b[sb, 0], a[sa, 0]])
    usd = np.concatenate([usd_b[sb], usd_a[sa]])
    coluna, _ = np.histogram(precos, bins=bordas, weights=usd)
    return {"meio": meio, "melhor_compra": melhor_compra, "melhor_venda": melhor_venda,
            "spread_bps": (melhor_venda - melhor_compra) / meio * 1e4, "profundidade": profundidade, "curvas": curvas,
            "paredes": paredes, "coluna_mapa": {"bordas": bordas.tolist(), "usd": coluna.tolist()},
            "niveis": {"compra": int(len(b)), "venda": int(len(a))}}
