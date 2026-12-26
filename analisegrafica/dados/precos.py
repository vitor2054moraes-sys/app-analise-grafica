"""Preços e volumes via yfinance (github.com/ranaroussi/yfinance).

- diário: até N anos, OHLC ajustado (dividendos/desdobramentos)
- intraday: 1m (7 dias), 5m (60 dias), 60m (~2 anos). O 1m é ACUMULADO em
  cache a cada execução, então o histórico de grandes negócios cresce com o uso.
"""
from __future__ import annotations

import warnings

import pandas as pd
import yfinance as yf

from .. import cache
from ..ativos import sem_volume
from . import cambio

warnings.filterwarnings("ignore", category=FutureWarning)

_PERIODO = {"1m": "7d", "2m": "60d", "5m": "60d", "15m": "60d", "30m": "60d", "60m": "730d"}


def _padronizar(df: pd.DataFrame, ticker: str = "") -> pd.DataFrame:
    """Barras sem volume saem (pregão sem negócio, linha fantasma do Yahoo) — MENOS no câmbio, que não tem volume na
    fonte (o Yahoo manda 0 em toda barra de "=X"; sessão 30)."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].copy()
    tem_volume = df["volume"] > 0 if not sem_volume(ticker) else True
    df = df[tem_volume & df["close"].notna()]
    return df


def diario(ticker: str, anos: int = 5) -> pd.DataFrame:
    def _baixa(periodo: str) -> pd.DataFrame:
        df = _padronizar(yf.Ticker(ticker).history(period=periodo, interval="1d", auto_adjust=True), ticker)
        df.index = pd.DatetimeIndex(df.index.tz_localize(None).normalize(), name="data")
        return df[~df.index.duplicated(keep="last")]

    def baixar():
        df = _baixa(f"{anos}y")
        # o pedido de N anos às vezes vem sem o último pregão: completa com o recente
        rec = _baixa("1mo")
        novos = rec[rec.index > df.index.max()] if len(df) else rec
        df = pd.concat([df, novos]).sort_index()
        return cambio.corrigir(df, cambio.ultimo(ticker)) if cambio.eh_par(ticker) else df

    chave = _chave("diario", ticker, f"{anos}y")
    return cache.memo(chave, validade_diario(ticker, cache.idade_horas(chave)), baixar)


VALIDADE_DIARIO_H = 4


def _chave(tipo: str, ticker: str, resto: str) -> str:
    """Nos pares de câmbio, "_v2": o que foi guardado antes da sessão 54 tem o fechamento no dia errado."""
    return f"{tipo}_{ticker}_{resto}{'_v2' if cambio.eh_par(ticker) else ''}"


def ultimo_fechamento(ticker: str, agora: pd.Timestamp | None = None) -> pd.Timestamp:
    """Momento (UTC) do fechamento mais recente que JÁ passou: 16h10 de Nova York num dia útil (ações/ETFs; feriado
    conta como dia útil — no pior caso baixa uma vez a mais), 18h10 de São Paulo na B3 (sessão 29) ou 0h UTC (cripto,
    que fecha o dia em UTC; o câmbio também — sessão 30)."""
    agora = agora if agora is not None else pd.Timestamp.now(tz="UTC")
    if ticker.upper().endswith("-USD") or sem_volume(ticker):   # cripto e câmbio fecham o dia em UTC (sessão 30)
        return agora.tz_convert("UTC").normalize()
    b3 = ticker.upper().endswith(".SA")
    ny = agora.tz_convert("America/Sao_Paulo" if b3 else "America/New_York")
    corte = ny.normalize() + (pd.Timedelta(hours=18, minutes=10) if b3 else pd.Timedelta(hours=16, minutes=10))
    if ny < corte:
        corte -= pd.Timedelta(days=1)
    while corte.weekday() >= 5:
        corte -= pd.Timedelta(days=1)
    return corte.tz_convert("UTC")


def validade_diario(ticker: str, idade_h: float | None, agora: pd.Timestamp | None = None) -> float:
    """Sessão 17: o histórico gravado DURANTE o pregão traz a barra do dia ainda parcial; depois do fechamento ela
    passava por fechada até o cache vencer (até 4 h) — RSI, setups, liquidez e regiões liam um "último fechamento"
    errado. Agora o cache gravado antes do último fechamento vence na hora."""
    if idade_h is None:
        return VALIDADE_DIARIO_H
    agora = agora if agora is not None else pd.Timestamp.now(tz="UTC")
    desde = (agora - ultimo_fechamento(ticker, agora)).total_seconds() / 3600
    return min(VALIDADE_DIARIO_H, desde) if idade_h > desde else VALIDADE_DIARIO_H


def volume_oficial_recente(ticker: str) -> pd.Series:
    """Volume diário oficial do último mês, INCLUINDO o pregão de hoje.

    Logo após o fechamento o Yahoo publica a linha do dia com preços vazios
    mas o volume oficial já preenchido — esse volume é o juiz da
    reconciliação do intraday (ver analise/qualidade.py)."""
    def baixar():
        df = yf.Ticker(ticker).history(period="1mo", interval="1d", auto_adjust=True)
        v = df["Volume"]
        v = v[v > 0]
        v.index = pd.DatetimeIndex(v.index.tz_localize(None).normalize(), name="data")
        return v[~v.index.duplicated(keep="last")].astype(float)

    v = cache.memo(f"volof_{ticker}", 1, baixar)
    return v if v is not None else pd.Series(dtype=float)


def intraday(ticker: str, intervalo: str = "5m") -> pd.DataFrame:
    """Barras intraday no fuso da bolsa (tz-aware)."""
    periodo = _PERIODO[intervalo]

    def baixar():
        return _padronizar(yf.Ticker(ticker).history(period=periodo, interval=intervalo, auto_adjust=False), ticker)

    novo = cache.memo(f"intra_{ticker}_{intervalo}_recente", 1, baixar)
    if novo is None or novo.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    if intervalo in ("1m", "5m"):
        # guarda tudo o que já foi visto: o Yahoo descarta o passado
        return cache.acumular_serie(f"intra_{ticker}_{intervalo}_historico", novo)
    return novo


def perfil(ticker: str) -> dict:
    """Identidade do ativo para o app: nome, tipo (quoteType), moeda, setor.

    Chave de cache própria (`perfil_`) para não misturar com o `info_` antigo,
    que não guardava o tipo."""
    def baixar():
        t = yf.Ticker(ticker)
        i = t.info or {}
        if not i.get("quoteType") and not i.get("shortName"):
            return None
        return {
            "ticker": ticker,
            "nome": i.get("longName") or i.get("shortName") or ticker,
            "tipo": i.get("quoteType") or "",
            "moeda": i.get("currency") or "USD",
            "setor": i.get("sector") or "",
            "industria": i.get("industry") or "",
            "bolsa": i.get("fullExchangeName") or i.get("exchange") or "",
            "primeiro_pregao": i.get("firstTradeDateEpochUtc") or i.get("firstTradeDateMilliseconds"),
        }

    return cache.memo(f"perfil_{ticker}", 24 * 7, baixar)


def tamanho(ticker: str) -> dict | None:
    """Tamanho do ativo em US$ (Yahoo): valor de mercado (cripto: preço × moedas em circulação) ou, num fundo,
    o patrimônio (`totalAssets`). Também a categoria do fundo (ex.: "Long Government"). Cache de 24 h."""
    def baixar():
        try:
            i = yf.Ticker(ticker).info or {}
        except Exception:  # noqa: BLE001
            return None
        for campo in ("marketCap", "totalAssets", "netAssets"):
            v = i.get(campo)
            if isinstance(v, (int, float)) and v > 0:
                return {"valor": float(v), "campo": campo, "categoria": i.get("category") or ""}
        return None

    return cache.memo(f"tamanho_{ticker}", 24, baixar)


def cotacao(ticker: str) -> dict:
    """Último preço e variação sobre o fechamento anterior (cache de 5 min)."""
    def baixar():
        fi = yf.Ticker(ticker).fast_info
        preco, anterior = float(fi["last_price"]), float(fi["previous_close"])
        return {"preco": preco, "anterior": anterior, "variacao_pct": (preco / anterior - 1) * 100 if anterior else None,
                "hora": pd.Timestamp.now(tz="UTC").isoformat()}

    return cache.memo(f"cotacao_{ticker}", 5 / 60, baixar)


def posicao_vendida(ticker: str) -> dict | None:
    """Posição vendida (short interest) do Yahoo — dado QUINZENAL da FINRA, com ~2 semanas de atraso."""
    def baixar():
        try:
            i = yf.Ticker(ticker).info or {}
        except Exception:  # noqa: BLE001
            return None
        if i.get("sharesShort") is None and i.get("shortPercentOfFloat") is None:
            return None
        data = i.get("dateShortInterest")
        return {"pct_float": i.get("shortPercentOfFloat"), "dias_para_zerar": i.get("shortRatio"),
                "acoes_vendidas": i.get("sharesShort"), "mes_anterior": i.get("sharesShortPriorMonth"),
                "float": i.get("floatShares"),
                "data": pd.Timestamp(int(data), unit="s").strftime("%Y-%m-%d") if data else None}

    return cache.memo(f"vendida_{ticker}", 12, baixar)


def acoes_em_circulacao(ticker: str) -> float | None:
    """Ações em circulação (para o giro diário da liquidez). Cache de 7 dias."""
    def baixar():
        try:
            v = yf.Ticker(ticker).fast_info["shares"]
        except Exception:  # noqa: BLE001
            return None
        return float(v) if v else None

    return cache.memo(f"acoes_{ticker}", 24 * 7, baixar)


# gráfico completo: TODO o histórico que o Yahoo dá em cada tempo gráfico (como no TradingView, dá
# para rolar até o começo). Intraday tem limite do Yahoo; 1 e 5 min crescem com o uso (acumulados).
INTERVALOS_GRAFICO = {"1m": "7 dias (cresce com o uso)", "5m": "60 dias (cresce com o uso)", "15m": "60 dias",
                      "60m": "2 anos", "1d": "desde o 1º pregão", "1wk": "desde o 1º pregão", "1mo": "desde o 1º pregão"}


def historico_grafico(ticker: str, intervalo: str) -> pd.DataFrame:
    if intervalo not in INTERVALOS_GRAFICO:
        raise ValueError(f"tempo gráfico inválido: {intervalo!r}")
    if intervalo in ("1m", "5m", "15m", "60m"):
        return intraday(ticker, intervalo)
    if cambio.eh_par(ticker) and intervalo != "1d":          # a semana e o mês do câmbio saem do diário já corrigido
        return cambio.juntar(historico_grafico(ticker, "1d"), intervalo)

    def baixar(**janela):
        df = _padronizar(yf.Ticker(ticker).history(interval=intervalo, auto_adjust=True, **(janela or {"period": "max"})), ticker)
        df.index = pd.DatetimeIndex(df.index.tz_localize(None).normalize(), name="data")
        df = df[~df.index.duplicated(keep="last")]
        return cambio.corrigir(df, cambio.ultimo(ticker)) if cambio.eh_par(ticker) else df

    # sessão 14: vencido, baixa só as últimas barras e emenda (conferindo as barras em comum: se um dividendo ou
    # desdobramento reajustou o passado, baixa tudo de novo — o histórico é ajustado por dividendos)
    chave = _chave("historico", ticker, intervalo)
    # sessão 22 (revisão ECC): no diário, o mesmo cuidado de `diario` — gravado com o pregão aberto vence no fechamento
    horas = validade_diario(ticker, cache.idade_horas(chave)) if intervalo == "1d" else 24
    fresco = cache.ler(chave, horas)
    if fresco is not None:
        return fresco
    velho = cache.ler(chave)
    if velho is not None and len(velho) > 10:
        try:
            inicio = velho.index[-1] - pd.Timedelta(days={"1d": 10, "1wk": 35, "1mo": 100}[intervalo])
            junto = emendar_historico(velho, baixar(start=inicio.strftime("%Y-%m-%d")))
            if junto is not None:
                cache.gravar(chave, junto)
                return junto
        except Exception:  # noqa: BLE001 — qualquer problema no pedaço novo: baixa tudo
            pass
    df = baixar()
    if df is not None and len(df):
        cache.gravar(chave, df)
    return df


def emendar_historico(velho: pd.DataFrame, novo: pd.DataFrame, tolerancia: float = 1e-4) -> pd.DataFrame | None:
    """Emenda barras novas ao histórico guardado; None se as barras FECHADAS em comum não batem (o passado foi
    reajustado) ou se não há sobreposição suficiente para conferir."""
    if novo is None or novo.empty:
        return None
    comum = velho.index.intersection(novo.index)
    if len(comum) < 3:
        return None
    fechadas = comum[1:-1]
    if ((novo.loc[fechadas, "close"] / velho.loc[fechadas, "close"] - 1).abs() > tolerancia).any():
        return None
    junto = pd.concat([velho.loc[velho.index < novo.index[0]], novo]).sort_index()
    return junto[~junto.index.duplicated(keep="last")]


# barras do gráfico por período: (intervalo do Yahoo, janela) — 5a/10a semanais
BARRAS_GRAFICO = {
    "1d": ("5m", None), "1s": ("15m", None), "1m": ("60m", None),
    "6m": ("1d", "6mo"), "1a": ("1d", "1y"), "5a": ("1wk", "5y"), "10a": ("1wk", "10y"),
}


def barras(ticker: str, periodo: str) -> pd.DataFrame:
    """OHLCV para o gráfico. Intraday no fuso da bolsa; diário/semanal sem fuso."""
    intervalo, janela = BARRAS_GRAFICO[periodo]
    if intervalo in ("5m", "15m", "60m"):
        df = intraday(ticker, intervalo)
        if df.empty:
            return df
        dias = pd.Series(df.index.date, index=df.index)
        ultimos = {"5m": 1, "15m": 5, "60m": 22}[intervalo]
        manter = sorted(dias.unique())[-ultimos:]
        return df[dias.isin(manter).to_numpy()]

    if cambio.eh_par(ticker):                                 # o mesmo histórico corrigido do gráfico completo, cortado na janela
        df = historico_grafico(ticker, intervalo)
        n, unidade = int(janela[:-2] if janela.endswith("mo") else janela[:-1]), "months" if janela.endswith("mo") else "years"
        return df[df.index >= df.index[-1] - pd.DateOffset(**{unidade: n})] if len(df) else df

    def baixar():
        df = _padronizar(yf.Ticker(ticker).history(period=janela, interval=intervalo, auto_adjust=True), ticker)
        df.index = pd.DatetimeIndex(df.index.tz_localize(None).normalize(), name="data")
        return df[~df.index.duplicated(keep="last")]

    return cache.memo(f"barras_{ticker}_{periodo}", 4 if intervalo == "1d" else 24, baixar)


def info(ticker: str) -> dict:
    def baixar():
        t = yf.Ticker(ticker)
        dados = {"ticker": ticker, "nome": ticker, "moeda": "", "setor": ""}
        try:
            i = t.info or {}
            dados.update(
                nome=i.get("longName") or i.get("shortName") or ticker,
                nome_curto=i.get("shortName") or "",
                moeda=i.get("currency") or "",
                setor=i.get("sector") or "",
                industria=i.get("industry") or "",
            )
        except Exception:
            try:
                dados["moeda"] = t.fast_info.get("currency", "")
            except Exception:
                pass
        return dados

    return cache.memo(f"info_{ticker}", 24 * 7, baixar)
