"""Medo × ganância do mercado SOBRE UM ATIVO (0 = medo extremo, 100 = ganância extrema).

Mesmo espírito do índice da CNN (ações) e do alternative.me (cripto), mas
calculado para o ativo escolhido e com cada componente à mostra:

  componente            leitura de MEDO quando...                         escala
  --------------------  ------------------------------------------------  -------------------------
  momentum              preço abaixo da média de 125 pregões               percentil 5 anos
  distância da máxima   longe da máxima de 52 semanas                      percentil 5 anos
  volatilidade 20d      volatilidade realizada alta                        percentil 5 anos (inverso)
  fluxo 20d (BVC)       saldo estimado vendedor                            percentil 5 anos
  vol. implícita/real.  opções caras em relação ao que o preço já anda     escala fixa (sem histórico de IV)
  put/call (volume)     muita proteção (put) comprada                      escala fixa ou percentil
  venda a descoberto    pico de short volume (FINRA, z-score 30 dias)      escala fixa
  VIX                   medo do mercado acionário em geral                 percentil 5 anos (inverso)
  estrutura do VIX      VIX ≥ VIX3M (curva invertida = pânico de curto)   escala fixa
  Fear & Greed cripto   (cripto) índice público alternative.me             o próprio valor
  DVOL                  (BTC/ETH) volatilidade implícita alta              percentil 1 ano (inverso)

O índice final é a média simples dos componentes disponíveis. É uma LEITURA
do humor (descritiva), não um sinal validado de compra/venda.

Sessão 36 (pedido: "escala medo × ganância por ativo na carteira" + "alerta no medo extremo ou ganância extrema"):
`serie_diaria` é o índice de cada FECHAMENTO só com os componentes que têm série — o mesmo da linha do tempo da página
do ativo —, usado na carteira e no alerta (as fotos do dia das opções e do FINRA ficam só na página do ativo).
`entradas_em_extremo` = os dias em que o índice ENTROU numa faixa extrema (o dia anterior não estava nela).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FAIXAS = [(25, "Medo extremo"), (45, "Medo"), (56, "Neutro"), (76, "Ganância"), (101, "Ganância extrema")]
MEDO_EXTREMO = 25        # abaixo disso: medo extremo (as mesmas bordas das FAIXAS; o teste confere)
GANANCIA_EXTREMA = 76    # daí para cima: ganância extrema
JANELA_PCT = 1260  # ~5 anos de pregões


def faixa(valor: float | None) -> str:
    if valor is None or not np.isfinite(valor):
        return "Indisponível"
    for limite, nome in FAIXAS:
        if valor < limite:
            return nome
    return FAIXAS[-1][1]


def _clip(x: float) -> float:
    return float(np.clip(x, 0, 100))


def percentil_movel(x: pd.Series, janela: int = JANELA_PCT, minimo: int = 250) -> pd.Series:
    """Percentil (0–100) de cada ponto dentro da sua janela PASSADA (sem futuro)."""
    return x.rolling(janela, min_periods=minimo).rank(pct=True) * 100


def series_historicas(d: pd.DataFrame, dias_ano: int) -> dict[str, pd.Series]:
    """Componentes com histórico, já em pontuação 0–100 (100 = ganância).
    `d` = saída de fluxo.metricas_diarias."""
    c = d["close"]
    mm125 = c.rolling(125, min_periods=100).mean()
    maxima = d["high"].rolling(dias_ano, min_periods=dias_ano // 2).max()
    vol20 = c.pct_change().rolling(20).std() * np.sqrt(dias_ano)
    janela = JANELA_PCT if dias_ano == 252 else 5 * 365
    return {
        "momentum": percentil_movel(c / mm125 - 1, janela),
        "maxima_52s": percentil_movel(c / maxima - 1, janela),
        "volatilidade": 100 - percentil_movel(vol20, janela),
        "fluxo_20d": percentil_movel(d["fluxo_20d"], janela),
    }


def _ultimo(s: pd.Series) -> float | None:
    s = s.dropna()
    return float(s.iloc[-1]) if len(s) else None


def componentes(d: pd.DataFrame, dias_ano: int, *, opcoes: dict | None = None, iv_atm: float | None = None,
                finra: pd.DataFrame | None = None, vix: pd.Series | None = None, vix3m: pd.Series | None = None,
                fng_cripto: pd.Series | None = None, dvol: pd.Series | None = None) -> list[dict]:
    """Lista de componentes {chave, nome, grupo, pontuacao, valor, leitura, escala}."""
    out: list[dict] = []
    c = d["close"]
    hist = series_historicas(d, dias_ano)

    def add(chave, nome, grupo, pont, valor_txt, leitura, escala):
        if pont is None or not np.isfinite(pont):
            return
        out.append({"chave": chave, "nome": nome, "grupo": grupo, "pontuacao": round(_clip(pont), 1),
                    "valor": valor_txt, "leitura": leitura, "escala": escala})

    mm125 = c.rolling(125, min_periods=100).mean().iloc[-1]
    dist = c.iloc[-1] / mm125 - 1 if np.isfinite(mm125) else np.nan
    add("momentum", "Momentum (preço × média de 125)", "ativo", _ultimo(hist["momentum"]),
        f"{dist * 100:+.1f}% da média", "abaixo da média = medo; acima = ganância", "percentil 5 anos")

    maxima = d["high"].iloc[-dias_ano:].max()
    dmax = c.iloc[-1] / maxima - 1
    add("maxima_52s", "Distância da máxima de 52 semanas", "ativo", _ultimo(hist["maxima_52s"]),
        f"{dmax * 100:.1f}% da máxima", "longe da máxima = medo", "percentil 5 anos")

    vol20 = c.pct_change().iloc[-20:].std() * np.sqrt(dias_ano)
    add("volatilidade", "Volatilidade realizada (20 pregões)", "ativo", _ultimo(hist["volatilidade"]),
        f"{vol20 * 100:.0f}% a.a.", "volatilidade alta = medo", "percentil 5 anos (inverso)")

    add("fluxo_20d", "Fluxo estimado 20 pregões (BVC)", "ativo", _ultimo(hist["fluxo_20d"]),
        f"{d['fluxo_20d'].iloc[-1] * 100:+.0f}% de um dia médio", "saldo vendedor = medo", "percentil 5 anos")

    if iv_atm is not None and np.isfinite(iv_atm) and vol20 > 0:
        razao = iv_atm / vol20
        # prêmio de volatilidade típico ~1,1: acima disso o mercado paga caro por proteção
        add("iv_rv", "Vol. implícita ÷ realizada (opções ~30 dias)", "ativo", 50 - 80 * (razao - 1.1),
            f"IV {iv_atm * 100:.0f}% ÷ RV {vol20 * 100:.0f}% = {razao:.2f}",
            "opções caras em relação ao movimento real = medo", "escala fixa (sem histórico de IV)")

    if opcoes and opcoes.get("disponivel") and opcoes.get("put_call_volume") is not None:
        pc = float(opcoes["put_call_volume"])
        hist_pc = opcoes.get("historico")
        if isinstance(hist_pc, pd.DataFrame) and len(hist_pc) >= 20:
            pont = 100 - float((hist_pc["put_call_volume"] < pc).mean() * 100)
            escala = f"percentil de {len(hist_pc)} fotos"
        else:
            pont = 50 - 100 * (pc - 0.7)
            escala = "escala fixa (0,7 = neutro)"
        if np.isfinite(pc):
            add("put_call", "Put/Call (volume de opções)", "ativo", pont, f"{pc:.2f}",
                "mais puts que o normal = proteção = medo", escala)

    if finra is not None and len(finra) >= 10 and "razao_z" in finra:
        z = float(finra["razao_z"].iloc[-1])
        add("short", "Venda a descoberto (FINRA, z 30 dias)", "ativo", 50 - 15 * z,
            f"{finra['razao'].iloc[-1] * 100:.0f}% do volume (z {z:+.1f})", "pico de vendido = medo", "escala fixa")

    if vix is not None and len(vix.dropna()) > 250:
        pv = 100 - percentil_movel(vix.dropna()).iloc[-1]
        add("vix", "VIX (medo do mercado acionário)", "mercado", pv, f"{vix.dropna().iloc[-1]:.1f}",
            "VIX alto = medo geral", "percentil 5 anos (inverso)")
        if vix3m is not None and len(vix3m.dropna()):
            r = float(vix.dropna().iloc[-1] / vix3m.dropna().iloc[-1])
            add("vix_estrutura", "Estrutura do VIX (VIX ÷ VIX3M)", "mercado", 50 - 250 * (r - 0.9), f"{r:.2f}",
                "≥ 1 = curva invertida, pânico de curto prazo", "escala fixa (0,9 = normal)")

    if fng_cripto is not None and len(fng_cripto):
        v = float(fng_cripto.iloc[-1])
        add("fng_cripto", "Fear & Greed de cripto (alternative.me)", "mercado", v, f"{v:.0f}",
            "índice público do mercado cripto", "o próprio valor (0–100)")

    if dvol is not None and len(dvol) > 120:
        p = 100 - (dvol < dvol.iloc[-1]).mean() * 100
        add("dvol", "DVOL — vol. implícita 30d (Deribit)", "ativo", p, f"{dvol.iloc[-1]:.0f}%",
            "opções caras = medo", "percentil 1 ano (inverso)")
    return out


def indice(comps: list[dict]) -> dict:
    if not comps:
        return {"valor": None, "faixa": "Indisponível", "n_componentes": 0}
    v = float(np.mean([c["pontuacao"] for c in comps]))
    por_grupo = {}
    for g in ("ativo", "mercado"):
        xs = [c["pontuacao"] for c in comps if c["grupo"] == g]
        por_grupo[g] = round(float(np.mean(xs)), 1) if xs else None
    return {"valor": round(v, 1), "faixa": faixa(v), "n_componentes": len(comps), "por_grupo": por_grupo}


def serie_diaria(d: pd.DataFrame, dias_ano: int, vix: pd.Series | None = None,
                 fng_cripto: pd.Series | None = None) -> pd.Series:
    """Índice de cada dia só com os componentes que TÊM histórico (as opções/FINRA são foto do dia e ficam de fora)."""
    df = pd.DataFrame(series_historicas(d, dias_ano))
    if vix is not None and len(vix.dropna()) > 250:
        df["vix"] = (100 - percentil_movel(vix.dropna())).reindex(df.index).ffill(limit=5)
    if fng_cripto is not None and len(fng_cripto):
        df["fng_cripto"] = fng_cripto.reindex(df.index).ffill(limit=3)
    return df.mean(axis=1, skipna=True).dropna()


def historico(d: pd.DataFrame, dias_ano: int, vix: pd.Series | None = None, fng_cripto: pd.Series | None = None,
              dias: int | None = None) -> list[dict]:
    """Índice diário do último ano só com os componentes que TÊM histórico (dito na interface)."""
    serie = serie_diaria(d, dias_ano, vix, fng_cripto).iloc[-(dias or dias_ano):]
    return [{"data": i.strftime("%Y-%m-%d"), "valor": round(float(v), 1)} for i, v in serie.items()]


def extremo(valor: float | None) -> str | None:
    """'medo' (medo extremo), 'ganancia' (ganância extrema) ou None."""
    if valor is None or not np.isfinite(valor):
        return None
    return "medo" if valor < MEDO_EXTREMO else "ganancia" if valor >= GANANCIA_EXTREMA else None


def entradas_em_extremo(serie: pd.Series, desde: pd.Timestamp | None = None) -> list[dict]:
    """Os dias em que o índice ENTROU numa faixa extrema: no dia anterior ele não estava nela. Ficar no extremo por
    semanas conta UMA entrada; sair e voltar conta outra. `desde` = só as entradas a partir desse dia."""
    s = serie.dropna()
    lado = s.map(extremo)
    entrou = lado.notna() & (lado != lado.shift(1))
    if len(entrou):
        entrou.iloc[0] = False                  # o 1º dia da série não tem "dia anterior" para comparar
    if desde is not None:
        entrou &= s.index >= desde
    return [{"data": i, "lado": lado[i], "valor": float(s[i])} for i in s.index[entrou.to_numpy()]]


def leitura(serie: pd.Series) -> dict:
    """O índice do último fechamento, a faixa, a variação de 1 e 5 pregões e há quantos pregões está nesta faixa."""
    s = serie.dropna()
    if not len(s):
        return {"valor": None, "faixa": "Indisponível", "extremo": None}
    v = float(s.iloc[-1])
    fx = s.map(faixa)
    mesma = (fx != fx.iloc[-1])[::-1].to_numpy()
    seguidos = int(mesma.argmax()) if mesma.any() else len(fx)
    return {"valor": round(v, 1), "faixa": faixa(v), "extremo": extremo(v), "data": s.index[-1].strftime("%Y-%m-%d"),
            "variacao_1": round(v - float(s.iloc[-2]), 1) if len(s) >= 2 else None,
            "variacao_5": round(v - float(s.iloc[-6]), 1) if len(s) >= 6 else None,
            "pregoes_na_faixa": seguidos}


def iv_atm_30d(cadeia: pd.DataFrame, preco: float) -> float | None:
    """Volatilidade implícita no dinheiro do vencimento mais perto de 30 dias
    (média de call e put no strike mais próximo do preço)."""
    if cadeia is None or cadeia.empty or "impliedVolatility" not in cadeia:
        return None
    x = cadeia.copy()
    x["dias"] = (pd.to_datetime(x["vencimento"]) - pd.Timestamp.today().normalize()).dt.days
    x = x[(x["dias"] >= 7) & (x["impliedVolatility"] > 0.01) & (x["impliedVolatility"] < 5)]
    if x.empty:
        return None
    venc = x.loc[(x["dias"] - 30).abs().idxmin(), "vencimento"]
    v = x[x["vencimento"] == venc]
    strike = v.loc[(v["strike"] - preco).abs().idxmin(), "strike"]
    iv = v[v["strike"] == strike]["impliedVolatility"].mean()
    return float(iv) if np.isfinite(iv) else None
