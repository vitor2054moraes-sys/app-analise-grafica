"""Regimes de mercado e TEMPO das fases.

- Modelo Oculto de Markov (hmmlearn, github.com/hmmlearn/hmmlearn) sobre
  retorno, fluxo líquido, volume e volatilidade -> 4 estados rotulados como
  fases de Wyckoff (alta com fluxo, alta sem fluxo/distribuição, baixa com
  fluxo, baixa com absorção/acumulação).
  Da matriz de transição saem: duração esperada da fase e P(mudar em 5 dias).
- Curva de sobrevivência de Kaplan-Meier das fases passadas do mesmo estado:
  "dado que a fase já dura L dias, qual a chance de acabar nos próximos 5?".
- Pontos de mudança estrutural (ruptures, github.com/deepcharles/ruptures)
  no par (retorno 20d, fluxo 20d): data em que o movimento atual começou.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", module="hmmlearn")


def _rotulo(ret: float, volat: float, fluxo_z: float, volat_z: float, lim_snr: float = 0.06, lim_fluxo: float = 0.2) -> str:
    """Rótulo de cada estado do HMM.

    - Estado de volatilidade extrema (média padronizada da volatilidade > 1)
      vira "Turbulência": a média de retorno ali mistura dias enormes de alta
      e de queda e NÃO indica direção (caso NVDA 12/11/2026: o estado do
      tombo de -14% tinha retorno médio +0,49%/dia).
    - Direção pela razão sinal/ruído: retorno médio ÷ volatilidade do estado.
    """
    compra, vende = fluxo_z > lim_fluxo, fluxo_z < -lim_fluxo
    if volat_z > 1.0:
        lado = " com fluxo vendedor" if vende else " com fluxo comprador" if compra else ""
        return "Turbulência (volatilidade alta p/ o papel)" + lado
    snr = ret / volat if volat else 0.0
    sobe, desce = snr > lim_snr, snr < -lim_snr
    if sobe:
        return "Alta com fluxo comprador" if compra else "Alta sem fluxo (distribuição?)"
    if desce:
        return "Baixa com fluxo vendedor" if vende else "Baixa com absorção (acumulação?)"
    if compra:
        return "Lateral com fluxo comprador (acumulação?)"
    if vende:
        return "Lateral com fluxo vendedor (distribuição?)"
    return "Lateral / equilíbrio"


def _sobrevivencia(duracoes: list[int], censurado: list[bool], ja_dura: int, k: int) -> float:
    """P(fase termina em até k dias | já durou `ja_dura`) por Kaplan-Meier."""
    if not duracoes:
        return np.nan
    dur = np.array(duracoes)
    cen = np.array(censurado)
    tempos = np.unique(dur[~cen])

    def S(t):
        s = 1.0
        for ti in tempos[tempos <= t]:
            em_risco = (dur >= ti).sum()
            eventos = ((dur == ti) & ~cen).sum()
            if em_risco:
                s *= 1 - eventos / em_risco
        return s

    s_l = S(ja_dura)
    return float(1 - S(ja_dura + k) / s_l) if s_l > 0 else np.nan


def hmm(d: pd.DataFrame, n_estados: int = 4, sementes: int = 6) -> dict:
    from hmmlearn.hmm import GaussianHMM

    f = pd.DataFrame(
        {
            "ret": np.log(d["close"]).diff().clip(-0.15, 0.15) * 100,
            "fluxo": d["fluxo_5d"].clip(-1.5, 1.5),
            "vol": d["vol_z"].clip(-4, 6),
            "volat": np.log(d["close"]).diff().rolling(10).std() * 100,
        }
    ).dropna()
    if len(f) < 300:
        return {"disponivel": False}
    mu, sd = f.mean(), f.std()
    z = ((f - mu) / sd).to_numpy()
    melhor, melhor_ll = None, -np.inf
    for s in range(sementes):
        try:
            m = GaussianHMM(n_components=n_estados, covariance_type="diag", n_iter=300, random_state=s).fit(z)
            ll = m.score(z)
            if np.isfinite(ll) and ll > melhor_ll:
                melhor, melhor_ll = m, ll
        except Exception:
            continue
    if melhor is None:
        return {"disponivel": False}
    m = melhor
    estados = m.predict(z)
    post = m.predict_proba(z)
    medias = pd.DataFrame(m.means_ * sd.to_numpy() + mu.to_numpy(), columns=f.columns)
    rot = [_rotulo(r.ret, r.volat, fz, vz) for r, fz, vz in zip(medias.itertuples(), m.means_[:, 1], m.means_[:, 3])]
    # rótulos repetidos: diferencia por volatilidade
    for nome in set(rot):
        ids = [i for i, r in enumerate(rot) if r == nome]
        if len(ids) > 1:
            ordem = sorted(ids, key=lambda i: medias.loc[i, "volat"])
            for j, i in enumerate(ordem):
                rot[i] = f"{nome} — {'calma' if j == 0 else 'volátil'}"
    medias["rotulo"] = rot

    serie = pd.Series(estados, index=f.index)
    # fases (sequências do mesmo estado)
    grupo = serie.ne(serie.shift()).cumsum()
    fases = serie.groupby(grupo).agg(["first", "size"])
    fases.columns = ["estado", "duracao"]
    fases["inicio"] = serie.index.to_series().groupby(grupo).first().values
    atual = int(serie.iloc[-1])
    dura = int(fases["duracao"].iloc[-1])
    passadas = fases[fases["estado"] == atual]
    dur_lista = passadas["duracao"].tolist()
    cens = [False] * (len(dur_lista) - 1) + [True]  # a fase atual ainda não acabou
    p_ii = float(m.transmat_[atual, atual])
    return {
        "disponivel": True,
        "estado_atual": atual,
        "rotulo_atual": rot[atual],
        "prob_estado": float(post[-1, atual]),
        "dias_na_fase": dura,
        "inicio_fase": fases["inicio"].iloc[-1],
        "duracao_esperada": 1 / (1 - p_ii) if p_ii < 1 else np.inf,
        "p_mudar_5d_markov": 1 - p_ii ** 5,
        "p_mudar_5d_km": _sobrevivencia(dur_lista, cens, dura, 5),
        "duracao_mediana_hist": float(np.median(dur_lista[:-1])) if len(dur_lista) > 1 else np.nan,
        "n_fases_hist": len(dur_lista) - 1,
        "estados": serie,
        "probabilidades": pd.DataFrame(post, index=f.index, columns=rot),
        "medias": medias,
        "transicao": pd.DataFrame(m.transmat_, index=rot, columns=rot),
    }


def mudancas_estruturais(d: pd.DataFrame, dias: int = 500) -> dict:
    import ruptures as rpt

    x = pd.DataFrame({"r": d["close"].pct_change(20), "f": d["fluxo_20d"]}).dropna().iloc[-dias:]
    if len(x) < 120:
        return {"disponivel": False}
    z = ((x - x.mean()) / x.std()).to_numpy()
    try:
        bk = rpt.Pelt(model="rbf", min_size=10).fit(z).predict(pen=3 * np.log(len(z)))
    except Exception:
        return {"disponivel": False}
    datas = [x.index[i] for i in bk[:-1]]
    ultima = datas[-1] if datas else x.index[0]
    return {
        "disponivel": True,
        "datas": datas,
        "inicio_movimento_atual": ultima,
        "pregoes_desde": int((x.index > ultima).sum()),
    }
