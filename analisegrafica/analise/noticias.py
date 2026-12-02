"""Notícias: sentimento + "a notícia interferiu ou não?" (estudo de evento).

Sentimento
  - Português: LeIA (github.com/rafjaa/LeIA — VADER adaptado para PT-BR)
  - Inglês:    VADER (github.com/cjhutto/vaderSentiment)
  Ambos recebem um léxico financeiro extra (lucro, prejuízo, rebaixa, recompra,
  downgrade, beats...), porque o léxico geral não conhece esses termos.

Interferência (estudo de evento, MacKinlay 1997)
  1. Modelo de mercado na janela de estimação: r_ativo = α + β·r_índice + ε
  2. Retorno ANORMAL no dia da notícia: AR = r - (α + β·r_índice)
     (notícia publicada após o fechamento conta para o pregão seguinte)
  3. t = AR / σ(ε); CAR[0,+1] com t = CAR / (σ·√2)
  4. Volume anormal: z do log do volume contra a janela de estimação
  Veredito: |t| >= t_crítico OU volume z >= 2  -> "Interferiu"
            1 <= |t| < t_crítico               -> "Interferência fraca"
            caso contrário                     -> "Não interferiu"
  Coerência: sinal do sentimento x sinal do AR. Notícia positiva com AR
  negativo = "reação contrária" (já precificada, ou grande player usando a
  notícia como liquidez para sair).
Também cruza o contrário: dias de fluxo grande SEM notícia (mais compatível
com posicionamento informado/institucional).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LEX_PT = {
    "lucro": 1.6, "lucros": 1.6, "prejuízo": -2.2, "prejuizo": -2.2, "prejuízos": -2.2,
    "dispara": 2.0, "disparam": 2.0, "sobe": 1.3, "sobem": 1.3, "avança": 1.2, "avançam": 1.2,
    "alta": 1.0, "salta": 1.6, "saltam": 1.6, "recorde": 1.5, "eleva": 1.2, "elevam": 1.2,
    "despenca": -2.5, "despencam": -2.5, "desaba": -2.5, "desabam": -2.5, "cai": -1.3, "caem": -1.3,
    "recua": -1.1, "recuam": -1.1, "queda": -1.4, "tomba": -2.0, "afunda": -2.2,
    "rebaixa": -1.8, "rebaixamento": -1.8, "corta": -1.2, "corte": -1.2, "eleva recomendação": 1.5,
    "recompra": 1.5, "dividendos": 1.2, "proventos": 1.0, "jcp": 1.0, "bonificação": 1.0,
    "investigação": -1.8, "multa": -1.8, "fraude": -3.0, "rombo": -2.8, "calote": -3.0,
    "inadimplência": -1.6, "endividamento": -1.2, "rebaixada": -1.8, "superou": 1.5, "supera": 1.5,
    "frustra": -1.6, "frustrou": -1.6, "decepciona": -1.8, "decepcionou": -1.8, "otimista": 1.4,
    "pessimista": -1.4, "compra": 0.6, "venda": -0.4, "upgrade": 1.5, "downgrade": -1.8,
    "greve": -1.5, "processo": -0.8, "aquisição": 0.8, "fusão": 0.6, "guidance": 0.3,
}
LEX_EN = {
    "beats": 1.6, "beat": 1.4, "misses": -1.6, "miss": -1.4, "upgrade": 1.8, "upgrades": 1.8,
    "upgraded": 1.8, "downgrade": -1.8, "downgrades": -1.8, "downgraded": -1.8, "buyback": 1.5,
    "repurchase": 1.3, "dividend": 1.0, "surges": 2.0, "soars": 2.0, "jumps": 1.6, "rallies": 1.5,
    "plunges": -2.5, "tumbles": -2.2, "slumps": -2.0, "sinks": -1.8, "falls": -1.2, "drops": -1.2,
    "lawsuit": -1.6, "probe": -1.6, "investigation": -1.8, "fraud": -3.0, "recall": -1.6,
    "layoffs": -1.2, "bankruptcy": -3.0, "record": 1.2, "outperform": 1.5, "underperform": -1.5,
    "raises": 1.0, "cuts": -1.2, "guidance": 0.2, "bullish": 1.8, "bearish": -1.8, "resigns": -1.2,
}

_ANALISADORES: dict[str, object] = {}


def _analisador(idioma: str):
    if idioma not in _ANALISADORES:
        if idioma == "pt":
            from LeIA import SentimentIntensityAnalyzer
            a = SentimentIntensityAnalyzer()
            a.lexicon.update(LEX_PT)
        else:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
            a = SentimentIntensityAnalyzer()
            a.lexicon.update(LEX_EN)
        _ANALISADORES[idioma] = a
    return _ANALISADORES[idioma]


def sentimento(texto: str, idioma: str) -> float:
    try:
        return float(_analisador(idioma).polarity_scores(texto or "")["compound"])
    except Exception:
        return 0.0


def _pregao_da_noticia(ts_utc: pd.Timestamp, dias: pd.DatetimeIndex, tz: str, fechamento_h: int) -> pd.Timestamp | None:
    local = ts_utc.tz_convert(tz)
    dia = pd.Timestamp(local.date())
    if local.hour >= fechamento_h:
        dia += pd.Timedelta(days=1)
    pos = dias.searchsorted(dia)
    return dias[pos] if pos < len(dias) else None


def estudo_de_evento(noticias: pd.DataFrame, d: pd.DataFrame, indice: pd.DataFrame, b3: bool, cfg: dict) -> pd.DataFrame:
    if noticias is None or noticias.empty:
        return pd.DataFrame()
    tz, fech = ("America/Sao_Paulo", 17) if b3 else ("America/New_York", 16)
    r = d["close"].pct_change()
    rm = indice["close"].pct_change().reindex(d.index)
    lv = np.log(d["volume"])
    dias = d.index
    est = cfg["estimacao_dias"]
    tcrit = cfg["t_critico"]
    linhas = []
    for _, n in noticias.iterrows():
        dia = _pregao_da_noticia(n["data"], dias, tz, fech)
        if dia is None:
            continue
        i = dias.get_loc(dia)
        ini, fim = max(0, i - est - 10), i - 10
        if fim - ini < 40:
            continue
        y, xm = r.iloc[ini:fim], rm.iloc[ini:fim]
        ok = y.notna() & xm.notna()
        if ok.sum() < 30:
            continue
        beta, alfa = np.polyfit(xm[ok], y[ok], 1)
        resid = y[ok] - (alfa + beta * xm[ok])
        sig = resid.std(ddof=2)
        ar0 = r.iloc[i] - (alfa + beta * rm.iloc[i]) if pd.notna(rm.iloc[i]) else np.nan
        ar1 = (r.iloc[i + 1] - (alfa + beta * rm.iloc[i + 1])) if i + 1 < len(dias) and pd.notna(rm.iloc[i + 1]) else np.nan
        car = ar0 + (ar1 if pd.notna(ar1) else 0)
        t0 = ar0 / sig if sig else np.nan
        tcar = car / (sig * np.sqrt(2 if pd.notna(ar1) else 1)) if sig else np.nan
        lv_est = lv.iloc[ini:fim]
        vz = (lv.iloc[i] - lv_est.mean()) / lv_est.std() if lv_est.std() else np.nan
        sent = sentimento(n["titulo"], n.get("idioma", "pt" if b3 else "en"))
        tmax = np.nanmax(np.abs([t0, tcar]))
        if tmax >= tcrit or (pd.notna(vz) and vz >= 2):
            veredito = "Interferiu"
        elif tmax >= 1:
            veredito = "Interferência fraca"
        else:
            veredito = "Não interferiu"
        if abs(sent) < 0.05 or veredito == "Não interferiu":
            coerencia = "—"
        else:
            coerencia = "Coerente" if np.sign(sent) == np.sign(car) else "Reação contrária"
        linhas.append(
            {
                "publicada": n["data"].tz_convert(tz).tz_localize(None),
                "pregao": dia,
                "titulo": n["titulo"],
                "fonte": n["fonte"],
                "origem": n["origem"],
                "link": n["link"],
                "sentimento": sent,
                "ar_dia_pct": ar0 * 100,
                "car_2d_pct": car * 100,
                "t_ar": t0,
                "t_car": tcar,
                "volume_z": vz,
                "veredito": veredito,
                "coerencia": coerencia,
            }
        )
    return pd.DataFrame(linhas).sort_values("publicada", ascending=False).reset_index(drop=True) if linhas else pd.DataFrame()


def fluxo_sem_noticia(d: pd.DataFrame, eventos: pd.DataFrame, dias_noticias: int, z_min: float = 2.0) -> pd.DataFrame:
    """Dias de volume/fluxo extremo e se havia notícia em ±1 pregão."""
    inicio = d.index[-1] - pd.Timedelta(days=dias_noticias)
    grandes = d[(d.index >= inicio) & (d["vol_z"] >= z_min)].copy()
    if grandes.empty:
        return pd.DataFrame()
    pregoes_com = set(eventos["pregao"]) if eventos is not None and len(eventos) else set()
    idx = d.index
    tem = []
    for dia in grandes.index:
        i = idx.get_loc(dia)
        viz = {idx[j] for j in range(max(0, i - 1), min(len(idx), i + 2))}
        tem.append(bool(viz & pregoes_com))
    grandes["com_noticia"] = tem
    grandes["leitura"] = np.where(
        grandes["com_noticia"], "Fluxo junto com notícia (reação)", "Fluxo SEM notícia (possível posicionamento informado)"
    )
    return grandes[["close", "ret", "volume", "vol_z", "delta_fin", "frac_compra", "com_noticia", "leitura"]].sort_index(ascending=False)


def por_pregao(eventos: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por pregão com notícia: várias manchetes do mesmo dia são UM
    evento (o retorno anormal é o mesmo), senão a contagem infla."""
    if eventos is None or eventos.empty:
        return pd.DataFrame()
    g = eventos.groupby("pregao")
    df = pd.DataFrame(
        {
            "manchetes": g.size(),
            "sentimento_medio": g["sentimento"].mean(),
            "ar_dia_pct": g["ar_dia_pct"].first(),
            "car_2d_pct": g["car_2d_pct"].first(),
            "t_ar": g["t_ar"].first(),
            "t_car": g["t_car"].first(),
            "volume_z": g["volume_z"].first(),
            "veredito": g["veredito"].first(),
            "principal": g.apply(lambda x: x.loc[x["sentimento"].abs().idxmax(), "titulo"], include_groups=False),
        }
    )
    sent = df["sentimento_medio"]
    df["coerencia"] = np.where(
        (sent.abs() < 0.05) | (df["veredito"] == "Não interferiu"), "—",
        np.where(np.sign(sent) == np.sign(df["car_2d_pct"]), "Coerente", "Reação contrária"),
    )
    return df.sort_index(ascending=False)


def resumo(eventos: pd.DataFrame) -> dict:
    if eventos is None or eventos.empty:
        return {"disponivel": False}
    dias = por_pregao(eventos)
    return {
        "disponivel": True,
        "n": int(len(eventos)),
        "pregoes": int(len(dias)),
        "interferiu": int((dias["veredito"] == "Interferiu").sum()),
        "fraca": int((dias["veredito"] == "Interferência fraca").sum()),
        "nao": int((dias["veredito"] == "Não interferiu").sum()),
        "sentimento_medio_7d": float(
            eventos.loc[eventos["publicada"] >= eventos["publicada"].max() - pd.Timedelta(days=7), "sentimento"].mean()
        ),
        "reacoes_contrarias": int((dias["coerencia"] == "Reação contrária").sum()),
    }
