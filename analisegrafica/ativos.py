"""Modelo de domínio de um ATIVO: o que é (ação, ETF, cripto), contra o que se
compara e como o tempo dele é contado.

Escopo: ações/ETFs dos EUA + cripto (decisão de 15/11/2026); desde a sessão 29 (01/12/2026), a B3 — ações, FIIs,
ETFs e BDRs pelos tickers ".SA" do Yahoo, com fuso de São Paulo, Ibovespa como referência e preço em R$; desde a sessão 30
(02/12/2026), as MOEDAS (câmbio, "USDBRL=X"): 24 h nos dias úteis, dia contado em UTC, índice do dólar como referência,
preço na moeda de cotação (a segunda do par) e sem volume na fonte.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

# moedas aceitas só pelo símbolo ("BTC" -> "BTC-USD")
CRIPTO_CONHECIDAS = {
    "BTC", "ETH", "SOL", "XRP", "BNB", "ADA", "DOGE", "LTC", "LINK", "AVAX", "DOT", "BCH", "TRX", "TON",
    "SHIB", "XLM", "ATOM", "NEAR", "UNI", "APT", "ARB", "OP", "SUI", "POL", "HBAR", "ETC", "FIL",
}

# ETFs à vista: a porta de entrada do capital institucional em cripto
# (não existe 13F "por moeda"; ver analise/capital.py)
ETFS_CRIPTO = {
    "BTC-USD": ["IBIT", "FBTC", "ARKB", "BITB", "GBTC"],
    "ETH-USD": ["ETHA", "FETH", "ETHE"],
}

UNIVERSO_CRIPTO = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "BNB-USD", "ADA-USD", "DOGE-USD", "LTC-USD",
                   "LINK-USD", "AVAX-USD", "DOT-USD", "BCH-USD"]

# os sete períodos pedidos pelo usuário, do maior para o menor
PERIODOS = ["10a", "5a", "1a", "6m", "1m", "1s", "1d"]
_DESLOCAMENTO = {
    "10a": pd.DateOffset(years=10), "5a": pd.DateOffset(years=5), "1a": pd.DateOffset(years=1),
    "6m": pd.DateOffset(months=6), "1m": pd.DateOffset(months=1), "1s": pd.DateOffset(days=7),
    "1d": pd.DateOffset(days=0),
}
ROTULO_PERIODO = {"10a": "10 anos", "5a": "5 anos", "1a": "1 ano", "6m": "6 meses", "1m": "1 mês",
                  "1s": "1 semana", "1d": "1 dia"}


def validar_periodo(p: str) -> str:
    if p not in _DESLOCAMENTO:
        raise ValueError(f"período inválido: {p!r} (use {', '.join(PERIODOS)})")
    return p


def inicio_do_periodo(fim: pd.Timestamp, periodo: str) -> pd.Timestamp:
    """Primeira data INCLUÍDA no período que termina em `fim` (inclusive)."""
    validar_periodo(periodo)
    if periodo == "1d":
        return fim.normalize()
    return (fim - _DESLOCAMENTO[periodo]).normalize() + pd.Timedelta(days=1)


@dataclass(frozen=True)
class Ativo:
    ticker: str
    classe: str  # "acao" | "etf" | "cripto" | "indice"

    @property
    def eh_cripto(self) -> bool:
        return self.classe == "cripto"

    @property
    def eh_b3(self) -> bool:
        """Ação, FII, ETF ou BDR da B3 (sessão 29)."""
        return eh_b3(self.ticker)

    @property
    def eh_cambio(self) -> bool:
        """Par de moedas (sessão 30)."""
        return self.classe == "cambio" or eh_cambio(self.ticker)

    @property
    def sem_volume(self) -> bool:
        """A fonte não tem volume (câmbio e o índice do dólar): fluxo, liquidez e regiões não se aplicam."""
        return sem_volume(self.ticker)

    @property
    def fuso(self) -> str:
        """Fuso da bolsa: São Paulo (B3), Nova York (EUA); cripto conta o dia em UTC."""
        return fuso_da_bolsa(self.ticker, self.eh_cripto or self.eh_cambio)

    @property
    def fechamento(self) -> tuple[int, int]:
        """(hora, minuto) local a partir do qual o candle do dia está fechado, com folga de 10 min: 16h10 em Nova York;
        18h10 na B3 (o pregão vai até 17h no horário de verão dos EUA e até 18h fora dele — a folga cobre os dois)."""
        return (18, 10) if self.eh_b3 else (16, 10)

    @property
    def moeda(self) -> str:
        return moeda_cotacao(self.ticker)

    @property
    def dias_ano(self) -> int:
        """Pregões por ano: cripto negocia todos os dias; câmbio, todos os dias úteis (~260)."""
        return 365 if self.eh_cripto else 260 if self.eh_cambio else 252

    @property
    def benchmark(self) -> str:
        """Referência para beta/correlação. Altcoins contra o BTC; o BTC e as
        ações contra o S&P 500 (SPY)."""
        if self.eh_cripto and self.ticker != "BTC-USD":
            return "BTC-USD"
        if self.eh_cambio:   # sessão 30: o câmbio contra a força do dólar no mundo
            return INDICE_DOLAR
        return "^BVSP" if self.eh_b3 else "SPY"

    @property
    def universo(self) -> str:
        """Qual universo calibra a estatística (padrões gráficos etc.)."""
        return "cripto" if self.eh_cripto else "acoes"

    @property
    def tem_opcoes_listadas(self) -> bool:
        """Opções com cadeia no Yahoo: só nos EUA (o Yahoo não tem as opções da B3)."""
        return self.classe in ("acao", "etf") and not self.eh_b3

    @property
    def etfs_institucionais(self) -> list[str]:
        return ETFS_CRIPTO.get(self.ticker, [])


def eh_b3(ticker: str) -> bool:
    return (ticker or "").upper().endswith(".SA")


INDICE_DOLAR = "DX-Y.NYB"   # índice do dólar (DXY) no Yahoo: o dólar contra uma cesta de moedas
SIMBOLOS = {"BRL": "R$", "USD": "US$", "EUR": "€", "GBP": "£", "JPY": "¥", "CHF": "CHF", "CAD": "C$", "AUD": "A$",
            "CNY": "CN¥", "MXN": "MX$", "ARS": "AR$"}
_PAR = re.compile(r"^([A-Z]{3})?([A-Z]{3})=X$")          # "USDBRL=X"; "BRL=X" (forma curta do Yahoo) = USD/BRL
_MIUDAS = {"JPY", "ARS", "CLP", "COP", "KRW", "INR"}   # uma unidade vale centavos de real/dólar
MOEDAS_ISO = set(SIMBOLOS) | _MIUDAS | {"NZD", "HKD", "SEK", "NOK", "ZAR"}


def eh_cambio(ticker: str) -> bool:
    return (ticker or "").upper().endswith("=X")


def sem_volume(ticker: str) -> bool:
    """O Yahoo manda volume 0 em toda barra do câmbio ("=X") e do índice do dólar."""
    t = (ticker or "").upper()
    return t.endswith("=X") or t == INDICE_DOLAR


def par(ticker: str) -> tuple[str, str] | None:
    """("USD", "BRL") de "USDBRL=X" ou de "BRL=X"; None se não é câmbio."""
    m = _PAR.match((ticker or "").upper())
    return (m.group(1) or "USD", m.group(2)) if m else None


def moeda_cotacao(ticker: str) -> str:
    """Símbolo da moeda em que o PREÇO do ativo está: R$ na B3, US$ nos EUA e em cripto, a segunda moeda do par no
    câmbio (USD/BRL em R$, EUR/USD em US$, USD/JPY em ¥); índice ("^…", DXY) = "" (pontos)."""
    t = (ticker or "").upper()
    p = par(t)
    if p:
        return SIMBOLOS.get(p[1], p[1])
    if t.startswith("^") or t == INDICE_DOLAR:
        return ""
    return "R$" if eh_b3(t) else "US$"


def casas_preco(ticker: str, valor: float | None = None) -> int:
    """Casas decimais para mostrar um preço: câmbio 4 (3 se cotado em iene; 6 se a moeda-base vale centavos, como
    iene/real e peso/real); o resto 2 (6 abaixo de 1, para cripto barata)."""
    p = par(ticker)
    if p:
        return 3 if p[1] == "JPY" else 6 if p[0] in _MIUDAS else 4
    return 2 if valor is None or abs(valor) >= 1 else 6


def fuso_da_bolsa(ticker: str, cripto: bool | None = None) -> str:
    """O relógio em que o dia do ativo é contado (data de dividendo, balanço, candle diário). Cripto e câmbio: UTC."""
    t = (ticker or "").upper()
    if cripto if cripto is not None else (t.endswith("-USD") or t.endswith("=X")):
        return "UTC"
    return "America/Sao_Paulo" if eh_b3(t) else "America/New_York"


_VALIDO = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$")


def normalizar(texto: str) -> str:
    """'btc' -> 'BTC-USD', ' nvda ' -> 'NVDA', 'brk.b' -> 'BRK-B'."""
    t = (texto or "").strip().upper()
    if t in CRIPTO_CONHECIDAS:
        return f"{t}-USD"
    if re.fullmatch(r"[A-Z]{1,4}\.[A-Z]", t):  # classe de ação no padrão do Yahoo
        t = t.replace(".", "-")
    if re.fullmatch(r"[A-Z]{6}", t) and t[:3] in MOEDAS_ISO and t[3:] in MOEDAS_ISO:   # "usdbrl" → "USDBRL=X" (sessão 30)
        t += "=X"
    if not _VALIDO.match(t):
        raise ValueError(f"ticker inválido: {texto!r}")
    return t


_CLASSE_YAHOO = {"CRYPTOCURRENCY": "cripto", "ETF": "etf", "INDEX": "indice", "EQUITY": "acao", "MUTUALFUND": "etf",
                 "CURRENCY": "cambio"}


def classificar(ticker: str, tipo_yahoo: str | None = None) -> Ativo:
    """Classe pelo quoteType do Yahoo; sem ele, pela forma do símbolo."""
    t = normalizar(ticker)
    if tipo_yahoo and tipo_yahoo.upper() in _CLASSE_YAHOO:
        return Ativo(t, _CLASSE_YAHOO[tipo_yahoo.upper()])
    if t.endswith("-USD") and t[:-4] in CRIPTO_CONHECIDAS | {x[:-4] for x in UNIVERSO_CRIPTO}:
        return Ativo(t, "cripto")
    if t.startswith("^") or t == INDICE_DOLAR:
        return Ativo(t, "indice")
    if eh_cambio(t):
        return Ativo(t, "cambio")
    return Ativo(t, "acao")
