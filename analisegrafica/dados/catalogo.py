"""Tipos de ativo da barra do topo — ações, criptos, REITs, ETFs e renda fixa (EUA e cripto) e, desde a sessão 29,
"Brasil (B3)": ações, FIIs, ETFs e BDRs da B3 (tickers ".SA" do Yahoo, preço em R$).

- Os MAIORES de cada tipo: ações e REITs pelo valor de mercado do screener da Nasdaq (o mesmo da aba
  Valor de mercado; REIT = indústria "Real Estate Investment Trusts"); criptos, ETFs e renda fixa por
  listas fixas dos maiores (valor de mercado / patrimônio), revisadas à mão — a data está em REVISADO.
- Cotações em lote (1 chamada ao Yahoo para a lista inteira).
- Busca do Yahoo filtrada pelo tipo escolhido: com "Ações" marcado, só aparecem ações; e assim por diante.
  Renda fixa = ETFs de títulos (Tesouro, crédito, municipais, TIPS); taxas de juros puras (^TNX…) não
  entram porque não têm volume e o app analisa negociação.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import yfinance as yf

from .. import cache
from . import cambio, precos, valor_mercado

TIPOS = {"acoes": "Ações", "criptos": "Criptos", "reits": "REITs", "etfs": "ETFs", "renda_fixa": "Renda fixa",
         "b3": "Brasil (B3)", "moedas": "Moedas"}
# sessão 30: câmbio — primeiro o real contra as moedas mais usadas, depois os pares mais negociados do mundo e o índice
# do dólar. O preço de cada par está na SEGUNDA moeda (USD/BRL em reais). CNY/BRL ficou fora: o Yahoo tem buracos.
REVISADO_MOEDAS = "2026-12"
MOEDAS = [
    ("USDBRL=X", "Dólar americano / Real"), ("EURBRL=X", "Euro / Real"), ("GBPBRL=X", "Libra esterlina / Real"),
    ("CHFBRL=X", "Franco suíço / Real"), ("CADBRL=X", "Dólar canadense / Real"), ("JPYBRL=X", "Iene / Real"),
    ("ARSBRL=X", "Peso argentino / Real"), ("EURUSD=X", "Euro / Dólar"), ("GBPUSD=X", "Libra / Dólar"),
    ("USDJPY=X", "Dólar / Iene"), ("USDCHF=X", "Dólar / Franco suíço"), ("AUDUSD=X", "Dólar australiano / Dólar"),
    ("USDCAD=X", "Dólar / Dólar canadense"), ("USDCNY=X", "Dólar / Yuan"), ("USDMXN=X", "Dólar / Peso mexicano"),
    ("DX-Y.NYB", "Índice do dólar (DXY)"),
]
# sessão 29: os mais negociados da B3 por grupo (lista fixa revisada à mão, como as de cripto e ETF; ordem = grupo)
REVISADO_B3 = "2026-12"
B3 = [
    ("PETR4.SA", "Petrobras PN", "ação"), ("VALE3.SA", "Vale ON", "ação"), ("ITUB4.SA", "Itaú Unibanco PN", "ação"),
    ("BBDC4.SA", "Bradesco PN", "ação"), ("BBAS3.SA", "Banco do Brasil ON", "ação"), ("ABEV3.SA", "Ambev ON", "ação"),
    ("WEGE3.SA", "WEG ON", "ação"), ("B3SA3.SA", "B3 ON", "ação"), ("ITSA4.SA", "Itaúsa PN", "ação"),
    ("SUZB3.SA", "Suzano ON", "ação"), ("PRIO3.SA", "PRIO ON", "ação"), ("RENT3.SA", "Localiza ON", "ação"),
    ("BOVA11.SA", "iShares Ibovespa (ETF)", "ETF"), ("IVVB11.SA", "iShares S&P 500 em reais (ETF)", "ETF"),
    ("SMAL11.SA", "iShares Small Cap (ETF)", "ETF"), ("HGLG11.SA", "CSHG Logística (FII)", "FII"),
    ("KNRI11.SA", "Kinea Renda Imobiliária (FII)", "FII"), ("XPML11.SA", "XP Malls (FII)", "FII"),
    ("MXRF11.SA", "Maxi Renda (FII)", "FII"), ("VISC11.SA", "Vinci Shopping Centers (FII)", "FII"),
]
REVISADO = "2026-11"
CRIPTOS = [
    ("BTC-USD", "Bitcoin"), ("ETH-USD", "Ethereum"), ("XRP-USD", "XRP"), ("BNB-USD", "BNB"), ("SOL-USD", "Solana"),
    ("DOGE-USD", "Dogecoin"), ("TRX-USD", "TRON"), ("ADA-USD", "Cardano"), ("LINK-USD", "Chainlink"),
    ("AVAX-USD", "Avalanche"), ("XLM-USD", "Stellar"), ("BCH-USD", "Bitcoin Cash"), ("LTC-USD", "Litecoin"),
    ("HBAR-USD", "Hedera"), ("DOT-USD", "Polkadot"), ("SHIB-USD", "Shiba Inu"), ("FIL-USD", "Filecoin"),
    ("NEAR-USD", "NEAR Protocol"), ("ETC-USD", "Ethereum Classic"), ("ATOM-USD", "Cosmos"),
]
ETFS = [
    ("VOO", "Vanguard S&P 500"), ("IVV", "iShares Core S&P 500"), ("SPY", "SPDR S&P 500"), ("VTI", "Vanguard Total Stock Market"),
    ("QQQ", "Invesco QQQ (Nasdaq 100)"), ("VUG", "Vanguard Growth"), ("VEA", "Vanguard FTSE Developed Markets"),
    ("IEFA", "iShares Core MSCI EAFE"), ("VTV", "Vanguard Value"), ("GLD", "SPDR Gold Shares"), ("IEMG", "iShares Core MSCI Emerging"),
    ("VXUS", "Vanguard Total International"), ("IWM", "iShares Russell 2000"), ("VGT", "Vanguard Information Technology"),
    ("IJH", "iShares Core S&P Mid-Cap"), ("VWO", "Vanguard FTSE Emerging Markets"), ("SCHD", "Schwab US Dividend Equity"),
    ("VIG", "Vanguard Dividend Appreciation"), ("XLK", "Technology Select Sector SPDR"), ("RSP", "Invesco S&P 500 Equal Weight"),
]
RENDA_FIXA = [
    ("BND", "Vanguard Total Bond Market"), ("AGG", "iShares Core US Aggregate Bond"), ("BNDX", "Vanguard Total International Bond"),
    ("VCIT", "Vanguard Intermediate-Term Corporate Bond"), ("SGOV", "iShares 0-3 Month Treasury Bond"),
    ("VCSH", "Vanguard Short-Term Corporate Bond"), ("IEF", "iShares 7-10 Year Treasury Bond"),
    ("TLT", "iShares 20+ Year Treasury Bond"), ("BIL", "SPDR Bloomberg 1-3 Month T-Bill"), ("LQD", "iShares iBoxx Investment Grade Corporate"),
    ("SHY", "iShares 1-3 Year Treasury Bond"), ("MUB", "iShares National Muni Bond"), ("JPST", "JPMorgan Ultra-Short Income"),
    ("TIP", "iShares TIPS Bond"), ("GOVT", "iShares US Treasury Bond"), ("VGIT", "Vanguard Intermediate-Term Treasury"),
    ("BSV", "Vanguard Short-Term Bond"), ("HYG", "iShares iBoxx High Yield Corporate"), ("USHY", "iShares Broad USD High Yield"),
    ("MBB", "iShares MBS"),
]
BOLSAS_EUA = {"NMS", "NGM", "NCM", "NYQ", "ASE", "PCX", "BTS", "NAS", "NYS"}
BOLSAS_B3 = {"SAO"}
_FII = re.compile(r"\b(fii|fdo|fundo|imobili|receb|real estate)", re.I)


def subtipo_b3(ticker: str, tipo_yahoo: str = "", nome: str = "") -> str:
    """ação, FII, ETF ou BDR pelo código: BDR termina em 32–35/39; final 11 é unit, FII ou ETF (o Yahoo diz ETF; o
    nome diz FII). Só para mostrar — nada de cálculo depende disto."""
    base = ticker.upper().removesuffix(".SA")
    if tipo_yahoo.upper() == "ETF":
        return "ETF"
    if re.search(r"(3[2-5]|39)$", base):
        return "BDR"
    if base.endswith("11") and _FII.search(nome or ""):
        return "FII"
    return "ação"
_RENDA_FIXA = re.compile(r"\b(bond|treasury|t-?bill|fixed income|aggregate|corporate|municipal|muni|tips|floating rate|"
                         r"mortgage|mbs|high yield|investment grade)\b", re.I)
_REIT = "Real Estate Investment Trust"


def _nome_limpo(nome: str) -> str:
    """'Welltower Inc. Common Stock' -> 'Welltower Inc.' (mantém a grafia; a chave em minúsculas é só para agrupar)."""
    return valor_mercado._CLASSE.sub("", nome or "").strip() or nome


def validar_tipo(tipo: str) -> str:
    if tipo not in TIPOS:
        raise ValueError(f"tipo inválido: {tipo!r} (use {', '.join(TIPOS)})")
    return tipo


# ------------------------------------------------------------------ os maiores de cada tipo
def maiores(tipo: str, n: int = 20) -> list[dict]:
    validar_tipo(tipo)
    if tipo in ("acoes", "reits"):
        df = valor_mercado.lista(100_000)  # a lista inteira: entre as 500 maiores há menos de 20 REITs
        reit = df["industria"].str.contains(_REIT, case=False, na=False)
        df = df[reit] if tipo == "reits" else df[~reit]
        df = df.sort_values("valor_mercado", ascending=False).drop_duplicates("empresa").head(n)
        return [{"ticker": r.ticker, "nome": _nome_limpo(r.nome), "valor_mercado": float(r.valor_mercado)} for r in df.itertuples()]
    if tipo == "b3":
        return [{"ticker": t, "nome": nome, "subtipo": sub} for t, nome, sub in B3[:n]]
    lista = {"criptos": CRIPTOS, "etfs": ETFS, "renda_fixa": RENDA_FIXA, "moedas": MOEDAS}[tipo]
    return [{"ticker": t, "nome": nome} for t, nome in lista[:n]]


# ------------------------------------------------------------------ cotações em lote
def _variacao(c: pd.Series, dias: int) -> float | None:
    base = c[c.index <= c.index[-1] - pd.Timedelta(days=dias)]
    return float(c.iloc[-1] / base.iloc[-1] - 1) if len(base) and base.iloc[-1] > 0 else None


def resumo_fechamentos(c: pd.Series) -> dict | None:
    c = c.dropna()
    c = c[c > 0]
    if len(c) < 2:
        return None
    return {"preco": float(c.iloc[-1]), "dia": float(c.iloc[-1] / c.iloc[-2] - 1), "semana": _variacao(c, 7),
            "mes": _variacao(c, 30),
            "ano": _variacao(c, 365), "data": c.index[-1].strftime("%Y-%m-%d"),
            "serie": [round(float(x), 6) for x in c.iloc[-60:]]}


VALIDADE_COTACAO_H = 0.25


def _chave_cotacao(t: str) -> str:
    return f"cotacao_{'v3' if cambio.eh_par(t) else 'v2'}_{t}"


def _baixar_cotacoes(tickers: list[str]) -> dict[str, dict]:
    df = yf.download(tickers, period="2y", interval="1d", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    out = {}
    if df is None or df.empty:
        return out
    agora = cambio.ultimos([t for t in tickers if cambio.eh_par(t)])
    for t in tickers:
        try:
            d = df[t] if isinstance(df.columns, pd.MultiIndex) else df
            c = d["Close"]
        except KeyError:
            continue
        idx = pd.DatetimeIndex(c.index)
        idx = idx.tz_localize(None) if idx.tz is not None else idx
        if cambio.eh_par(t):                                  # o fechamento do dia certo, e o preço de agora na última barra (sessão 54)
            d = d.rename(columns=str.lower)[cambio.PRECOS].set_axis(idx.normalize()).dropna()
            c = cambio.corrigir(d[~d.index.duplicated(keep="last")], agora.get(t))["close"]
        else:
            c = c.set_axis(idx)
        r = resumo_fechamentos(c)
        if r:
            out[t] = r
    return out


def cotacoes(tickers: list[str]) -> dict[str, dict]:
    """Preço, variações (dia, semana, mês, ano) e mini série de cada ativo — guardados POR ATIVO (revisão ECC 4.3,
    sessão 24). Antes a chave era o CONJUNTO de tickers: pôr ou tirar um ativo da carteira baixava todos de novo, e
    duas carteiras com o mesmo ativo baixavam duas vezes. Agora só o que falta vai num lote, pela trava dos lotes do
    Yahoo (lotes simultâneos fazem o Yahoo recusar parte). Quem não veio não é guardado (tenta de novo no próximo)."""
    tickers = sorted({t.upper() for t in tickers})
    out: dict[str, dict] = {}

    def do_cache(lista):
        faltam = []
        for t in lista:
            r = cache.ler(_chave_cotacao(t), VALIDADE_COTACAO_H)
            if r:
                out[t] = r
            else:
                faltam.append(t)
        return faltam

    faltam = do_cache(tickers)
    if faltam:
        with valor_mercado._TRAVA_LOTE:
            faltam = do_cache(faltam)        # outro pedido pode ter baixado enquanto este esperava a trava
            if faltam:
                for t, r in _baixar_cotacoes(faltam).items():
                    cache.gravar(_chave_cotacao(t), r)
                    out[t] = r
    return out


# ------------------------------------------------------------------ busca filtrada pelo tipo
def classe_da_busca(q: dict) -> str | None:
    """Em qual dos 5 tipos cai um resultado da busca do Yahoo (None = fora do escopo do app)."""
    tipo, sym = q.get("quoteType"), (q.get("symbol") or "").upper()
    nome = q.get("longname") or q.get("shortname") or ""
    if tipo == "CRYPTOCURRENCY":
        return "criptos" if sym.endswith("-USD") else None
    if tipo == "CURRENCY":   # sessão 30: câmbio ("USDBRL=X")
        return "moedas" if sym.endswith("=X") else None
    if q.get("exchange") in BOLSAS_B3 and sym.endswith(".SA") and tipo in ("EQUITY", "ETF", "MUTUALFUND"):
        return "b3"
    if q.get("exchange") not in BOLSAS_EUA or "." in sym:  # bolsas dos EUA (outras bolsas fora)
        return None
    if tipo == "ETF":
        return "renda_fixa" if _RENDA_FIXA.search(nome) else "etfs"
    if tipo == "EQUITY":
        return "reits" if "REIT" in (q.get("industry") or "").upper() else "acoes"
    return None


def tipo_do_perfil(ticker: str, perf: dict) -> str:
    """Tipo de um ativo já aberto (perfil do Yahoo: quoteType, nome, indústria)."""
    q = (perf.get("tipo") or "").upper()
    if q == "CRYPTOCURRENCY" or ticker.upper().endswith("-USD"):
        return "criptos"
    if ticker.upper().endswith(".SA"):
        return "b3"
    if q == "CURRENCY" or ticker.upper().endswith("=X") or ticker.upper() == "DX-Y.NYB":
        return "moedas"
    if q in ("ETF", "MUTUALFUND"):
        return "renda_fixa" if _RENDA_FIXA.search(perf.get("nome") or "") else "etfs"
    return "reits" if "REIT" in (perf.get("industria") or "").upper() else "acoes"


def buscar(texto: str, tipo: str | None = None, n: int = 8) -> list[dict]:
    texto = re.sub(r"\s+", " ", (texto or "").strip())[:40]
    if tipo:
        validar_tipo(tipo)
    if not texto:
        return []

    def baixar():
        campos = ("symbol", "shortname", "longname", "quoteType", "exchange", "exchDisp", "industry")
        return [{k: x.get(k) for k in campos} for x in yf.Search(texto, max_results=20, news_count=0).quotes]

    chave = re.sub(r"[^A-Za-z0-9]+", "_", texto.lower())[:40]
    out = []
    for x in cache.memo(f"busca_{chave}", 24, baixar) or []:
        classe = classe_da_busca(x)
        if classe is None or (tipo and classe != tipo):
            continue
        nome = x.get("longname") or x.get("shortname") or x["symbol"]
        item = {"ticker": x["symbol"], "nome": nome, "tipo": classe, "bolsa": x.get("exchDisp") or x.get("exchange") or ""}
        if classe == "b3":
            item["subtipo"] = subtipo_b3(x["symbol"], x.get("quoteType") or "", nome)
        out.append(item)
    return out[:n]


def filtrar_local(itens: list[dict], texto: str) -> list[dict]:
    t = (texto or "").strip().upper()
    return [i for i in itens if t and (i["ticker"].upper().startswith(t) or t in i["nome"].upper())] if t else []


# ------------------------------------------------------------------ Valor de mercado por tipo (Mercado → Valor de mercado)
# Grupos do mapa (o "setor" de cada tipo). Listas fixas revisadas à mão em REVISADO; o subtipo de REIT vem do Yahoo.
GRUPO_CRIPTO = {
    "BTC-USD": "Bitcoin",
    **dict.fromkeys(["ETH-USD", "SOL-USD", "BNB-USD", "TRX-USD", "ADA-USD", "AVAX-USD", "DOT-USD", "NEAR-USD",
                     "ETC-USD", "ATOM-USD", "HBAR-USD"], "Contratos inteligentes"),
    **dict.fromkeys(["XRP-USD", "XLM-USD", "LTC-USD", "BCH-USD"], "Pagamentos"),
    **dict.fromkeys(["DOGE-USD", "SHIB-USD"], "Memecoins"),
    **dict.fromkeys(["LINK-USD", "FIL-USD"], "Infraestrutura"),
}
GRUPO_ETF = {
    **dict.fromkeys(["VOO", "IVV", "SPY", "VTI", "RSP", "IWM", "IJH"], "Ações EUA: índice amplo"),
    **dict.fromkeys(["VUG", "VTV", "SCHD", "VIG"], "Ações EUA: estilo e dividendos"),
    **dict.fromkeys(["QQQ", "VGT", "XLK"], "Ações EUA: Nasdaq e tecnologia"),
    **dict.fromkeys(["VEA", "IEFA", "IEMG", "VXUS", "VWO"], "Internacional"),
    "GLD": "Ouro",
}
GRUPO_RENDA_FIXA = {
    **dict.fromkeys(["SGOV", "BIL", "JPST"], "Caixa (até 1 ano)"),
    **dict.fromkeys(["SHY", "IEF", "VGIT", "GOVT"], "Tesouro curto e médio"),
    "TLT": "Tesouro longo",
    **dict.fromkeys(["BND", "AGG", "BSV", "BNDX"], "Agregado (vários tipos)"),
    **dict.fromkeys(["VCIT", "VCSH", "LQD"], "Crédito grau de investimento"),
    **dict.fromkeys(["HYG", "USHY"], "High yield"),
    "TIP": "Inflação (TIPS)", "MUB": "Municipais", "MBB": "Hipotecas (MBS)",
}
SUBTIPO_REIT = {
    "REIT - Industrial": "Industrial (galpões)", "REIT - Specialty": "Especiais (torres, data centers…)",
    "REIT - Healthcare Facilities": "Saúde", "REIT - Residential": "Residencial", "REIT - Retail": "Varejo",
    "REIT - Office": "Escritórios", "REIT - Mortgage": "Hipotecas (mREITs)", "REIT - Diversified": "Diversificados",
    "REIT - Hotel & Motel": "Hotéis",
}
N_VALOR = {"acoes": 500, "reits": 60, "criptos": 20, "etfs": 20, "renda_fixa": 20}
MAX_OUTROS_PRECO = 500   # dos "Outros", quantos ganham preço do Yahoo para todos os períodos (um lote a mais)
MIN_PATRIMONIO = 1e8     # ETFs: universo = patrimônio acima de US$ 100 milhões
COLUNAS_VALOR = ["ticker", "nome", "setor", "industria", "pais", "valor_mercado"]
COLUNAS_OUTROS = COLUNAS_VALOR + ["var_1d", "var_1a", "data_1d"]  # data_1d: pregão a que o screener se refere

# grupo do mapa para os maiores que não estão nas listas fixas (categoria Morningstar que o Yahoo informa)
CATEGORIA_ETF = {
    "Large Blend": "Ações EUA: índice amplo", "Mid-Cap Blend": "Ações EUA: índice amplo",
    "Small Blend": "Ações EUA: índice amplo", "Large Growth": "Ações EUA: estilo e dividendos",
    "Large Value": "Ações EUA: estilo e dividendos", "Technology": "Ações EUA: Nasdaq e tecnologia",
    "Foreign Large Blend": "Internacional", "Diversified Emerging Mkts": "Internacional",
    "Commodities Focused": "Ouro", "Digital Assets": "Cripto (ETFs de bitcoin e ether)",
}
CATEGORIA_RENDA_FIXA = {
    "Ultrashort Bond": "Caixa (até 1 ano)", "Short Government": "Tesouro curto e médio",
    "Intermediate Government": "Tesouro curto e médio", "Long Government": "Tesouro longo",
    "Intermediate Core Bond": "Agregado (vários tipos)", "Intermediate Core-Plus Bond": "Agregado (vários tipos)",
    "Short-Term Bond": "Agregado (vários tipos)", "Global Bond-USD Hedged": "Agregado (vários tipos)",
    "Corporate Bond": "Crédito grau de investimento", "High Yield Bond": "High yield",
    "Inflation-Protected Bond": "Inflação (TIPS)", "Muni National Interm": "Municipais", "Muni National Short": "Municipais",
    "Bank Loan": "Empréstimos e CLOs",
}
# ETF de renda fixa pelo NOME (o filtro de categorias do próprio Yahoo deixa o Tesouro de fora)
_RF_NOME = re.compile(r"\b(bonds?|treasury|treasuries|t-?bills?|fixed income|aggregate|corporate|municipal|muni|tips|"
                      r"floating rate|mortgage|mbs|high yield|investment grade|ultra-?short|government|credit|duration|"
                      r"loans?|clo|securitized|maturity)\b", re.I)
# moedas que só representam outra (stablecoins, "embrulhadas", de staking): contariam o mesmo dinheiro duas vezes
_ESTAVEL = re.compile(r"USD|DAI|GHO|FRAX|EUR|STABLE", re.I)   # sessão 23: "United Stables" (U) passava
_EMBRULHADA_NOME = re.compile(r"\b(wrapped|staked|restaked|bridged|liquid staking)\b", re.I)
_EMBRULHADAS = {"STETH", "WSTETH", "WBTC", "WETH", "WEETH", "CBBTC", "RETH", "METH", "CBETH", "EZETH", "RSETH", "LBTC",
                "SOLVBTC", "JITOSOL", "MSOL", "BNSOL", "JUPSOL", "STSOL", "OSETH", "SWETH", "ETHX", "SFRXETH", "TBTC", "BTCB"}


def _seguro(func, ticker):
    try:
        return func(ticker)
    except Exception:  # noqa: BLE001 — um ativo sem dado não derruba o mapa inteiro
        return None


def _subtipo_reit(perf: dict | None) -> str:
    ind = (perf or {}).get("industria") or ""
    return SUBTIPO_REIT.get(ind) or (ind.removeprefix("REIT - ") if ind.startswith("REIT - ") else "Subtipo não informado")


def _pct(x) -> float:
    """% do Yahoo (−1,25 = −1,25%) → fração; ausente → NaN."""
    return float(x) / 100 if isinstance(x, (int, float)) else float("nan")


def eh_renda_fixa(ticker: str, nome: str) -> bool:
    return ticker in GRUPO_RENDA_FIXA or bool(_RF_NOME.search(nome or ""))


# sessão 23: stablecoins "que rendem" (o preço sobe devagar acima de US$ 1: syrupUSDC 1,20) e derivados de BTC/ETH/SOL
# com nome próprio (uniBTC, "Aave Ethereum WETH", Treehouse ETH) passavam pelo filtro e contavam o mesmo dinheiro 2 vezes
_ESTAVEL_CONHECIDA = re.compile(r"USDC|USDT|USDE|USDS|PYUSD|FDUSD|TUSD|RLUSD|USD0|USD1|DAI|FRAX|GHO", re.I)
_DERIVADA = {"BTC": re.compile(r"BTC|Bitcoin", re.I), "ETH": re.compile(r"ETH|Ether", re.I), "SOL": re.compile(r"SOL|Solana", re.I)}


def representa_outra(base: str, nome: str, preco, referencias: dict[str, float] | None = None) -> bool:
    """Stablecoin (preço ~US$ 1 e nome/código de dólar; ou dólar conhecido que rende, até US$ 1,60), token que só
    embrulha outra moeda, ou derivado de BTC/ETH/SOL: nome/código com a moeda e preço a ±25% dela (`referencias` =
    preço de hoje de BTC, ETH, SOL)."""
    base_u = base.upper()
    if base_u in _EMBRULHADAS or _EMBRULHADA_NOME.search(nome or ""):
        return True
    if not isinstance(preco, (int, float)) or preco <= 0:
        return False
    if 0.97 <= preco <= 1.03 and bool(_ESTAVEL.search(base) or _ESTAVEL.search(nome or "")):
        return True
    if 0.9 <= preco <= 1.6 and bool(_ESTAVEL_CONHECIDA.search(base) or _ESTAVEL_CONHECIDA.search(nome or "")):
        return True
    for moeda, padrao in _DERIVADA.items():
        ref = (referencias or {}).get(moeda)
        if base_u != moeda and ref and 0.75 <= preco / ref <= 1.25 and (padrao.search(base) or padrao.search(nome or "")):
            return True
    return False


def _data_ny(epoch) -> str | None:
    """Hora da cotação do Yahoo (segundos) → data do pregão em Nova York."""
    if not isinstance(epoch, (int, float)):
        return None
    return pd.Timestamp(int(epoch), unit="s", tz="UTC").tz_convert("America/New_York").strftime("%Y-%m-%d")


def _universo_cripto() -> list[dict]:
    """As 250 maiores criptos do Yahoo (já em ordem de valor de mercado), cache de 6 h."""
    def baixar():
        r = yf.screen("all_cryptocurrencies_us", count=250)
        return [{"ticker": q["symbol"], "nome": re.sub(r"\s+USD$", "", q.get("shortName") or q.get("longName") or q["symbol"]),
                 "valor": q.get("marketCap"), "preco": q.get("regularMarketPrice"),
                 "var_1d": _pct(q.get("regularMarketChangePercent")), "var_1a": _pct(q.get("fiftyTwoWeekChangePercent"))}
                for q in r.get("quotes", []) if q.get("symbol")]
    return cache.memo("universo_cripto", 6, baixar)


def _universo_etf() -> list[dict]:
    """Todos os ETFs dos EUA com patrimônio acima de MIN_PATRIMONIO, do maior para o menor (Yahoo), cache de 12 h.
    Universo NEUTRO: o filtro "top ETFs" do Yahoo escolhe por nota de desempenho e enviesaria a variação."""
    def baixar():
        Q = yf.ETFQuery
        q = Q("and", [Q("eq", ["region", "us"]), Q("gt", ["fundnetassets", MIN_PATRIMONIO])])
        saida = []
        for inicio in range(0, 4000, 250):
            r = yf.screen(q, sortField="fundnetassets", sortAsc=False, size=250, offset=inicio)
            qs = r.get("quotes", [])
            saida += [{"ticker": x["symbol"], "nome": x.get("longName") or x.get("shortName") or x["symbol"],
                       "valor": x.get("netAssets"), "var_1d": _pct(x.get("regularMarketChangePercent")),
                       "var_1a": _pct(x.get("fiftyTwoWeekChangePercent")), "data_1d": _data_ny(x.get("regularMarketTime"))}
                      for x in qs if x.get("symbol")]
            if len(qs) < 250:
                break
        return saida
    return cache.memo("universo_etf", 12, baixar)


def _grupo_fundo(ticker: str, fixos: dict, categorias: dict) -> tuple[str, str]:
    if ticker in fixos:
        return fixos[ticker], ""
    cat = (_seguro(precos.tamanho, ticker) or {}).get("categoria") or ""
    return categorias.get(cat, "Outras categorias"), cat


def _quadro(linhas: list[dict], colunas: list[str]) -> pd.DataFrame:
    df = pd.DataFrame(linhas, columns=colunas)
    return df[df["valor_mercado"] > 0].reset_index(drop=True) if len(df) else df


def universo_valor(tipo: str) -> dict:
    """O que entra no Valor de mercado de um tipo:
    - `detalhe`: os N maiores (COLUNAS_VALOR; `setor` = GRUPO do mapa), cada um no mapa;
    - `outros`: TODO o resto do universo (COLUNAS_OUTROS), que entra no valor total como o bloco "Outros"
      (pedido do usuário: não excluir); `var_1d`/`var_1a` vêm do screener, quando ele informa;
    - `precificar`: os primeiros MAX_OUTROS_PRECO dos outros, que ganham preço do Yahoo para todos os períodos;
    - `fora`: quem ficou sem tamanho; `universo`: frase que diz de onde veio a lista."""
    validar_tipo(tipo)
    n = N_VALOR[tipo]
    if tipo in ("acoes", "reits"):
        df = valor_mercado.lista(100_000)
        if "var_1d" not in df:
            df = df.assign(var_1d=float("nan"))
        if "data_1d" not in df:
            df = df.assign(data_1d=None)
        reit = df["industria"].str.contains(_REIT, case=False, na=False)
        base = df[reit if tipo == "reits" else ~reit].reset_index(drop=True)
        det = base.head(n).copy()
        if tipo == "reits":
            with ThreadPoolExecutor(4) as ex:  # perfil tem cache de 7 dias: só a 1ª vez é lenta
                perfis = list(ex.map(lambda t: _seguro(precos.perfil, t), det["ticker"]))
            det["setor"] = [_subtipo_reit(p) for p in perfis]
            det["industria"] = [(p or {}).get("industria") or "REIT" for p in perfis]
        out = base.iloc[n:].assign(var_1a=float("nan"))     # nas ações, `setor` da Nasdaq agrupa dentro de "Outros"
        if tipo == "reits":
            out = out.assign(setor="")                       # subtipo só para os maiores (1 consulta por REIT)
        nome = "REITs" if tipo == "reits" else "ações"
        return {"detalhe": det[COLUNAS_VALOR].reset_index(drop=True), "outros": out[COLUNAS_OUTROS].reset_index(drop=True),
                "precificar": out["ticker"].head(MAX_OUTROS_PRECO).tolist(), "fora": [],
                "universo": f"{len(base):,} {nome} listadas nos EUA (screener da Nasdaq)".replace(",", ".")}
    try:
        if tipo == "criptos":
            brutos = _universo_cripto()
            refs = {x["ticker"].removesuffix("-USD"): x.get("preco") for x in brutos if x["ticker"] in ("BTC-USD", "ETH-USD", "SOL-USD")}
            excluidas = [x for x in brutos if representa_outra(x["ticker"].removesuffix("-USD"), x["nome"], x.get("preco"), refs)]
            itens = [x for x in brutos if x not in excluidas and (x.get("valor") or 0) > 0]
            frase = (f"as {len(brutos)} maiores criptomoedas do Yahoo, sem {len(excluidas)} stablecoins e moedas "
                     "“embrulhadas” (representam outra e contariam o mesmo dinheiro duas vezes)")
        else:
            todos = [x for x in _universo_etf() if (x.get("valor") or 0) > 0]
            rf = tipo == "renda_fixa"
            itens = [x for x in todos if eh_renda_fixa(x["ticker"], x["nome"]) == rf]
            frase = (f"{len(itens):,} ETFs {'de renda fixa ' if rf else ''}listados nos EUA com patrimônio acima de "
                     f"US$ 100 milhões (Yahoo){'' if rf else ', sem os de renda fixa'}").replace(",", ".")
    except Exception:  # noqa: BLE001 — screener fora: cai para a lista fixa revisada à mão, sem "Outros"
        return _universo_fixo(tipo)
    if not itens:
        return _universo_fixo(tipo)
    fixos, cats = {"criptos": (GRUPO_CRIPTO, {}), "etfs": (GRUPO_ETF, CATEGORIA_ETF),
                   "renda_fixa": (GRUPO_RENDA_FIXA, CATEGORIA_RENDA_FIXA)}[tipo]
    topo = itens[:n]

    def grupo(x: dict) -> tuple[str, str]:
        if tipo == "criptos":
            return fixos.get(x["ticker"], "Outras moedas"), ""
        return _grupo_fundo(x["ticker"], fixos, cats)

    with ThreadPoolExecutor(4) as ex:  # categoria pelo `info` (cache de 24 h) só para quem não está na lista fixa
        grupos = list(ex.map(grupo, topo))
    det = _quadro([{"ticker": x["ticker"], "nome": x["nome"], "setor": g, "industria": cat, "pais": "",
                    "valor_mercado": float(x["valor"])} for x, (g, cat) in zip(topo, grupos)], COLUNAS_VALOR)
    out = _quadro([{"ticker": x["ticker"], "nome": x["nome"], "setor": "", "industria": "", "pais": "",
                    "valor_mercado": float(x["valor"]), "var_1d": x.get("var_1d"), "var_1a": x.get("var_1a"),
                    "data_1d": None if tipo == "criptos" else x.get("data_1d")}
                   for x in itens[n:]], COLUNAS_OUTROS)
    return {"detalhe": det, "outros": out, "precificar": out["ticker"].head(MAX_OUTROS_PRECO).tolist(), "fora": [],
            "universo": frase}


def _universo_fixo(tipo: str) -> dict:
    """Plano B (screener do Yahoo fora): a lista fixa revisada à mão, tamanho pelo `info` do Yahoo, sem "Outros"."""
    lista, grupos = {"criptos": (CRIPTOS, GRUPO_CRIPTO), "etfs": (ETFS, GRUPO_ETF), "renda_fixa": (RENDA_FIXA, GRUPO_RENDA_FIXA)}[tipo]
    with ThreadPoolExecutor(4) as ex:
        tamanhos = list(ex.map(lambda t: _seguro(precos.tamanho, t), [t for t, _ in lista]))
    linhas, fora = [], []
    for (t, nome), tam in zip(lista, tamanhos):
        if not tam:
            fora.append(t)
            continue
        linhas.append({"ticker": t, "nome": nome, "setor": grupos.get(t, "Outros"), "industria": tam.get("categoria") or "",
                       "pais": "", "valor_mercado": tam["valor"]})
    return {"detalhe": pd.DataFrame(linhas, columns=COLUNAS_VALOR), "outros": pd.DataFrame(columns=COLUNAS_OUTROS),
            "precificar": [], "fora": fora,
            "universo": f"lista fixa revisada à mão em {REVISADO} (a lista completa do Yahoo não respondeu agora)"}
