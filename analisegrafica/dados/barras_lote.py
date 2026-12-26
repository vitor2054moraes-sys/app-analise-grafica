"""Barras OHLCV de MUITOS ativos de uma vez — a base do Rastreador (sessão 23).

- Um download em lote do Yahoo por grupo de calendário (cripto 24/7 × ações e ETFs), pela MESMA trava dos lotes do
  Valor de mercado (`valor_mercado._TRAVA_LOTE`): lotes simultâneos fazem o Yahoo recusar parte dos tickers (sessão 11).
  Quem volta vazio ganha uma segunda tentativa; só o lote completo vai para o cache em disco.
- Preços ajustados (desdobramentos e dividendos), para as médias não quebrarem num desdobramento.
- 4 h = velas de 1 h juntadas: no cripto, blocos de 4 h a partir de 00:00 UTC; em ações e ETFs, dentro do pregão de
  Nova York (9:30–13:30 e 13:30–16:00), como as plataformas de gráfico fazem; na B3 (sessão 29), no pregão de São
  Paulo (10:00–14:00 e 14:00 ao fechamento).
- Quatro calendários que não se misturam num lote: cripto (24/7), câmbio (24 h nos dias úteis; sessão 30), EUA e B3
  (feriados e horários diferentes). No câmbio, 4 h = blocos a partir de 00:00 UTC, como na cripto.
- O fechamento diário dos pares de câmbio vem um dia atrasado da fonte e é corrigido em `cambio.py` (sessão 54).
- Índice das barras: intradiário em UTC (sem fuso); diário e semanal pela data.
"""
from __future__ import annotations

import hashlib
import logging
import time

import numpy as np
import pandas as pd
import yfinance as yf

from .. import cache
from . import cambio, valor_mercado as dd_vm

log = logging.getLogger(__name__)
CAMPOS = ("open", "high", "low", "close", "volume")
_YF = {"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}
INTERVALOS = {
    "1h": {"yf": "60m", "periodo": "120d", "validade_h": 0.25, "nome": "1 hora"},
    "4h": {"yf": "60m", "periodo": "365d", "validade_h": 0.5, "nome": "4 horas"},
    "1d": {"yf": "1d", "periodo": "5y", "validade_h": 1.0, "nome": "diário"},
    "1sem": {"yf": "1wk", "periodo": "10y", "validade_h": 6.0, "nome": "semanal"},
}


ESPERAS_NOVA_TENTATIVA = (2, 6)     # segundos antes da 2ª e da 3ª tentativa de quem veio vazio
FALTA_TOLERADA = 0.03               # até 3% sem preço (moeda/ação que saiu da bolsa) ainda conta como lote completo


def eh_cripto(t: str) -> bool:
    return t.upper().endswith("-USD")


def calendario(t: str) -> str:
    """'cripto' (24/7), 'cambio' (24 h nos dias úteis), 'b3' (pregão de São Paulo) ou 'eua' (pregão de Nova York)."""
    u = t.upper()
    if eh_cripto(u):
        return "cripto"
    if u.endswith("=X") or u == "DX-Y.NYB":
        return "cambio"
    return "b3" if u.endswith(".SA") else "eua"


def _baixar(tickers: list[str], intervalo: str) -> dict[str, pd.DataFrame]:
    conf = INTERVALOS[intervalo]
    # a semana do câmbio é refeita do diário corrigido
    velas = "1d" if intervalo == "1sem" and calendario(tickers[0]) == "cambio" else conf["yf"]
    with dd_vm._TRAVA_LOTE:
        d = yf.download(tickers, period=conf["periodo"], interval=velas, auto_adjust=True, actions=False,
                        progress=False, threads=True, group_by="column")
    if d is None or d.empty:
        return {k: pd.DataFrame(columns=tickers) for k in CAMPOS}
    out = {}
    for k in CAMPOS:
        nome = _YF[k]
        if isinstance(d.columns, pd.MultiIndex):
            x = d[nome] if nome in d.columns.get_level_values(0) else pd.DataFrame(index=d.index)
        else:
            x = d[[nome]].rename(columns={nome: tickers[0]}) if nome in d.columns else pd.DataFrame(index=d.index)
        out[k] = x.astype(float)
    return out


def _sem_preco(lote: dict[str, pd.DataFrame], tickers: list[str]) -> list[str]:
    c = lote["close"]
    return [t for t in tickers if t not in c.columns or c[t].isna().all()]


def _juntar(a: dict[str, pd.DataFrame], b: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    if b["close"].empty:
        return a
    out = {}
    for k in CAMPOS:
        x = a[k].drop(columns=[t for t in b[k].columns if t in a[k].columns])
        out[k] = pd.concat([x, b[k]], axis=1).sort_index()
    return out


def _indice_intradiario(lote: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    for k in CAMPOS:
        idx = pd.DatetimeIndex(lote[k].index)
        if idx.tz is None:
            idx = idx.tz_localize("UTC")
        lote[k].index = idx
    return lote


def _quatro_horas(lote: dict[str, pd.DataFrame], cal: str) -> dict[str, pd.DataFrame]:
    """Velas de 1 h → 4 h (ver o cabeçalho). Entra com índice com fuso; sai em UTC sem fuso."""
    idx = pd.DatetimeIndex(lote["close"].index)
    if cal in ("cripto", "cambio"):
        u = idx.tz_convert("UTC")
        chave = u.floor("4h")
    else:
        fuso, abre, meio = ("America/Sao_Paulo", 10 * 60, 14 * 60) if cal == "b3" else ("America/New_York", 9 * 60 + 30, 13 * 60 + 30)
        ny = idx.tz_convert(fuso)
        minutos = ny.hour * 60 + ny.minute
        dia = ny.normalize()
        chave = (dia + pd.to_timedelta(np.where(minutos < meio, abre, meio), unit="min")).tz_convert("UTC")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    out = {}
    for k in CAMPOS:
        g = lote[k].groupby(chave)
        x = g.sum(min_count=1) if k == "volume" else getattr(g, agg[k])()
        x.index = pd.DatetimeIndex(x.index).tz_convert("UTC").tz_localize(None)
        out[k] = x
    return out


def sem_barras_furadas(lote: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Tira a barra em que menos da METADE dos ativos de costume tem preço (sessão 49).

    Em 23/12/2026 o Yahoo não tinha o pregão de 22/12 de quase nenhuma ação; um único ativo trouxe o dia, e a linha
    vazia dos outros 499 apagava as médias móveis deles dali em diante (o Rastreador respondia "nenhum ativo"). "De
    costume" = a mediana das 11 barras em volta, para não confundir com ativo que ainda não existia."""
    com_preco = lote["close"].notna().sum(axis=1)
    if lote["close"].shape[1] < 3 or len(com_preco) < 5:
        return lote
    costume = com_preco.rolling(11, center=True, min_periods=3).median()
    fica = com_preco >= 0.5 * costume
    if fica.all():
        return lote
    log.warning("barras em lote: %s sem preço para a maioria dos ativos; a barra ficou de fora",
                ", ".join(str(d)[:16] for d in fica.index[~fica][-5:]))
    return {k: v.loc[fica.reindex(v.index, fill_value=True)] for k, v in lote.items()}


def _arrumar(lote: dict[str, pd.DataFrame], intervalo: str, cal: str) -> dict[str, pd.DataFrame]:
    if intervalo in ("1h", "4h"):
        lote = _indice_intradiario(lote)
        if intervalo == "4h":
            return _quatro_horas(lote, cal)
        for k in CAMPOS:
            lote[k].index = pd.DatetimeIndex(lote[k].index).tz_convert("UTC").tz_localize(None)
        return lote
    if cal == "cambio":
        lote = cambio.corrigir_lote(_por_dia(lote))
    if intervalo == "1sem":
        # o Yahoo às vezes acrescenta uma linha "ao vivo" com a data de hoje no meio da semana (visto em 26/11/2026
        # com 150 criptos): ela é a MESMA semana — junta na segunda-feira (volume pelo maior, para não contar duas vezes)
        idx = pd.DatetimeIndex(lote["close"].index)
        idx = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
        semana = idx.to_period("W-SUN").start_time
        agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "max"}
        return {k: getattr(lote[k].set_axis(idx).groupby(semana), agg[k])() for k in CAMPOS}
    return _por_dia(lote)


def _por_dia(lote: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    for k in CAMPOS:
        idx = pd.DatetimeIndex(lote[k].index)
        lote[k].index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
        lote[k] = lote[k][~lote[k].index.duplicated(keep="last")]
    return lote


def _chave(tickers: list[str], intervalo: str) -> str:
    h = hashlib.sha256(",".join(sorted(tickers)).encode()).hexdigest()[:16]   # só nome de arquivo; SHA-256 por regra da varredura
    # v3: lotes incompletos de antes ficam para trás; v4: o câmbio com o fechamento no dia certo (sessão 54)
    versao = "v4" if calendario(tickers[0]) == "cambio" and intervalo in ("1d", "1sem") else "v3"
    return f"barras_lote_{versao}_{intervalo}_{h}"


def barras(tickers: list[str], intervalo: str) -> dict[str, pd.DataFrame]:
    """{campo: DataFrame barras × tickers} de UM grupo de calendário (não misture cripto com ações).
    Cache em disco pela validade do tempo gráfico; tickers sem nenhum preço ficam fora das colunas."""
    if intervalo not in INTERVALOS:
        raise ValueError(f"tempo gráfico deve ser um de {list(INTERVALOS)}")
    tickers = sorted({t.upper() for t in tickers})
    if not tickers:
        return {k: pd.DataFrame() for k in CAMPOS}
    cal = calendario(tickers[0])
    if any(calendario(t) != cal for t in tickers):
        raise ValueError("barras em lote: cripto, EUA e B3 têm calendários diferentes — peça em grupos separados")

    chave = _chave(tickers, intervalo)
    lote = cache.ler(chave, INTERVALOS[intervalo]["validade_h"])
    if lote is not None:
        return lote
    lote = _baixar(tickers, intervalo)
    for espera in ESPERAS_NOVA_TENTATIVA:   # o Yahoo recusa parte de um lote grande (visto em 27/11/2026: ADA, LTC, TRX)
        faltam = _sem_preco(lote, tickers)
        if not faltam or len(faltam) == len(tickers):
            break
        time.sleep(espera)
        lote = _juntar(lote, _baixar(faltam, intervalo))
    vazios = _sem_preco(lote, tickers)
    if len(vazios) == len(tickers):
        raise dd_vm.FonteIndisponivel("o Yahoo não entregou as barras agora — tente de novo em alguns minutos")
    lote = _arrumar(lote, intervalo, cal)
    for k in CAMPOS:
        lote[k] = lote[k].drop(columns=[t for t in vazios if t in lote[k].columns])
        lote[k] = lote[k].reindex(columns=lote["close"].columns)
    # só o lote COMPLETO vai para o disco (regra da sessão 11); o incompleto serve agora e é baixado de novo depois
    if len(vazios) <= max(2, int(len(tickers) * FALTA_TOLERADA)):
        cache.gravar(chave, lote)
    return lote
