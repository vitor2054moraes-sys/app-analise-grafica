"""Movimentos parecidos — outros ativos (e o próprio passado) que já fizeram o mesmo movimento (sessão 19) — puro.

Pedido do usuário: "quando for fazer análises de gráficos realize pesquisas com outros ativos que já tiveram o mesmo
movimento, também traga esses ativos [e o] tempo gráfico do movimento, mas em um botão de referência, para ter uma
resposta mais correta em relação à probabilidade".

- **Movimento** = as últimas JANELA barras medidas em ATRs do próprio ativo: d_k = (ln c[t−k] − ln c[t]) ÷ (ATR_t ÷ c_t).
  Conta a FORMA e o TAMANHO em relação à volatilidade (uma queda de 3 ATR em NVDA e em KO são o mesmo movimento).
- **Parecido** = menor distância (raiz da média dos quadrados, em ATRs) entre os dois caminhos.
- **Onde procura**: todas as barras de todas as séries do universo, na mesma escala (diário, semanal ou 60 min), só com o
  desfecho JÁ conhecido antes da data da consulta (nada olha o futuro). No máximo 1 caso por ativo a cada HORIZONTE barras
  e no máximo MAX_POR_SEMANA por semana entre ativos — senão uma queda do mercado inteiro contaria dez vezes. No próprio
  ativo, janelas que se sobrepõem à de hoje ficam de fora (seriam parecidas consigo mesmas).
- **Desfecho**: a mesma barreira tripla da análise gráfica — andou primeiro +BARREIRA ATR (subiu) ou −BARREIRA (desceu) em
  até HORIZONTE barras.
- **Contra o acaso** (princípio 2): binomial dos parecidos contra a taxa-base do universo E validação fora da amostra —
  N_VALIDACAO datas sorteadas no passado, cada uma com os parecidos só do que já se sabia naquela data; se a proporção
  dos parecidos não ordenou o que veio depois (AUC < AUC_MIN, o mesmo corte dos modelos do app, ou AUC que não bate o
  acaso pelo Mann-Whitney — num passeio aleatório, 120 datas já deram 0,55 por sorte), não há vantagem, e a tela
  mostra os parecidos só como referência.
Descreve o que aconteceu depois de movimentos parecidos; não diz o que fazer.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from scipy import stats

from . import padroes as an_pad
from .probabilidade import wilson

VERSAO = "v3"        # entra na chave do cache da validação (v1: datas em segundos; v3: p-valor da AUC, 300 datas)
JANELA = 40
K = 30
MAX_POR_SEMANA = 2
N_VALIDACAO = 300
AUC_MIN = 0.55
MIN_CASOS = 20
P_MAX = 0.05
HORIZONTE = an_pad.HORIZONTE
BARREIRA = an_pad.BARREIRA_ATR
SEM_DESFECHO = 9                       # o horizonte ainda não acabou (desfecho desconhecido)
_SEMANA_NS = 7 * 86_400 * 10 ** 9
_SEGUNDA_NS = 3 * 86_400 * 10 ** 9      # 01/01/1970 foi quinta: +3 dias faz a semana virar na segunda
_NUNCA = np.iinfo(np.int64).max


@dataclass
class Base:
    X: np.ndarray            # (N, W) caminho em ATRs, do mais antigo até a barra T (que vale 0)
    serie: np.ndarray        # (N,) índice da série em `tickers`
    T: np.ndarray            # (N,) barra T na série
    data: np.ndarray         # (N,) int64 ns da barra T
    fim: np.ndarray          # (N,) int64 ns da barra T + HORIZONTE (quando o desfecho ficou conhecido)
    desfecho: np.ndarray     # (N,) 1 subiu, −1 desceu, 0 nenhum, SEM_DESFECHO
    tickers: list[str] = field(default_factory=list)
    fechamentos: list[np.ndarray] = field(default_factory=list)
    datas: list[pd.DatetimeIndex] = field(default_factory=list)

    @property
    def taxa_base(self) -> float:
        r = self.desfecho[(self.desfecho == 1) | (self.desfecho == -1)]
        return float((r == 1).mean()) if len(r) else 0.5

    def junto(self, outra: "Base") -> "Base":
        n = len(self.tickers)
        return Base(np.vstack([self.X, outra.X]), np.r_[self.serie, outra.serie + n], np.r_[self.T, outra.T],
                    np.r_[self.data, outra.data], np.r_[self.fim, outra.fim], np.r_[self.desfecho, outra.desfecho],
                    self.tickers + outra.tickers, self.fechamentos + outra.fechamentos, self.datas + outra.datas)


def _caminhos(c: np.ndarray, a: np.ndarray, janela: int) -> tuple[np.ndarray, np.ndarray]:
    """(T, X): para cada barra T com janela completa e ATR válido, o caminho das `janela` barras até T, em ATRs."""
    lnc = np.log(c)
    T = np.arange(janela - 1, len(c))
    escala = a[T] / c[T]
    ok = np.isfinite(escala) & (escala > 0) & np.isfinite(lnc[T])
    T = T[ok]
    win = sliding_window_view(lnc, janela)[T - (janela - 1)]
    X = (win - lnc[T][:, None]) / (a[T] / c[T])[:, None]
    bom = np.isfinite(X).all(axis=1)
    return T[bom], X[bom].astype(np.float32)


def montar(series: dict[str, pd.DataFrame], janela: int = JANELA) -> Base:
    """A base de busca de um universo (todas as séries na mesma escala)."""
    Xs, ss, Ts, ds, fs, os_ = [], [], [], [], [], []
    tickers, fech, datas = [], [], []
    for t, df in series.items():
        if df is None or len(df) < janela + 30:
            continue
        c, h, l = (df[k].to_numpy(float) for k in ("close", "high", "low"))
        a = an_pad.atr(df)
        T, X = _caminhos(c, a, janela)
        if not len(T):
            continue
        # SEMPRE em nanossegundos: o histórico do app vem em datetime64[s] (pandas 2), e asi8 devolveria SEGUNDOS
        idx = pd.DatetimeIndex(df.index).as_unit("ns").asi8
        desf = np.array([SEM_DESFECHO if (r := an_pad.barreira(c, h, l, a, int(x))) is None else r for x in T], dtype=np.int8)
        fim = np.where(T + HORIZONTE < len(c), idx[np.minimum(T + HORIZONTE, len(c) - 1)], _NUNCA)
        i = len(tickers)
        tickers.append(t)
        fech.append(c)
        datas.append(pd.DatetimeIndex(df.index))
        Xs.append(X), ss.append(np.full(len(T), i)), Ts.append(T), ds.append(idx[T]), fs.append(fim), os_.append(desf)
    if not Xs:
        return Base(np.zeros((0, janela), np.float32), *(np.zeros(0, np.int64) for _ in range(4)), np.zeros(0, np.int8))
    return Base(np.vstack(Xs), np.concatenate(ss), np.concatenate(Ts), np.concatenate(ds), np.concatenate(fs),
                np.concatenate(os_), tickers, fech, datas)


def consulta(df: pd.DataFrame, janela: int = JANELA) -> np.ndarray | None:
    """O caminho das últimas `janela` barras de `df`, em ATRs (None se não dá para medir)."""
    if df is None or len(df) < janela + 15:
        return None
    c = df["close"].to_numpy(float)
    T, X = _caminhos(c, an_pad.atr(df), janela)
    return X[-1] if len(T) and T[-1] == len(c) - 1 else None


def buscar(base: Base, x: np.ndarray, limite_ns: int, excluir: tuple[int, int] | None = None, k: int = K,
           max_por_semana: int = MAX_POR_SEMANA, horizonte: int = HORIZONTE) -> list[tuple[int, float]]:
    """Os k casos mais parecidos [(linha da base, distância em ATRs)] com desfecho conhecido ANTES de `limite_ns`.
    `excluir` = (série, T mínimo): na mesma série, janelas a partir desse T ficam de fora (sobrepõem a consultada)."""
    ok = (base.desfecho != SEM_DESFECHO) & (base.fim < limite_ns)
    if excluir is not None:
        ok &= ~((base.serie == excluir[0]) & (base.T >= excluir[1]))
    idx = np.flatnonzero(ok)
    if not len(idx):
        return []
    d = np.sqrt(((base.X[idx] - x[None, :]) ** 2).mean(axis=1))
    m = min(len(idx), max(k * 40, 400))
    parte = np.argpartition(d, m - 1)[:m] if m < len(idx) else np.arange(len(idx))
    ordem = parte[np.argsort(d[parte])]
    escolhidos: list[tuple[int, float]] = []
    por_serie: dict[int, list[int]] = {}
    semanas: Counter = Counter()
    for j in ordem:
        i = int(idx[j])
        s, t = int(base.serie[i]), int(base.T[i])
        if any(abs(t - u) < horizonte for u in por_serie.get(s, ())):
            continue
        sem = int((base.data[i] + _SEGUNDA_NS) // _SEMANA_NS)
        if semanas[sem] >= max_por_semana:
            continue
        escolhidos.append((i, float(d[j])))
        por_serie.setdefault(s, []).append(t)
        semanas[sem] += 1
        if len(escolhidos) >= k:
            break
    return escolhidos


def _proporcao(base: Base, escolhidos: list[tuple[int, float]]) -> tuple[int, int, int]:
    """(subiu, desceu, nenhum) entre os escolhidos."""
    r = base.desfecho[[i for i, _ in escolhidos]] if escolhidos else np.zeros(0)
    return int((r == 1).sum()), int((r == -1).sum()), int((r == 0).sum())


def _auc(p: np.ndarray, y: np.ndarray) -> tuple[float | None, float | None]:
    """(AUC, p-valor de AUC > 0,5) pelo Mann-Whitney: 0,5 = não ordena nada; empates contam meio."""
    pos, neg = p[y], p[~y]
    if not len(pos) or not len(neg):
        return None, None
    r = stats.mannwhitneyu(pos, neg, alternative="greater")
    return float(r.statistic / (len(pos) * len(neg))), float(r.pvalue)


def validar(base: Base, n: int = N_VALIDACAO, k: int = K, semente: int = 19, janela: int = JANELA) -> dict:
    """Fora da amostra: em `n` datas sorteadas do passado (depois dos 30% iniciais, para haver o que procurar), a proporção
    de "subiu" entre os parecidos — só com o que já se sabia naquela data — ordenou o que veio depois? AUC e Brier."""
    resolvidos = np.flatnonzero(np.isin(base.desfecho, (1, -1)))
    if len(resolvidos) < 50:
        return {"n": 0, "auc": None, "brier": None, "brier_base": None}
    corte = np.quantile(base.data[resolvidos], 0.3)
    elegiveis = resolvidos[base.data[resolvidos] >= corte]
    rng = np.random.default_rng(semente)
    amostra = rng.choice(elegiveis, size=min(n, len(elegiveis)), replace=False)
    prev, real = [], []
    for q in amostra:
        esc = buscar(base, base.X[q], int(base.data[q]), excluir=(int(base.serie[q]), int(base.T[q]) - janela + 1), k=k)
        s, d, _ = _proporcao(base, esc)
        if s + d < 5:
            continue
        prev.append(s / (s + d))
        real.append(base.desfecho[q] == 1)
    if len(prev) < 30:
        return {"n": len(prev), "auc": None, "brier": None, "brier_base": None}
    p, y = np.array(prev), np.array(real)
    p0 = float(y.mean())
    auc, p_auc = _auc(p, y)
    return {"n": len(prev), "auc": auc, "p_auc": p_auc, "brier": float(((p - y) ** 2).mean()),
            "brier_base": float(((p0 - y) ** 2).mean()), "taxa_real": p0}


def _br(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def veredito(subiu: int, desceu: int, p0: float, validacao: dict) -> dict:
    n = subiu + desceu
    p, lo, hi = wilson(subiu, n)
    pval = float(stats.binomtest(subiu, n, p0).pvalue) if n and 0 < p0 < 1 else None
    auc = validacao.get("auc")
    if n < MIN_CASOS:
        v, m = "poucos", f"só {n} parecidos com desfecho — não dá para concluir"
    elif auc is None:
        v, m = "sem_vantagem", "sem validação suficiente no passado — trate como a taxa-base"
    elif auc < AUC_MIN or not (validacao.get("p_auc") is not None and validacao["p_auc"] < P_MAX):
        v, m = "sem_vantagem", (f"no passado, a proporção dos parecidos não previu o que veio depois (AUC "
                                f"{_br(auc)} em {validacao['n']} testes; precisa de {_br(AUC_MIN)} e de bater o acaso) — "
                                "trate como a taxa-base")
    elif pval is None or pval >= P_MAX:
        v, m = "sem_vantagem", "não se distingue da taxa-base"
    else:
        v, m = "vantagem", ("subiu primeiro MAIS vezes que a taxa-base" if p > p0 else "desceu primeiro MAIS vezes que a taxa-base")
    return {"n": n, "subiu": subiu, "desceu": desceu, "p_sobe": p, "ic95_sobe": [lo, hi], "taxa_base_sobe": p0,
            "p_valor": pval, "veredito": v, "motivo": m}


def caso(base: Base, i: int, distancia: float, janela: int = JANELA, horizonte: int = HORIZONTE) -> dict:
    """Um parecido para a tela: ativo, datas do movimento, distância, desfecho e o caminho (antes e depois) para o mini
    gráfico, em preço relativo à barra T (= 1)."""
    s, t = int(base.serie[i]), int(base.T[i])
    c, idx = base.fechamentos[s], base.datas[s]
    fim = min(len(c) - 1, t + horizonte)
    r = int(base.desfecho[i])
    return {"ticker": base.tickers[s], "inicio": idx[t - janela + 1], "fim": idx[t], "depois": idx[fim], "distancia": distancia,
            "desfecho": {1: "subiu", -1: "desceu", 0: "nenhum"}.get(r, "em_aberto"),
            "retorno_depois": float(c[fim] / c[t] - 1), "barras_depois": int(fim - t),
            "caminho": [round(float(x), 5) for x in c[t - janela + 1:fim + 1] / c[t]]}
