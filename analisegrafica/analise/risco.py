"""Risco × retorno por período.

Métricas clássicas, todas calculadas sobre retornos diários de fechamento
ajustado (dividendos/desdobramentos):

- retorno total e anualizado (CAGR, só a partir de ~1 ano)
- volatilidade anualizada (desvio-padrão × √dias_ano: 252 ações, 365 cripto)
- Sharpe e Sortino (taxa livre de risco = média do T-bill de 13 semanas no período)
- drawdown máximo (com datas de pico e fundo) e Calmar (CAGR / |drawdown|)
- VaR e CVaR históricos de 1 dia a 95%
- beta e correlação contra a referência do ativo (SPY; altcoins contra o BTC)
- Omega (razão ganho/perda sobre o limiar 0), Ulcer Index (profundidade×duração
  do drawdown) e Information Ratio (retorno ativo ÷ erro de tracking contra a
  referência) — razões adicionais no estilo de terminais de análise mais amplos
  (ideia do FinceptTerminal; cálculo próprio). Descrevem o passado, não preveem.

Com menos de 20 retornos (1 dia, 1 semana) as razões não têm amostra: o
resultado traz `amostra_pequena=True` e deixa Sharpe/Sortino/beta vazios.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..ativos import inicio_do_periodo

MIN_AMOSTRA = 20


def _f(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) else None


def recortar(serie: pd.Series, periodo: str) -> pd.Series:
    """Período que termina na última data, incluindo o fechamento ANTERIOR ao
    início (base do retorno). Para '1d', os dois últimos fechamentos."""
    serie = serie.dropna()
    if serie.empty:
        return serie
    if periodo == "1d":
        return serie.iloc[-2:]
    ini = inicio_do_periodo(serie.index[-1], periodo)
    pos = serie.index.searchsorted(ini)
    return serie.iloc[max(pos - 1, 0):]


def drawdown(fech: pd.Series) -> pd.Series:
    return fech / fech.cummax() - 1


def metricas(fech: pd.Series, ref: pd.Series | None, rf_anual: float, dias_ano: int, periodo: str) -> dict:
    """`fech` e `ref` já são as séries COMPLETAS; o recorte é feito aqui."""
    x = recortar(fech, periodo)
    cobertura_total = len(fech.dropna()) and x.index[0] <= inicio_do_periodo(fech.dropna().index[-1], periodo)
    if len(x) < 2:
        return {"periodo": periodo, "disponivel": False, "motivo": "histórico insuficiente"}
    r = x.pct_change().dropna()
    total = x.iloc[-1] / x.iloc[0] - 1
    anos = (x.index[-1] - x.index[0]).days / 365.25
    pequena = len(r) < MIN_AMOSTRA
    out: dict = {
        "periodo": periodo,
        "disponivel": True,
        "inicio": x.index[0].strftime("%Y-%m-%d"),
        "fim": x.index[-1].strftime("%Y-%m-%d"),
        "n_retornos": int(len(r)),
        "amostra_pequena": bool(pequena),
        "historico_completo": bool(cobertura_total),
        "retorno_total": _f(total),
        "retorno_anualizado": _f((1 + total) ** (1 / anos) - 1) if anos >= 0.9 and total > -1 else None,
        "melhor_dia": _f(r.max()),
        "pior_dia": _f(r.min()),
        "pct_dias_positivos": _f((r > 0).mean()),
    }
    dd = drawdown(x)
    fundo = dd.idxmin()
    pico = x.loc[:fundo].idxmax()
    out.update(
        drawdown_max=_f(dd.min()),
        drawdown_pico=pico.strftime("%Y-%m-%d"),
        drawdown_fundo=fundo.strftime("%Y-%m-%d"),
        drawdown_atual=_f(dd.iloc[-1]),
    )
    if pequena:
        out.update(volatilidade=None, sharpe=None, sortino=None, calmar=None, var95=None, cvar95=None, beta=None,
                   correlacao=None, omega=None, ulcer=None, information_ratio=None, taxa_livre=_f(rf_anual))
        return out

    media_anual = r.mean() * dias_ano
    vol = r.std(ddof=1) * np.sqrt(dias_ano)
    queda = np.sqrt(np.mean(np.minimum(r, 0) ** 2)) * np.sqrt(dias_ano)
    q05 = r.quantile(0.05)
    ganhos = r[r > 0].sum()
    perdas = -r[r < 0].sum()
    out.update(
        volatilidade=_f(vol),
        sharpe=_f((media_anual - rf_anual) / vol) if vol > 0 else None,
        sortino=_f((media_anual - rf_anual) / queda) if queda > 0 else None,
        var95=_f(-q05),
        cvar95=_f(-r[r <= q05].mean()),
        # Omega (limiar 0): soma dos ganhos ÷ soma das perdas; Ulcer Index: RMS do caminho do drawdown
        omega=_f(ganhos / perdas) if perdas > 0 else None,
        ulcer=_f(np.sqrt(np.mean(dd.to_numpy() ** 2))),
        taxa_livre=_f(rf_anual),
    )
    cagr = out["retorno_anualizado"]
    out["calmar"] = _f(cagr / abs(out["drawdown_max"])) if cagr is not None and out["drawdown_max"] else None

    out["beta"], out["correlacao"], out["information_ratio"] = None, None, None
    if ref is not None and len(ref.dropna()):
        rr = ref.dropna().pct_change()
        junto = pd.concat([r, rr], axis=1, join="inner").dropna()
        if len(junto) >= MIN_AMOSTRA and junto.iloc[:, 1].var() > 0:
            out["beta"] = _f(junto.iloc[:, 0].cov(junto.iloc[:, 1]) / junto.iloc[:, 1].var())
            out["correlacao"] = _f(junto.iloc[:, 0].corr(junto.iloc[:, 1]))
            ativo_menos_ref = junto.iloc[:, 0] - junto.iloc[:, 1]   # retorno ativo (excesso sobre a referência)
            erro_tracking = ativo_menos_ref.std(ddof=1) * np.sqrt(dias_ano)
            out["information_ratio"] = _f(ativo_menos_ref.mean() * dias_ano / erro_tracking) if erro_tracking > 0 else None
    return out


def serie_drawdown(fech: pd.Series, periodo: str, max_pontos: int = 600) -> list[dict]:
    x = recortar(fech, periodo)
    if len(x) < 2:
        return []
    dd = drawdown(x)
    passo = max(1, int(np.ceil(len(dd) / max_pontos)))
    if passo > 1:
        # mantém o pior ponto de cada bloco (o fundo não pode sumir na amostragem)
        grupos = np.arange(len(dd)) // passo
        dd = dd.groupby(grupos).apply(lambda g: g.loc[[g.idxmin()]]).droplevel(0)
    return [{"data": i.strftime("%Y-%m-%d"), "valor": _f(v)} for i, v in dd.items()]


def leitura(m: dict, ticker: str) -> str:
    """Uma frase descritiva (não é recomendação)."""
    if not m.get("disponivel"):
        return "Sem histórico suficiente para o período."
    if m.get("amostra_pequena"):
        return (f"Período curto ({m['n_retornos']} retornos): só o retorno e o drawdown são informativos; "
                "razões de risco precisam de pelo menos 20 observações.")
    partes = []
    if m.get("sharpe") is not None:
        s = m["sharpe"]
        qual = "alto" if s >= 1 else "moderado" if s >= 0.5 else "baixo" if s >= 0 else "negativo"
        partes.append(f"retorno por unidade de risco {qual} (Sharpe {s:.2f})")
    if m.get("drawdown_max") is not None:
        partes.append(f"pior queda do pico ao fundo de {m['drawdown_max'] * 100:.0f}%")
    if m.get("beta") is not None:
        b = m["beta"]
        partes.append(f"beta {b:.2f} ({'amplifica' if b > 1.1 else 'acompanha' if b > 0.9 else 'amortece'} a referência)")
    return f"{ticker}: " + "; ".join(partes) + "." if partes else ""
