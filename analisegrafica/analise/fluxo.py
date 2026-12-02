"""Fluxo de dinheiro: quem está agredindo (compra x venda), quanto e quando.

Sem acesso ao livro de ofertas (tape), estimamos o lado de cada barra com a
**Classificação de Volume em Bloco (BVC)** de Easley, López de Prado & O'Hara
(2012): a fração do volume que foi COMPRA é a probabilidade

        P(compra) = F( ΔP / σ_ΔP )

onde F é a CDF de uma t de Student. Barra que sobe muito em relação à
volatilidade típica -> volume quase todo comprador; que cai -> vendedor.
Isso dá o "delta" (compra - venda) por barra, em ações e em dinheiro.

Indicadores clássicos de fluxo vêm da biblioteca `ta` (github.com/bukosabino/ta):
CMF (Chaikin Money Flow), MFI, OBV, Acumulação/Distribuição, VWAP, ATR, IFR.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import ta
from scipy import stats

GL_T = 3  # graus de liberdade da t de Student (caudas gordas)


# ---------------------------------------------------------------- BVC
def fracao_compra(dp: pd.Series, janela: int = 50, gl: float = GL_T) -> pd.Series:
    sigma = dp.rolling(janela, min_periods=max(10, janela // 5)).std()
    sigma = sigma.bfill()
    z = (dp / sigma.replace(0, np.nan)).fillna(0.0)
    return pd.Series(stats.t.cdf(z, gl), index=dp.index)


def _variacao_intraday(df: pd.DataFrame) -> pd.Series:
    """ΔP dentro do pregão: na 1ª barra do dia usa fechamento - abertura (ignora o gap)."""
    dp = df["close"].diff()
    dias = pd.Series(df.index.date, index=df.index)
    primeira = dias.ne(dias.shift())
    dp[primeira] = (df["close"] - df["open"])[primeira]
    return dp


def _z_robusto(x: pd.Series, janela: int) -> pd.Series:
    """z-score robusto (mediana/MAD) usando só o passado (shift 1 = sem olhar o futuro)."""
    med = x.rolling(janela, min_periods=janela // 3).median().shift(1)
    mad = (x - med).abs().rolling(janela, min_periods=janela // 3).median().shift(1) * 1.4826
    return (x - med) / mad.replace(0, np.nan)


# ---------------------------------------------------------------- diário
def metricas_diarias(df: pd.DataFrame) -> pd.DataFrame:
    o, h, l, c, v = (df[k] for k in ("open", "high", "low", "close", "volume"))
    out = df.copy()
    preco_tipico = (h + l + c) / 3
    frac = fracao_compra(c.diff(), janela=60)
    out["frac_compra"] = frac
    out["delta"] = v * (2 * frac - 1)                       # ações líquidas compradas (+) / vendidas (-)
    out["delta_fin"] = out["delta"] * preco_tipico          # em dinheiro
    out["financeiro"] = v * preco_tipico
    out["delta_acum"] = out["delta"].cumsum()
    vol_med20 = v.rolling(20, min_periods=5).mean()
    out["fluxo_1d"] = out["delta"] / vol_med20              # fração de um dia médio
    out["fluxo_5d"] = out["delta"].rolling(5).sum() / (vol_med20 * 5)
    out["fluxo_20d"] = out["delta"].rolling(20).sum() / (vol_med20 * 20)

    out["cmf"] = ta.volume.ChaikinMoneyFlowIndicator(h, l, c, v, window=20).chaikin_money_flow()
    out["mfi"] = ta.volume.MFIIndicator(h, l, c, v, window=14).money_flow_index()
    out["obv"] = ta.volume.OnBalanceVolumeIndicator(c, v).on_balance_volume()
    out["acum_dist"] = ta.volume.AccDistIndexIndicator(h, l, c, v).acc_dist_index()
    out["vwap20"] = ta.volume.VolumeWeightedAveragePrice(h, l, c, v, window=20).volume_weighted_average_price()
    atr = ta.volatility.AverageTrueRange(h, l, c, window=14).average_true_range()
    out["atr"] = atr.replace(0, np.nan)
    out["ifr"] = ta.momentum.RSIIndicator(c, window=14).rsi()
    for n in (20, 50, 200):
        out[f"mm{n}"] = c.rolling(n, min_periods=n // 2).mean()

    out["ret"] = c.pct_change()
    out["vol_z"] = _z_robusto(np.log(v.replace(0, np.nan)), 60)
    out["rvol"] = v / v.rolling(20, min_periods=5).median().shift(1)
    faixa = (h - l).replace(0, np.nan)
    out["clv"] = (((c - l) - (h - c)) / faixa).fillna(0)      # +1 fechou na máxima, -1 na mínima
    out["amplitude_atr"] = (h - l) / out["atr"].shift(1)
    out["ret_atr"] = c.diff() / out["atr"].shift(1)

    # tendência: direção da média de 20 (sempre ±1) e há quantos pregões
    inclin = out["mm20"].diff(5)
    out["direcao"] = np.sign(inclin).replace(0, np.nan).ffill().fillna(1).astype(int)
    grupo = out["direcao"].ne(out["direcao"].shift()).cumsum()
    out["dias_tendencia"] = out.groupby(grupo).cumcount() + 1
    out["extensao_atr"] = (c - out["mm20"]) / out["atr"]
    out["max20"] = h.rolling(20).max()
    out["min20"] = l.rolling(20).min()
    return out


# ---------------------------------------------------------------- intraday
def _janela_pregao(hora: pd.Timestamp, abertura: pd.Timestamp, fechamento: pd.Timestamp) -> str:
    total = (fechamento - abertura).total_seconds() or 1
    pos = (hora - abertura).total_seconds() / total
    if pos < 0.1:
        return "Abertura"
    if pos < 0.4:
        return "Manhã / 1ª metade"
    if pos < 0.6:
        return "Meio do pregão"
    if pos < 0.9:
        return "Tarde / 2ª metade"
    return "Fechamento"


def metricas_intraday(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    out["dia"] = out.index.date
    out["horario"] = out.index.strftime("%H:%M")
    dp = _variacao_intraday(out)
    out["dp"] = dp
    out["frac_compra"] = fracao_compra(dp, janela=100)
    out["delta"] = out["volume"] * (2 * out["frac_compra"] - 1)
    tp = (out["high"] + out["low"] + out["close"]) / 3
    out["financeiro"] = out["volume"] * tp
    out["delta_fin"] = out["delta"] * tp
    sig = dp.rolling(200, min_periods=30).std().bfill()
    out["ret_z"] = dp / sig.replace(0, np.nan)
    # volume esperado para o MESMO horário (sazonalidade intradiária)
    esperado = out.groupby("horario")["volume"].transform("median")
    out["mult_volume"] = out["volume"] / esperado.replace(0, np.nan)
    g = out.groupby("dia")
    out["primeira"] = g.cumcount() == 0
    out["ultima"] = g.cumcount(ascending=False) == 0
    # VWAP do dia
    out["vwap_dia"] = (tp * out["volume"]).groupby(out["dia"]).cumsum() / out["volume"].groupby(out["dia"]).cumsum()
    return out


def grandes_negocios(intr: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Detecta barras de grande capital e as agrupa em episódios.

    Retorna (barras, episodios). Cada barra recebe:
      - tipo: Agressão compradora / vendedora, Absorção, Leilão, Bloco neutro
      - p_compra: probabilidade (BVC) de o volume ter sido comprador
      - horário e janela do pregão (abertura, meio, fechamento...)
    """
    if intr.empty or len(intr) < 50:
        return pd.DataFrame(), pd.DataFrame()
    df = intr
    q_fin = df["financeiro"].quantile(cfg["quantil_financeiro"])
    q_ext = df["financeiro"].quantile(cfg["quantil_extremo"])
    marca = ((df["mult_volume"] >= cfg["multiplo_volume"]) & (df["financeiro"] >= q_fin)) | (df["financeiro"] >= q_ext)
    if "bloco" in df:
        marca |= df["bloco"].fillna(False).astype(bool)
    if "suspeito" in df:
        # barra cujo volume foi corrigido por inconsistência com o oficial NUNCA
        # vira "grande negócio": print fantasma tem a mesma cara de absorção
        # (volume enorme, preço parado) e geraria sinal falso
        marca &= ~df["suspeito"].fillna(False).astype(bool)
    b = df[marca].copy()
    if b.empty:
        return b, pd.DataFrame()

    # contexto: direção dos 30 últimos candles antes da barra
    tendencia_previa = np.sign(df["close"] - df["close"].shift(30)).reindex(b.index).fillna(0)
    tipos, lados = [], []
    for (idx, r), tend in zip(b.iterrows(), tendencia_previa):
        p = r["frac_compra"]
        if r.get("bloco", False):
            tipo = "Bloco confirmado (negócio direto / cruzamento)"
            lado = "compra" if p >= 0.6 else ("venda" if p <= 0.4 else "neutro")
        elif r["primeira"] or r["ultima"]:
            tipo = "Leilão de abertura" if r["primeira"] else "Leilão de fechamento"
            lado = "compra" if p >= 0.6 else ("venda" if p <= 0.4 else "neutro")
        elif abs(r["ret_z"]) < 0.5 and r["mult_volume"] >= cfg["multiplo_volume"]:
            # muito volume, preço parado = alguém grande passivo segurando o outro lado
            if tend > 0:
                tipo, lado = "Absorção vendedora (oferta segurando alta)", "venda"
            elif tend < 0:
                tipo, lado = "Absorção compradora (demanda segurando queda)", "compra"
            else:
                tipo, lado = "Absorção (lado indefinido)", "neutro"
        elif p >= 0.6:
            tipo, lado = "Agressão compradora", "compra"
        elif p <= 0.4:
            tipo, lado = "Agressão vendedora", "venda"
        else:
            tipo, lado = "Bloco neutro / cruzamento", "neutro"
        tipos.append(tipo)
        lados.append(lado)
    b["tipo"] = tipos
    b["lado"] = lados
    b["p_compra"] = b["frac_compra"]

    # janela do pregão (abertura/meio/fechamento) — usa o horário real de cada dia
    lim = df.groupby("dia").apply(lambda x: (x.index.min(), x.index.max()), include_groups=False)
    b["janela"] = [_janela_pregao(i, *lim[d]) for i, d in zip(b.index, b["dia"])]

    # episódios: barras próximas viram uma única "operação" com início/fim/duração
    passo = df.index.to_series().diff().median()
    novo = (b.index.to_series().diff() > passo * (cfg["juntar_barras"] + 1)) | (b["dia"] != pd.Series(b["dia"]).shift().values)
    b["episodio"] = novo.cumsum().values
    eps = []
    for k, g in b.groupby("episodio"):
        ini, fim = g.index.min(), g.index.max() + passo
        dentro = df.loc[g.index.min(): g.index.max()]
        fin = g["financeiro"].sum()
        delta = g["delta_fin"].sum()
        p = float((g["frac_compra"] * g["financeiro"]).sum() / fin) if fin else 0.5
        eps.append(
            {
                "episodio": int(k),
                "inicio": ini,
                "fim": fim,
                "duracao_min": round((fim - ini).total_seconds() / 60, 1),
                "barras": len(g),
                "janela": g["janela"].iloc[0],
                "tipo_dominante": g.groupby("tipo")["financeiro"].sum().idxmax(),
                "lado": "compra" if p >= 0.55 else ("venda" if p <= 0.45 else "neutro"),
                "p_compra": p,
                "financeiro": fin,
                "delta_fin": delta,
                "preco_ini": float(dentro["open"].iloc[0]),
                "preco_fim": float(dentro["close"].iloc[-1]),
                "variacao_pct": float(dentro["close"].iloc[-1] / dentro["open"].iloc[0] - 1) * 100,
                "mult_volume_max": float(g["mult_volume"].max()),
            }
        )
    episodios = pd.DataFrame(eps).sort_values("inicio", ascending=False).reset_index(drop=True)
    return b, episodios


def perfil_horario(intr: pd.DataFrame, minutos: int = 30) -> pd.DataFrame:
    """Onde (em que horário) o fluxo líquido costuma se concentrar."""
    if intr.empty:
        return pd.DataFrame()
    x = intr.copy()
    x["faixa"] = x.index.floor(f"{minutos}min").strftime("%H:%M")
    dias = x["dia"].nunique()
    p = x.groupby("faixa").agg(delta_fin=("delta_fin", "sum"), financeiro=("financeiro", "sum"))
    p["delta_medio_dia"] = p["delta_fin"] / max(dias, 1)
    p["pct_financeiro"] = p["financeiro"] / p["financeiro"].sum() * 100
    p["desequilibrio"] = p["delta_fin"] / p["financeiro"]
    return p.reset_index()
