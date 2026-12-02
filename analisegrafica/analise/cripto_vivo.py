"""Cripto ao vivo — cálculos PUROS (sessão 13). Mede e conta, NÃO prevê direção.

- faixas do livro (Hyperliquid) em degraus "bonitos" de ~0,3% do preço; fora do que o livro cobre = "sem leitura"
  (nunca "vácuo");
- paredes (maiores faixas de cada lado), "firme" (presente em ≥80% das fotos de 5 min) e RETIRADA (caiu >70% sem o
  preço ter chegado à faixa — se ninguém negociou ali, alguém tirou a ordem);
- vácuos: faixas seguidas com menos de 20% da mediana de liquidez do mesmo lado, dentro do que foi lido;
- RSI de Wilder em 1 sem / 1 dia / 4 h / 15 min, com a vela em andamento no preço de agora, e o RSI PROJETADO (o mesmo
  cálculo com o último fechamento trocado pelo preço do nível — conta exata, não previsão);
- frequência REAL de toque: em quantas vezes, no próprio ativo e com volatilidade parecida, o preço foi até aquela
  distância dentro do horizonte. A fórmula de caminho aleatório aparece só para comparar.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from scipy.stats import norm

from .. import config_cripto as cfg
from .rsi import _valor

# ------------------------------------------------------------------ faixas do livro


def passo_bonito(preco: float, alvo: float = cfg.FAIXA_ALVO) -> float:
    """Degrau de 1, 2, 2,5 ou 5 × 10^k mais perto de `alvo` × preço (BTC 60 mil → 200; ETH 1.750 → 5; XRP 2 → 0,005)."""
    bruto = preco * alvo
    e = math.floor(math.log10(bruto))
    cands = [float(f"{m * 10 ** k:.12g}") for k in (e - 1, e, e + 1) for m in (1, 2, 2.5, 5)]
    return min(cands, key=lambda c: abs(math.log(c / bruto)))


def _espalhar(bins: dict, chave: str, a: float, b: float, usd: float, passo: float) -> None:
    """Distribui `usd` por igual no intervalo [a, b) entre as faixas que ele cruza (nível agregado do livro)."""
    if usd <= 0 or b <= a:
        return
    i = math.floor(a / passo)
    while i * passo < b:
        lo, hi = max(a, i * passo), min(b, (i + 1) * passo)
        if i in bins and hi > lo:
            bins[i][chave] += usd * (hi - lo) / (b - a)
            bins[i]["agregado"] = True
        i += 1


def faixas(livro: dict, preco: float, passo: float, alcance: float = cfg.ALCANCE) -> list[dict]:
    """O livro somado em faixas [início, início + passo) de ±`alcance` em volta do preço.

    `livro` = {"fino": {...}, "largo": {...}} (dados/hyperliquid.livro). Perto do preço vale a leitura fina; além dela,
    a larga, descontando o que a fina já contou e espalhando o resto pelas faixas que o nível cobre ("agregado")."""
    i0, i1 = math.floor(preco * (1 - alcance) / passo), math.floor(preco * (1 + alcance) / passo)
    bins = {i: {"bid": 0.0, "ask": 0.0, "agregado": False} for i in range(i0, i1 + 1)}
    cobre = {}
    for lado, chave in (("bids", "bid"), ("asks", "ask")):
        fino, largo = livro["fino"][lado], livro["largo"][lado]
        ag_l = livro["largo"]["agrupamento"]
        for p, q in fino:
            i = math.floor(p / passo)
            if i in bins:
                bins[i][chave] += p * q
        if not fino and not largo:
            cobre[chave] = None
            continue
        if lado == "bids":   # compra arredonda para baixo: o nível p cobre [p, p + agrupamento)
            lim = min(p for p, _ in fino) if fino else math.inf
            for p, q in largo:
                ja = sum(pf * qf for pf, qf in fino if p <= pf < p + ag_l)
                _espalhar(bins, chave, p, min(p + ag_l, lim), max(0.0, p * q - ja), passo)
            cobre[chave] = min([p for p, _ in largo] + ([lim] if fino else []))
        else:                # venda arredonda para cima: o nível p cobre (p − agrupamento, p]
            lim = max(p for p, _ in fino) if fino else -math.inf
            for p, q in largo:
                ja = sum(pf * qf for pf, qf in fino if p - ag_l < pf <= p)
                _espalhar(bins, chave, max(p - ag_l, lim), p, max(0.0, p * q - ja), passo)
            cobre[chave] = max([p for p, _ in largo] + ([lim] if fino else []))
    out = []
    for i in sorted(bins):
        lo, hi = round(i * passo, 10), round((i + 1) * passo, 10)
        b = bins[i]
        out.append({
            "min": lo, "max": hi, "centro": (lo + hi) / 2, "dist_pct": ((lo + hi) / 2) / preco - 1,
            "compra_usd": b["bid"], "venda_usd": b["ask"], "agregado": b["agregado"],
            # "lido" = o livro chega até aqui daquele lado (o que fica além é SEM LEITURA, não vácuo)
            "lido_compra": cobre.get("bid") is not None and hi > cobre["bid"] and lo <= preco,
            "lido_venda": cobre.get("ask") is not None and lo < cobre["ask"] and hi >= preco,
        })
    return out


def paredes(fx: list[dict], preco: float, n: int = cfg.N_PAREDES) -> dict:
    """As maiores faixas INTEIRAMENTE abaixo (apoio) e acima (venda) do preço. A faixa onde o preço está fica de
    fora: o livro sempre se concentra colado no preço, e chamar isso de "parede" não diria nada. Cada parede leva
    `fracao_lado` (que parte de toda a ordem LIDA daquele lado está nela) para dar a escala."""
    out = {}
    for nome, chave, lado_ok in (("apoio", "compra_usd", lambda f: f["max"] <= preco and f["lido_compra"]),
                                 ("venda", "venda_usd", lambda f: f["min"] >= preco and f["lido_venda"])):
        lidas = [f for f in fx if lado_ok(f)]
        total = sum(f[chave] for f in lidas)
        topo = sorted((f for f in lidas if f[chave] > 0), key=lambda f: -f[chave])[:n]
        out[nome] = [{**f, "fracao_lado": (f[chave] / total) if total > 0 else None} for f in topo]
    return out


def vacuos(fx: list[dict], preco: float, fracao: float = cfg.VACUO_FRACAO, minimo: int = cfg.VACUO_MIN_FAIXAS) -> list[dict]:
    """Faixas SEGUIDAS, dentro do que o livro leu, com menos de `fracao` × a mediana do mesmo lado."""
    out = []
    for lado, chave in (("compra", "compra_usd"), ("venda", "venda_usd")):
        lidas = [f for f in fx if f[f"lido_{lado}"] and (f["max"] <= preco if lado == "compra" else f["min"] >= preco)]
        if len(lidas) < 5:
            continue
        com_ordem = [f[chave] for f in lidas if f[chave] > 0]
        if not com_ordem:
            continue
        corte = fracao * float(np.median(com_ordem))   # mediana das faixas COM ordens (lida e vazia = vácuo de verdade)
        seq: list[dict] = []
        for f in lidas + [None]:
            if f is not None and f[chave] < corte:
                seq.append(f)
                continue
            if len(seq) >= minimo:
                lo, hi = min(x["min"] for x in seq), max(x["max"] for x in seq)
                out.append({"lado": lado, "min": lo, "max": hi, "faixas": len(seq),
                            "texto": f"pouca ordem de {lado} no livro entre {lo:g} e {hi:g}"})
            seq = []
    return out


# ------------------------------------------------------------------ paredes no tempo


def firmeza(historico: list[tuple[int, float]], usd_agora: float, agora_ms: int) -> dict:
    """`historico` = (ts, US$) da MESMA faixa nas fotos guardadas (faixa fora das maiores numa foto = ausente)."""
    janela = [(t, u) for t, u in historico if t >= agora_ms - cfg.FIRME_JANELA_S * 1000]
    if not janela:
        return {"estado": "medindo", "presenca": None, "minutos": 0.0, "fotos": 0}
    minutos = (agora_ms - min(t for t, _ in janela)) / 60_000
    presenca = sum(u >= cfg.FIRME_MINIMO * usd_agora for _, u in janela) / len(janela)
    if minutos < 0.8 * cfg.FIRME_JANELA_S / 60:
        estado = "medindo"
    else:
        estado = "firme" if presenca >= cfg.FIRME_FRACAO else "instável"
    return {"estado": estado, "presenca": presenca, "minutos": minutos, "fotos": len(janela)}


def candidatas_retirada(antes: dict[tuple[str, float], float], agora: dict[tuple[str, float], float], passo: float) -> list[dict]:
    """Paredes da foto anterior (as N maiores de cada lado) que caíram mais de RETIRADA_QUEDA na foto atual."""
    out = []
    for lado in ("compra", "venda"):
        topo = sorted(((f, u) for (l, f), u in antes.items() if l == lado), key=lambda x: -x[1])[:cfg.N_PAREDES]
        for f, u in topo:
            depois = agora.get((lado, f), 0.0)
            if u >= cfg.RETIRADA_MIN_USD and depois < (1 - cfg.RETIRADA_QUEDA) * u:
                out.append({"lado": lado, "faixa_min": f, "faixa_max": round(f + passo, 10), "usd_antes": u, "usd_depois": depois})
    return out


def classificar_retirada(c: dict, minima: float, maxima: float) -> str:
    """Pelas velas de 1 min entre as duas fotos: se o preço NÃO chegou à faixa, ninguém negociou contra ela → retirada."""
    if c["lado"] == "compra":
        return "retirada" if minima > c["faixa_max"] else "consumida_ou_retirada"
    return "retirada" if maxima < c["faixa_min"] else "consumida_ou_retirada"


def classificar_por_negocios(c: dict, negocios: list[tuple], retirada_max: float = 0.30,
                             consumida_min: float = 0.90) -> dict:
    """Sessão 15 — pelos NEGÓCIOS do canal ao vivo entre as duas fotos (mais preciso que as velas): só consome uma parede
    de compra quem VENDE a mercado dentro da faixa (agressor "A"), e uma de venda quem COMPRA ("B"). Se o negociado
    contra a parede explica até `retirada_max` da queda, o resto foi CANCELADO → retirada; se explica `consumida_min` ou
    mais → consumida; no meio, as duas coisas. `negocios`: [(ms, preço, qtd, agressor)]."""
    contra = "A" if c["lado"] == "compra" else "B"
    negociado = sum(p * q for _, p, q, a in negocios if a == contra and c["faixa_min"] <= p <= c["faixa_max"])
    queda = max(float(c["usd_antes"]) - float(c["usd_depois"]), 0.0)
    if negociado <= retirada_max * queda:
        tipo = "retirada"
    elif negociado >= consumida_min * queda:
        tipo = "consumida"
    else:
        tipo = "consumida_ou_retirada"
    return {"tipo": tipo, "negociado_usd": negociado, "queda_usd": queda}


# ------------------------------------------------------------------ RSI em quatro tempos


def semanal(diario: pd.DataFrame) -> pd.DataFrame:
    """Semana de segunda a domingo (como o TradingView), montada das velas diárias."""
    s = diario.resample("W-MON", label="left", closed="left")
    return pd.DataFrame({"open": s["open"].first(), "high": s["high"].max(), "low": s["low"].min(),
                         "close": s["close"].last(), "volume": s["volume"].sum()}).dropna(subset=["close"])


def _estado_wilder(x: np.ndarray, n: int) -> tuple[float, float] | None:
    """Médias de Wilder de ganho e perda no último ponto de `x` (o mesmo cálculo de analise/rsi.py)."""
    if len(x) <= n:
        return None
    d = np.diff(x)
    g, p = np.clip(d, 0, None), np.clip(-d, 0, None)
    mg, mp = float(g[:n].mean()), float(p[:n].mean())
    for k in range(n, len(d)):
        mg = (mg * (n - 1) + g[k]) / n
        mp = (mp * (n - 1) + p[k]) / n
    return mg, mp


class RsiAoVivo:
    """RSI com a vela em andamento num preço qualquer: o estado de Wilder até a vela ANTERIOR é calculado uma vez;
    projetar um nível custa uma conta."""

    def __init__(self, fechamentos: pd.Series, n: int = cfg.RSI_N):
        x = fechamentos.dropna().astype(float).to_numpy()
        self.n, self.ultimo_fechado = n, float(x[-2]) if len(x) >= 2 else None
        self.estado = _estado_wilder(x[:-1], n) if len(x) >= 2 else None
        self.anterior = _valor(*self.estado) if self.estado else None

    def em(self, preco: float) -> float | None:
        if self.estado is None:
            return None
        mg, mp = self.estado
        d = preco - self.ultimo_fechado
        return _valor((mg * (self.n - 1) + max(d, 0.0)) / self.n, (mp * (self.n - 1) + max(-d, 0.0)) / self.n)


def zona(tempo: str) -> tuple[float, float]:
    return cfg.RSI_ZONAS.get(tempo, cfg.RSI_ZONA_PADRAO)


def leitura_rsi(tempo: str, valor: float | None) -> str:
    if valor is None:
        return "sem dado"
    lo, hi = zona(tempo)
    return "sobrevenda" if valor <= lo else "sobrecompra" if valor >= hi else "neutro"


# ------------------------------------------------------------------ frequência REAL de toque


class Toque:
    """Prepara, para um tempo de vela e um horizonte, a maior alta e a maior queda nas velas SEGUINTES de cada vela
    (pela máxima e pela mínima) e a volatilidade RECENTE de cada vela (só o passado). Depois, para qualquer nível:
    em quantas velas parecidas com agora (volatilidade ±30%) o preço chegou lá dentro do horizonte."""

    def __init__(self, velas: pd.DataFrame, passos: int, janela_vol: int = cfg.TOQUE_VOL_JANELA):
        c, h, l = (velas[k].to_numpy(float) for k in ("close", "high", "low"))
        n = len(c)
        self.passos = passos
        self.alta = np.full(n, np.nan)
        self.queda = np.full(n, np.nan)
        if n > passos + 1:
            self.alta[:-passos] = sliding_window_view(h[1:], passos).max(axis=1) / c[:-passos] - 1
            self.queda[:-passos] = sliding_window_view(l[1:], passos).min(axis=1) / c[:-passos] - 1
        r = np.r_[np.nan, np.diff(np.log(c))]
        self.vol = pd.Series(r).rolling(janela_vol).std().to_numpy()   # termina na própria vela: não olha o futuro
        self.vol_agora = float(self.vol[-1]) if n and np.isfinite(self.vol[-1]) else float("nan")

    def chance(self, preco: float, nivel: float) -> dict:
        d = math.log(nivel / preco)
        valido = np.isfinite(self.alta) & np.isfinite(self.vol)
        perto = valido & (self.vol >= self.vol_agora / cfg.TOQUE_VOL_FAIXA) & (self.vol <= self.vol_agora * cfg.TOQUE_VOL_FAIXA)
        sem_filtro = perto.sum() < 200
        sel = valido if sem_filtro else perto
        alvo = math.exp(d) - 1
        chegou = (self.alta[sel] >= alvo) if d >= 0 else (self.queda[sel] <= alvo)
        n = int(sel.sum())
        efetivo = n // self.passos if self.passos > 1 else n
        modelo = (2 * (1 - norm.cdf(abs(d) / (self.vol_agora * math.sqrt(self.passos))))
                  if np.isfinite(self.vol_agora) and self.vol_agora > 0 else None)
        return {"frequencia": float(chegou.mean()) if n else None, "n": n, "n_efetivo": int(efetivo),
                "poucos": efetivo < cfg.TOQUE_MIN_EFETIVO, "sem_filtro_vol": bool(sem_filtro),
                "modelo": None if modelo is None else float(min(1.0, modelo))}
