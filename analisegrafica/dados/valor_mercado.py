"""Valor de mercado das maiores ações listadas nos EUA, por setor.

- Lista, setor e valor de mercado: screener da Nasdaq (api.nasdaq.com — a mesma fonte
  do calendário de IPOs, auditada na aba Segurança), uma chamada só, cache de 1 h. É de FIM DE DIA (sessão 15).
- Variação no período: preços de fechamento do Yahoo (yfinance) baixados em LOTE, cache de 4 h.
  Fechamento sem ajuste de dividendos (dividendo pago reduz o valor de mercado de verdade);
  desdobramentos ajustados (não mudam o valor da empresa).
- Barra do dia (sessão 15): COTAÇÕES EM LOTE do screener do Yahoo (250 ativos por pedido, ao vivo), encadeadas na base
  só quando o fechamento anterior bate; o download por ativo fica para o que não encadeia e para a conferência semanal.
"""
from __future__ import annotations

import hashlib
import re
import threading
import time

from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf
from pandas.tseries.holiday import (AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay, USMartinLutherKingJr,
                                    USMemorialDay, USPresidentsDay, USThanksgivingDay, nearest_workday,
                                    sunday_to_monday)

from .. import cache
from . import cambio, http

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) analise-grafica/0.3", "Accept": "application/json"}
URL = "https://api.nasdaq.com/api/screener/stocks"
_NAO_ORDINARIA = re.compile(r"\b(?:warrants?|preferred|units?|notes?|debentures?|rights?|depositary shares each)\b", re.I)
_CLASSE = re.compile(r"\s+(Class\s+[A-Z]\b.*|Common Stock.*|Capital Stock.*|Ordinary Shares.*|American Depositary.*"
                     r"|Series\s+[A-Z]\b.*|New\b.*)$", re.I)


def _num(x) -> float:
    try:
        return float(str(x).replace("$", "").replace(",", "").replace("%", "") or 0)
    except ValueError:
        return 0.0


def empresa(nome: str) -> str:
    """'Alphabet Inc. Class C Capital Stock' -> 'Alphabet Inc.' (une as classes de ações)."""
    return _CLASSE.sub("", nome or "").strip().rstrip(",").lower()


_NY = ZoneInfo("America/New_York")


class _FeriadosNYSE(AbstractHolidayCalendar):
    """Feriados da bolsa de Nova York (regras fixas). Fechamentos extraordinários (luto nacional etc.) não entram:
    nesses dias o encadeamento das cotações não bate e a barra vem pelo download, que é o lado seguro."""
    rules = [Holiday("Ano-Novo", month=1, day=1, observance=sunday_to_monday), USMartinLutherKingJr, USPresidentsDay,
             GoodFriday, USMemorialDay, Holiday("Juneteenth", month=6, day=19, start_date="2022-06-19",
                                                observance=nearest_workday),
             Holiday("Independência", month=7, day=4, observance=nearest_workday), USLaborDay, USThanksgivingDay,
             Holiday("Natal", month=12, day=25, observance=nearest_workday)]


PREGAO = pd.offsets.CustomBusinessDay(calendar=_FeriadosNYSE())   # `data - PREGAO` = pregão anterior


def _data_asof(texto: str | None) -> str | None:
    """'Last price as of Nov 23, 2026' → '2026-11-23' (None se o formato mudar)."""
    m = re.search(r"\b([A-Z][a-z]{2})[a-z]*\.?\s+(\d{1,2}),\s+(\d{4})\b", texto or "")
    if not m:
        return None
    try:
        return pd.Timestamp(f"{m[1]} {m[2]} {m[3]}").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _sessao_screener() -> str | None:
    """De QUANDO é o screener da Nasdaq. Sessão 15: ele NÃO é ao vivo — é o fechamento de um pregão, trocado uma vez por
    dia (às 19h de Nova York do dia 24 ainda era o do dia 23). Só a versão paginada informa a data ("as of")."""
    try:
        r = http.get(URL, params={"tableonly": "true", "limit": "1", "offset": "0"}, headers=UA, timeout=30)
        r.raise_for_status()
        return _data_asof((r.json().get("data") or {}).get("asof"))
    except Exception:  # noqa: BLE001 — sem a data, a variação do dia do screener simplesmente não é usada
        return None


def lista(n: int = 500) -> pd.DataFrame:
    """As `n` maiores por valor de mercado, uma linha por EMPRESA (GOOGL/GOOG, BRK-A/BRK-B unidas).
    `var_1d` = variação do dia do screener; `data_1d` = pregão a que ela se refere, lido do PRÓPRIO screener antes e
    depois do download (se mudou no meio, fica sem data e a variação não é usada). Até a sessão 14 a data vinha do
    relógio e rotulava o pregão anterior como o de hoje."""
    def baixar():
        antes = _sessao_screener()
        r = http.get(URL, params={"tableonly": "true", "download": "true"}, headers=UA, timeout=30)
        r.raise_for_status()
        linhas = r.json()["data"]["rows"]
        return {"linhas": linhas, "sessao": antes if antes and antes == _sessao_screener() else None}

    bruto = cache.memo("screener_nasdaq_v3", 1, baixar)
    linhas, sessao = bruto["linhas"], bruto["sessao"]
    df = pd.DataFrame([{
        "ticker": x["symbol"].strip().replace("/", "-"), "nome": x["name"], "setor": (x.get("sector") or "").strip(),
        "industria": (x.get("industry") or "").strip(), "pais": x.get("country") or "",
        "valor_mercado": _num(x.get("marketCap")), "preco": _num(x.get("lastsale")),
        "var_1d": _num(x.get("pctchange")) / 100 if str(x.get("pctchange") or "").strip() else float("nan"),
        "data_1d": sessao,
    } for x in linhas])
    df = df[(df["valor_mercado"] > 0) & df["ticker"].str.fullmatch(r"[A-Z][A-Z0-9\-]{0,9}")]
    # warrants, preferenciais, units, notas: o screener repete nelas o valor da empresa inteira
    df = df[~df["nome"].str.contains(_NAO_ORDINARIA)]
    df["empresa"] = df["nome"].map(empresa)
    # duas classes da mesma empresa: o screener repete o valor da empresa inteira em cada uma
    df = df.sort_values("valor_mercado", ascending=False).drop_duplicates("empresa", keep="first")
    return df.head(n).reset_index(drop=True)


_TRAVA_LOTE = threading.Lock()  # um lote por vez: downloads simultâneos fazem o Yahoo recusar (401) parte dos tickers


class FonteIndisponivel(RuntimeError):
    """A fonte externa não entregou nada agora (fora do ar, sem internet): vira HTTP 503 com a mensagem."""


def _baixar_lote(tickers: list[str], longo: bool,
                 inicio: pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fechamentos do Yahoo em lote. Sem `inicio`: a janela inteira (13 meses diários ou 10 anos semanais);
    com `inicio`: só dali em diante (atualização incremental). Sessão 15: devolve (fechamentos, fator de dividendo =
    Adj Close ÷ Close), os dois do MESMO download — nenhum pedido a mais. (Não vai em DataFrame.attrs: o pandas copia
    attrs em profundidade a cada operação — medido: 134 s de CPU para 1.000 ativos.)"""
    kw = dict(interval="1wk" if longo else "1d", auto_adjust=False, actions=False, progress=False, threads=True,
              group_by="column")
    if inicio is None:
        d = yf.download(tickers, period="10y" if longo else "13mo", **kw)
    else:
        d = yf.download(tickers, start=inicio.strftime("%Y-%m-%d"), **kw)
    if d is None or d.empty:
        return pd.DataFrame(columns=tickers), pd.DataFrame()

    def campo(nome: str) -> pd.DataFrame:
        if isinstance(d.columns, pd.MultiIndex):
            x = d[nome] if nome in d.columns.get_level_values(0) else pd.DataFrame(index=d.index)
        else:
            x = d[[nome]].rename(columns={nome: tickers[0]}) if nome in d.columns else pd.DataFrame(index=d.index)
        x.index = pd.DatetimeIndex(x.index.tz_localize(None) if x.index.tz is not None else x.index)
        return x.sort_index()

    c = campo("Close")
    ajustado = campo("Adj Close")
    return c, ((ajustado / c).reindex(columns=c.columns) if len(ajustado.columns) else pd.DataFrame())


def _emendar_fator(velho: pd.DataFrame, novo: pd.DataFrame) -> pd.DataFrame:
    """Emenda os fatores do pedaço novo. Um dividendo novo multiplica TODO o passado pelo mesmo número (o ajuste do Yahoo
    é relativo à última data): o velho é reescalado pela razão novo ÷ velho nas datas em comum."""
    if novo.empty:
        return velho
    comum = velho.index.intersection(novo.index)
    escala = (novo.loc[comum] / velho.loc[comum]).median() if len(comum) else pd.Series(dtype=float)
    escala = escala.reindex(velho.columns).fillna(1.0)
    antes = velho.loc[velho.index < novo.index[0]] * escala
    junto = pd.concat([antes, novo.reindex(columns=velho.columns)]).sort_index()
    return junto[~junto.index.duplicated(keep="last")]


def _sem_preco(c: pd.DataFrame, tickers: list[str]) -> list[str]:
    return [t for t in tickers if t not in c.columns or c[t].isna().all()]


VALIDADE_H = 4
TOLERANCIA = 1e-4   # duas leituras da MESMA vela fechada que diferem mais que isso: o passado mudou (desdobramento)


def _completo(tickers: list[str], longo: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Janela inteira, com uma nova tentativa para quem veio vazio (o Yahoo recusa parte de um lote às vezes)."""
    c, fator = _baixar_lote(tickers, longo)
    faltam = _sem_preco(c, tickers)
    if faltam:
        time.sleep(2)
        extra, fator_extra = _baixar_lote(faltam, longo)
        if not extra.empty:
            c = pd.concat([c.drop(columns=[t for t in faltam if t in c.columns]), extra], axis=1).sort_index()
            fator = pd.concat([fator.drop(columns=[t for t in faltam if t in fator.columns]), fator_extra],
                              axis=1).sort_index()
    return c, fator


def _emendar(velho: pd.DataFrame, novo: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Emenda as barras novas ao histórico guardado. Devolve (emendado, tickers cujo PASSADO mudou — precisam ser
    baixados inteiros de novo). Compara as velas em comum já fechadas (sem a primeira, que pode ser semana parcial,
    nem a última, que pode estar em andamento)."""
    comum = velho.index.intersection(novo.index)
    mudou = []
    if len(comum) >= 3:
        fechadas = comum[1:-1]
        for t in novo.columns:
            if t in velho.columns:
                a, b = velho.loc[fechadas, t], novo.loc[fechadas, t]
                r = (b / a - 1).abs()
                if (r > TOLERANCIA).any():
                    mudou.append(t)
    else:
        mudou = list(novo.columns)   # nada em comum para conferir: não dá para emendar com segurança
    emendado = pd.concat([velho.loc[velho.index < novo.index[0]], novo]).sort_index()
    return emendado[~emendado.index.duplicated(keep="last")], mudou


# ------------------------------------------------------------------ sessão 15: cotações em lote (a barra do dia)
# Medido em 24/11/2026: o screener do Yahoo devolve 250 cotações por pedido (ações das bolsas dos EUA: 4.870 em 20
# pedidos, 9 s; ETFs: 2.797 em 12 pedidos, 5 s), com o preço do pregão e o fechamento anterior — os mesmos números do
# download por ativo (NVDA 155,38; JPM 317,10). O download faz UM pedido por ativo (~55 s para 1.000 ações).
BOLSAS_EUA = ["NMS", "NGM", "NCM", "NYQ", "ASE", "PCX", "BTS"]   # Nasdaq, NYSE, NYSE American/Arca, Cboe — sem balcão
POR_PAGINA = 250                       # o máximo do screener do Yahoo
MAX_PAGINAS = {"acoes": 24, "etfs": 16, "criptos": 1}   # criptos: as 250 maiores (uma página)
COTACOES_TTL_S = 300                   # as páginas valem 5 min (os dois lotes de um tipo e os REITs usam as mesmas)
VALIDADE_COTACAO_S = 10 * 60           # ativo atualizado há menos que isso (por cotação ou download) está em dia
RECONCILIAR_DIAS = 7                   # barra vinda da cotação é trocada pelo fechamento do download em até 7 dias
TOL_ENCADEAR = 5e-4                    # fechamento anterior da cotação × última barra da base (desdobramento, buraco)
MIGRAR_FATOR_POR_VEZ = 100             # bases de antes do retorno total: quantos ativos baixam a janela inteira por vez


def _consulta(lote: str):
    if lote == "acoes":
        Q = yf.EquityQuery
        return (Q("and", [Q("eq", ["region", "us"]), Q("is-in", ["exchange", *BOLSAS_EUA]),
                          Q("gt", ["intradaymarketcap", 5e7])]), "intradaymarketcap")
    if lote == "etfs":
        Q = yf.ETFQuery
        return Q("and", [Q("eq", ["region", "us"]), Q("gt", ["fundnetassets", 1e8])]), "fundnetassets"
    raise ValueError(f"lote de cotações desconhecido: {lote!r}")


def _pagina(lote: str, inicio: int) -> list[dict]:
    """Uma página do screener do Yahoo, do maior para o menor (rede)."""
    if lote == "criptos":   # sessão 16 (alertas da carteira): a lista pronta do Yahoo, já por valor de mercado
        return [] if inicio else (yf.screen("all_cryptocurrencies_us", count=POR_PAGINA).get("quotes") or [])
    consulta, campo = _consulta(lote)
    return yf.screen(consulta, sortField=campo, sortAsc=False, size=POR_PAGINA, offset=inicio).get("quotes") or []


def _cotacao(x: dict, fuso=_NY) -> dict | None:
    """Preço, fechamento anterior, data do pregão e (sessão 16) a mínima e a máxima do dia. Cripto: dia em UTC, como as
    velas diárias dela."""
    preco, anterior, hora = x.get("regularMarketPrice"), x.get("regularMarketPreviousClose"), x.get("regularMarketTime")
    if not all(isinstance(v, (int, float)) for v in (preco, anterior, hora)) or preco <= 0 or anterior <= 0:
        return None
    data = pd.Timestamp(int(hora), unit="s", tz="UTC").tz_convert(fuso).strftime("%Y-%m-%d")
    mn, mx = x.get("regularMarketDayLow"), x.get("regularMarketDayHigh")
    faixa = isinstance(mn, (int, float)) and isinstance(mx, (int, float)) and 0 < mn <= mx
    return {"data": data, "preco": float(preco), "anterior": float(anterior),
            "minima": float(mn) if faixa else None, "maxima": float(mx) if faixa else None}


_COT: dict[str, dict] = {}
_TRAVA_COT = threading.Lock()


_SP = ZoneInfo("America/Sao_Paulo")
_COT_DIA: dict[str, tuple[float, dict]] = {}


def cotacoes_b3(tickers: list[str]) -> dict[str, dict]:
    return cotacoes_diarias(tickers, _SP)


def cotacoes_diarias(tickers: list[str], fuso: ZoneInfo = _SP) -> dict[str, dict]:
    """{ticker: {"data", "preco", "anterior", "minima", "maxima"}} de quem não está no screener dos EUA — a B3 (sessão 29)
    e o câmbio (sessão 30): UM download diário dos últimos dias para o lote inteiro — a barra de hoje (em andamento) dá o
    preço de agora e a faixa do dia; a de antes, o fechamento anterior. Guardado por ativo por COTACOES_TTL_S."""
    agora = time.time()
    with _TRAVA_COT:
        out = {t: q for t in tickers if (x := _COT_DIA.get(t)) and agora - x[0] <= COTACOES_TTL_S for q in [x[1]]}
    faltam = [t for t in tickers if t not in out]
    if not faltam:
        return out
    try:
        df = yf.download(faltam, period="7d", interval="1d", auto_adjust=False, progress=False, group_by="ticker",
                         threads=True)
    except Exception:  # noqa: BLE001 — fonte fora: quem ficou sem cotação aparece "sem cotação agora"
        return out
    if df is None or df.empty:
        return out
    agora_cambio = cambio.ultimos([t for t in faltam if cambio.eh_par(t)])
    for t in faltam:
        try:
            barras = (df[t] if isinstance(df.columns, pd.MultiIndex) else df).dropna(subset=["Close"])
        except KeyError:
            continue
        if len(barras) < 2:
            continue
        if cambio.eh_par(t):                                  # sessão 54: sem isto, o alerta compararia com o preço do começo do dia
            idx = pd.DatetimeIndex(barras.index)
            barras = barras.set_axis(idx.tz_localize(None).normalize() if idx.tz is not None else idx)
            certo = cambio.corrigir(barras.rename(columns=str.lower)[cambio.PRECOS], agora_cambio.get(t))
            barras = certo.rename(columns=str.capitalize)
            if len(barras) < 2:
                continue
        hoje, ontem = barras.iloc[-1], barras.iloc[-2]
        dia = pd.Timestamp(barras.index[-1])
        q = {"data": (dia.tz_convert(fuso) if dia.tz is not None else dia).date().isoformat(), "preco": float(hoje["Close"]),
             "anterior": float(ontem["Close"]), "minima": float(hoje["Low"]), "maxima": float(hoje["High"])}
        out[t] = q
        with _TRAVA_COT:
            _COT_DIA[t] = (agora, q)
    return out


def cotacoes(lote: str, tickers: list[str] | None = None) -> dict[str, dict]:
    """{ticker: {"data": pregão em NY, "preco", "anterior"}} pelo screener do Yahoo. Pede só as páginas necessárias:
    para quando todos os `tickers` apareceram (None = tudo) ou a lista acabou. Falha no meio = devolve o que já veio
    (quem ficou sem cotação segue pelo download)."""
    with _TRAVA_COT:
        agora = time.time()
        c = _COT.get(lote)
        if c is None or agora - c["quando"] > COTACOES_TTL_S:
            c = _COT[lote] = {"quando": agora, "itens": {}, "vistos": set(), "proxima": 0, "fim": False}
        while (not c["fim"] and c["proxima"] < MAX_PAGINAS[lote] * POR_PAGINA
               and (tickers is None or any(t not in c["vistos"] for t in tickers))):
            try:
                qs = _pagina(lote, c["proxima"])
            except Exception:  # noqa: BLE001 — fonte fora: não insiste até a validade vencer
                c["fim"] = True
                break
            for x in qs:
                if x.get("symbol"):
                    c["vistos"].add(x["symbol"])
                    q = _cotacao(x, "UTC" if lote == "criptos" else _NY)
                    if q:
                        c["itens"][x["symbol"]] = q
            c["proxima"] += POR_PAGINA
            c["fim"] = len(qs) < POR_PAGINA
        itens = c["itens"]
        return dict(itens) if tickers is None else {t: itens[t] for t in tickers if t in itens}


def variacao_do_dia(lote: str, data: str) -> pd.Series:
    """Variação do pregão `data` de TODOS do screener (preço ÷ fechamento anterior − 1). Para o bloco "Outros"."""
    return pd.Series({t: q["preco"] / q["anterior"] - 1 for t, q in cotacoes(lote).items() if q["data"] == data},
                     dtype=float)


def _encadear(df: pd.DataFrame, tickers: list[str], cot: dict[str, dict]) -> tuple[pd.DataFrame, dict[str, str]]:
    """Põe o preço da cotação como a barra do pregão dela, SÓ se encadeia com a base: a última barra guardada antes do
    pregão da cotação é a do pregão anterior (calendário da NYSE) e bate com o "fechamento anterior" da cotação.
    Não bate = desdobramento, dividendo ajustado, dias sem atualizar ou feriado fora da regra → fica para o download.
    Devolve (base, {ticker: data da barra posta})."""
    linhas: dict[pd.Timestamp, dict[str, float]] = {}
    postos = {}
    for t in tickers:
        q = cot.get(t)
        if not q:
            continue
        d = pd.Timestamp(q["data"])
        s = df[t].dropna()
        if s.empty or s.index[-1] > d:
            continue
        antes = s[s.index < d]
        if antes.empty or antes.index[-1] != d - PREGAO or abs(antes.iloc[-1] / q["anterior"] - 1) > TOL_ENCADEAR:
            continue
        linhas.setdefault(d, {})[t] = q["preco"]
        postos[t] = q["data"]
    if linhas:
        novo = pd.DataFrame.from_dict(linhas, orient="index")
        df = df.reindex(df.index.union(novo.index))
        df.update(novo)
    return df, postos


def fechamentos(tickers: list[str], longo: bool, lote: str | None = None) -> pd.DataFrame:
    """Só os fechamentos (ver `fechamentos_e_fatores`)."""
    return fechamentos_e_fatores(tickers, longo, lote)[0]


def fechamentos_e_fatores(tickers: list[str], longo: bool,
                          lote: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(fechamentos, fator de dividendo nas mesmas linhas e colunas). Linhas = datas, colunas = tickers. `longo`: 10 anos
    semanais; senão 13 meses diários. O fator (Adj Close ÷ Close) dá o retorno total (sessão 15).

    Sessão 14 — BASE ÚNICA por tipo de janela, com a hora da última atualização de CADA ativo: quem está em dia sai do
    disco; quem venceu baixa só as últimas barras (emendadas e conferidas); quem é novo baixa a janela inteira; quem
    teve o passado mudado (desdobramento) baixa inteiro de novo. Antes, a chave era o CONJUNTO de tickers: bastava uma
    ação entrar nas 500 maiores para o lote inteiro ser baixado de novo.
    Sessão 15 — com `lote` ("acoes" ou "etfs") e janela diária, a barra do dia vem antes das COTAÇÕES EM LOTE (ver
    `_encadear`); essas barras ficam marcadas em `provisorio` e o download as troca pelo fechamento oficial em até
    RECONCILIAR_DIAS, sem contar como "passado mudou". O download continua para quem não encadeia (a cada 4 h).
    Um lote por vez (downloads simultâneos fazem o Yahoo recusar parte dos tickers — sessão 11); quem não veio não é
    marcado como atualizado e é tentado de novo na próxima. Tudo vazio = FonteIndisponivel."""
    chave = f"fech_base_{'10a' if longo else '13m'}"
    janela = pd.DateOffset(years=10) if longo else pd.DateOffset(months=13)
    margem = pd.Timedelta(days=35 if longo else 12)
    with _TRAVA_LOTE:
        base = cache.ler(chave) or {"df": pd.DataFrame(), "quando": {}}
        df, quando, prov = base["df"], dict(base["quando"]), dict(base.get("provisorio", {}))
        fat = base.get("fator", pd.DataFrame())
        agora = time.time()
        mexeu = False
        # base de antes da sessão 15 (sem fator de dividendo): a janela inteira de novo, aos poucos (não trava a tela)
        sem_fator = [t for t in tickers if t in df.columns and t not in fat.columns][:MIGRAR_FATOR_POR_VEZ]
        reconciliar = {t for t in tickers if t in prov
                       and agora - pd.Timestamp(prov[t]).timestamp() >= RECONCILIAR_DIAS * 86400}
        if lote and not longo:
            candidatos = [t for t in tickers if t in df.columns and t not in reconciliar
                          and agora - quando.get(t, 0) >= VALIDADE_COTACAO_S]
            if candidatos:
                df, postos = _encadear(df, candidatos, cotacoes(lote, candidatos))
                for t, d in postos.items():
                    quando[t] = agora
                    prov.setdefault(t, d)      # guarda a 1ª barra que veio da cotação (a conferência começa nela)
                mexeu = bool(postos)
        em_dia = [t for t in tickers if t in df.columns and t not in reconciliar
                  and agora - quando.get(t, 0) < VALIDADE_H * 3600]
        vencidos = [t for t in tickers if t in df.columns and t not in em_dia and t not in sem_fator]
        novos = [t for t in tickers if t not in df.columns] + sem_fator
        if vencidos:
            inicio = df[vencidos].dropna(how="all").index.max() - margem
            datas_prov = [pd.Timestamp(prov[t]) for t in vencidos if t in prov]
            if datas_prov:                    # o pedaço novo cobre as barras que vieram da cotação
                inicio = min(inicio, min(datas_prov) - pd.Timedelta(days=5))
            delta, fat_novo = _baixar_lote(vencidos, longo, inicio=inicio)
            recebidos = [t for t in vencidos if t not in _sem_preco(delta, vencidos)]
            if recebidos:
                velho = df[recebidos].copy()
                for t in recebidos:           # barra da cotação não é "passado": não entra na conferência
                    if t in prov:
                        velho.loc[velho.index >= pd.Timestamp(prov[t]), t] = np.nan
                emendado, mudou = _emendar(velho, delta[recebidos])
                ok = [t for t in recebidos if t not in mudou]
                if ok:
                    idx = df.index.union(emendado.index)
                    df = pd.concat([df.reindex(idx).drop(columns=ok), emendado[ok].reindex(idx)], axis=1)
                    com_fator = [t for t in ok if t in fat.columns]
                    if com_fator and not fat_novo.empty:
                        f = _emendar_fator(fat[com_fator], fat_novo.reindex(columns=com_fator))
                        fidx = fat.index.union(f.index)
                        fat = pd.concat([fat.reindex(fidx).drop(columns=com_fator), f.reindex(fidx)], axis=1)
                    quando.update({t: agora for t in ok})
                    for t in ok:
                        prov.pop(t, None)
                    mexeu = True
                novos += mudou            # passado mudou: janela inteira de novo
            # quem não veio no pedaço novo fica com o que tinha (e é tentado de novo na próxima)
        if novos:
            cheio, fat_cheio = _completo(novos, longo)
            recebidos = [t for t in novos if t not in _sem_preco(cheio, novos)]
            if recebidos:
                idx = df.index.union(cheio.index)   # uma junção só (coluna a coluna fragmenta o DataFrame)
                df = pd.concat([df.reindex(idx).drop(columns=[t for t in recebidos if t in df.columns]),
                                cheio[recebidos].reindex(idx)], axis=1)
                # sem "Adj Close" no download, a coluna entra vazia (retorno total "sem dado"), para não baixar de novo
                fat_cheio = fat_cheio.reindex(index=cheio.index, columns=recebidos)
                fidx = fat.index.union(fat_cheio.index)
                fat = pd.concat([fat.reindex(fidx).drop(columns=[t for t in recebidos if t in fat.columns]),
                                 fat_cheio.reindex(fidx)], axis=1)
                quando.update({t: agora for t in recebidos})
                for t in recebidos:
                    prov.pop(t, None)
                mexeu = True
        if mexeu:
            df = df.sort_index()
            df = df.loc[df.index >= df.index.max() - janela]
            if len(fat.columns):
                fat = fat.sort_index()
                fat = fat.loc[fat.index >= df.index.min()]
            cache.gravar(chave, {"df": df, "quando": quando, "provisorio": prov, "fator": fat})
        c = df.reindex(columns=tickers)
        if not len(c) or len(_sem_preco(c, tickers)) == len(tickers):
            raise FonteIndisponivel("o Yahoo não entregou nenhum preço agora (sem internet ou fonte fora); "
                                    "tente de novo em alguns minutos")
        c = c.dropna(how="all")
        # fator de dividendo nas mesmas linhas (barras da cotação herdam o último: sem data ex no meio, senão não encadeia)
        f = fat.reindex(columns=[t for t in tickers if t in fat.columns])
        f = (f.reindex(index=f.index.union(c.index)).sort_index().ffill().reindex(index=c.index, columns=tickers)
             if len(f.columns) else pd.DataFrame(index=c.index, columns=tickers, dtype=float))
        return c, f
