"""Datas marcadas que mexem com um ativo: a caixa de aviso do app.

A caixa aparece quando há evento nos próximos JANELA_DIAS (30) dias, com
contagem regressiva. Fontes (todas públicas, sem chave):

  do ATIVO   balanço (data e horário), data-ex e pagamento de dividendo (Yahoo);
             fim do lockup ~180 dias após o IPO (estimado);
  MERCADO    reunião do FOMC (federalreserve.gov), CPI (bls.gov), feriados e
             pregões curtos da NYSE (calendário do trader-alerts), vencimento
             mensal de opções (3ª sexta) e "quad witching";
             IPOs previstos (calendário da Nasdaq);
  CRIPTO     vencimento mensal dos futuros CME (última sexta), vencimento
             trimestral de opções da Deribit, halving do BTC (estimado pela
             altura do bloco, mempool.space).

Cada fonte falha isolada: se o site do Fed sair do ar, o resto aparece e a
falha vira aviso (mesmo princípio do pipeline).
"""
from __future__ import annotations

import calendar
import html as _html
import re
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import yfinance as yf

from .. import cache
from ..ativos import Ativo
from . import fred, precos
from .terceiros.calendario_nyse import NYSE_EARLY_CLOSE, NYSE_HOLIDAYS
from . import http

JANELA_DIAS = 30
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) analise-grafica/0.3", "Accept": "*/*"}
_MESES_EN = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MESES_ABREV = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
_MESES_PT = ["", "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def _memo_reserva(chave: str, horas: float, func):
    """Como cache.memo, mas se a fonte falhar devolve a última lista boa, mesmo vencida (o BLS passou a
    responder 403 a clientes que não são navegador; o calendário salvo cobre o ano seguinte)."""
    try:
        return cache.memo(chave, horas, func)
    except Exception:  # noqa: BLE001
        velho = cache.ler(chave)
        if velho:
            return velho
        raise


def _ev(dia: date, titulo: str, tipo: str, escopo: str, importancia: str, fonte: str, detalhe: str = "",
        hora: str | None = None, estimado: bool = False) -> dict:
    return {"data": dia.isoformat(), "hora": hora, "titulo": titulo, "detalhe": detalhe, "tipo": tipo,
            "escopo": escopo, "importancia": importancia, "fonte": fonte, "estimado": estimado}


# ------------------------------------------------------------------ do ativo
def do_ativo(ativo: Ativo) -> list[dict]:
    if ativo.eh_cripto or ativo.eh_cambio or ativo.classe == "indice":   # sem balanço nem dividendo (câmbio: sessão 30)
        return []
    t = ativo.ticker

    def baixar():
        tk = yf.Ticker(t)
        cal = tk.calendar or {}
        horarios = {}
        try:
            ed = tk.get_earnings_dates(limit=4)
            for ts in (ed.index if ed is not None else []):
                horarios[ts.date()] = ts.strftime("%H:%M")
        except Exception:  # noqa: BLE001
            pass
        return {"cal": cal, "horarios": horarios}

    dados = cache.memo(f"eventos_ativo_{t}", 6, baixar) or {"cal": {}, "horarios": {}}
    cal, horarios = dados["cal"], dados["horarios"]
    out = []
    datas_bal = cal.get("Earnings Date") or []
    if isinstance(datas_bal, (date, datetime)):
        datas_bal = [datas_bal]
    for i, d in enumerate(datas_bal[:1]):
        d = d.date() if isinstance(d, datetime) else d
        h = horarios.get(d)
        quando = None
        if h:
            hh = int(h[:2])
            if ativo.eh_b3:
                quando = "após o fechamento" if hh >= 17 else "antes da abertura" if hh < 10 else f"{h} (Brasília)"
            else:
                quando = "após o fechamento" if hh >= 16 else "antes da abertura" if hh < 9 else f"{h} (Nova York)"
        detalhe = []
        if cal.get("Earnings Average") is not None:
            detalhe.append(f"LPA esperado {cal['Earnings Average']:.2f} (faixa {cal.get('Earnings Low', 0):.2f}–{cal.get('Earnings High', 0):.2f})")
        if cal.get("Revenue Average"):
            detalhe.append(f"receita esperada {ativo.moeda} {cal['Revenue Average'] / 1e9:,.1f} bi")
        out.append(_ev(d, f"Balanço de {t}", "balanco", "ativo", "alta", "Yahoo Finance", "; ".join(detalhe), quando,
                       estimado=len(datas_bal) > 1))
    if isinstance(cal.get("Ex-Dividend Date"), date):
        out.append(_ev(cal["Ex-Dividend Date"], "Data-ex de dividendo", "dividendo", "ativo", "media", "Yahoo Finance",
                       "quem comprar a partir desta data não recebe o próximo dividendo"))
    if isinstance(cal.get("Dividend Date"), date):
        out.append(_ev(cal["Dividend Date"], "Pagamento de dividendo", "dividendo", "ativo", "baixa", "Yahoo Finance"))
    # fim do lockup (~180 dias após o IPO): pressão de venda de quem estava travado
    perf = precos.perfil(t) or {}
    ini = perf.get("primeiro_pregao")
    if ini:
        try:
            ipo = pd.Timestamp(int(ini), unit="ms" if int(ini) > 10 ** 11 else "s").date()
            if (date.today() - ipo).days <= 220:
                out.append(_ev(ipo + timedelta(days=180), "Fim do lockup pós-IPO (estimado)", "lockup", "ativo", "alta",
                               "estimado: IPO + 180 dias", f"IPO em {ipo:%d/%m/%Y}", estimado=True))
        except (ValueError, OverflowError):
            pass
    return out


# ------------------------------------------------------------------ macro EUA
def fomc() -> list[dict]:
    def baixar():
        r = http.get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", headers=UA, timeout=20)
        r.raise_for_status()
        h = r.text
        anos = [(m.start(), int(m.group(1))) for m in re.finditer(r"(\d{4}) FOMC Meetings", h)]
        datas = []
        for k, (ini, ano) in enumerate(anos):
            fim = anos[k + 1][0] if k + 1 < len(anos) else len(h)
            seg = h[ini:fim]
            meses = re.findall(r'fomc-meeting__month[^>]*>\s*(?:<strong>)?([^<]+)', seg)
            dias = re.findall(r'fomc-meeting__date[^>]*>\s*([^<]+)', seg)
            for mes, dia in zip(meses, dias):
                mes_final = mes.strip().split("/")[-1].strip().lower()
                num = re.findall(r"\d+", dia)
                if mes_final not in _MESES_EN or not num:
                    continue
                datas.append({"data": date(ano, _MESES_EN[mes_final], int(num[-1])).isoformat(),
                              "projecoes": "*" in dia})
        return datas

    datas = _memo_reserva("fomc_calendario", 24, baixar) or []
    return [_ev(date.fromisoformat(d["data"]), "Decisão de juros do Fed (FOMC)", "fomc", "mercado", "alta",
                "federalreserve.gov", "com projeções econômicas e entrevista" if d["projecoes"] else "comunicado e entrevista",
                "14:00 (Nova York)") for d in datas]


def cpi() -> list[dict]:
    def baixar():
        r = http.get("https://www.bls.gov/schedule/news_release/cpi.htm", headers=UA, timeout=20)
        r.raise_for_status()
        texto = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", r.text)))
        achados = re.findall(r"([A-Z][a-z]+ \d{4}) ([A-Z][a-z]{2,4})\.? (\d{1,2}), (\d{4}) (\d{2}:\d{2} [AP]M)", texto)
        out = []
        for ref, mes, dia, ano, hora in achados:
            m = _MESES_ABREV.get(mes[:3].lower())
            if m:
                out.append({"data": date(int(ano), m, int(dia)).isoformat(), "ref": ref, "hora": hora})
        return out

    datas = _memo_reserva("cpi_calendario", 24, baixar) or []
    return [_ev(date.fromisoformat(d["data"]), "Inflação ao consumidor (CPI)", "cpi", "mercado", "alta", "bls.gov",
                f"referente a {d['ref']}", "08:30 (Nova York)") for d in datas]


def feriados_nyse() -> list[dict]:
    out = [_ev(date.fromisoformat(d), "Bolsa de Nova York fechada", "feriado", "mercado", "media", "calendário NYSE",
               nome) for d, nome in NYSE_HOLIDAYS.items()]
    out += [_ev(date.fromisoformat(d), "Pregão curto na NYSE (fecha 13:00)", "feriado", "mercado", "baixa",
                "calendário NYSE", nome) for d, nome in NYSE_EARLY_CLOSE.items()]
    return out


def _terceira_sexta(ano: int, mes: int) -> date:
    d = date(ano, mes, 15)
    d += timedelta(days=(4 - d.weekday()) % 7)
    if d.isoformat() in NYSE_HOLIDAYS:  # feriado: vence na quinta
        d -= timedelta(days=1)
    return d


def _ultima_sexta(ano: int, mes: int) -> date:
    d = date(ano, mes, calendar.monthrange(ano, mes)[1])
    return d - timedelta(days=(d.weekday() - 4) % 7)


def vencimentos_opcoes(hoje: date, meses: int = 3) -> list[dict]:
    out = []
    for k in range(meses):
        a, m = hoje.year + (hoje.month - 1 + k) // 12, (hoje.month - 1 + k) % 12 + 1
        d = _terceira_sexta(a, m)
        quad = m in (3, 6, 9, 12)
        out.append(_ev(d, "Vencimento trimestral (quad witching)" if quad else "Vencimento mensal de opções",
                       "vencimento", "mercado", "media" if quad else "baixa", "regra: 3ª sexta do mês",
                       "opções e futuros de índice e de ações vencem juntos" if quad else "volume e volatilidade costumam subir"))
    return out


def ipos(hoje: date) -> list[dict]:
    def baixar():
        rows = []
        for k in range(2):
            a, m = hoje.year + (hoje.month - 1 + k) // 12, (hoje.month - 1 + k) % 12 + 1
            r = http.get("https://api.nasdaq.com/api/ipo/calendar", params={"date": f"{a}-{m:02d}"},
                             headers={**UA, "Accept": "application/json"}, timeout=20)
            r.raise_for_status()
            rows += ((r.json().get("data") or {}).get("upcoming") or {}).get("upcomingTable", {}).get("rows") or []
        return rows

    rows = cache.memo(f"ipos_{hoje:%Y%m%d}", 6, baixar) or []
    out, vistos = [], set()
    for r in rows:
        try:
            d = datetime.strptime(r.get("expectedPriceDate", ""), "%m/%d/%Y").date()
        except ValueError:
            continue
        chave = (r.get("proposedTickerSymbol"), d)
        if chave in vistos:
            continue
        vistos.add(chave)
        valor = r.get("dollarValueOfSharesOffered") or ""
        out.append(_ev(d, f"IPO: {r.get('companyName', '').strip()} ({r.get('proposedTickerSymbol', '?')})", "ipo",
                       "mercado", "media", "calendário de IPOs da Nasdaq",
                       f"{r.get('proposedExchange', '')} · faixa US$ {r.get('proposedSharePrice', '?')} · oferta {valor}",
                       estimado=True))
    return out


# ------------------------------------------------------------------ cripto
def cripto(ativo: Ativo, hoje: date) -> list[dict]:
    out = []
    moeda = ativo.ticker.split("-")[0]
    if moeda in ("BTC", "ETH"):
        for k in range(3):
            a, m = hoje.year + (hoje.month - 1 + k) // 12, (hoje.month - 1 + k) % 12 + 1
            out.append(_ev(_ultima_sexta(a, m), f"Vencimento dos futuros de {moeda} na CME", "vencimento", "mercado",
                           "baixa", "regra CME: última sexta do mês", hora="16:00 (Londres)"))
            if m in (3, 6, 9, 12):
                out.append(_ev(_ultima_sexta(a, m), f"Vencimento trimestral de opções de {moeda} (Deribit)", "vencimento",
                               "mercado", "media", "regra Deribit: última sexta do trimestre", hora="05:00 (Brasília)"))
    if moeda == "BTC":
        def altura():
            r = http.get("https://mempool.space/api/blocks/tip/height", timeout=20)
            r.raise_for_status()
            return int(r.text)

        h = cache.memo("btc_altura", 6, altura)
        if h:
            faltam = 210_000 - h % 210_000
            d = hoje + timedelta(minutes=10 * faltam)
            out.append(_ev(d, "Halving do Bitcoin (estimado)", "halving", "mercado", "alta", "mempool.space",
                           f"faltam {faltam:,} blocos (~10 min cada)".replace(",", "."), estimado=True))
    return out


# ------------------------------------------------------------------ montagem
def proximos(ativo: Ativo, hoje: date | None = None, janela: int = JANELA_DIAS) -> dict:
    hoje = hoje or date.today()
    fontes = [("do ativo", lambda: do_ativo(ativo)), ("FOMC", fomc), ("CPI", cpi)]
    if ativo.eh_cripto:
        fontes.append(("cripto", lambda: cripto(ativo, hoje)))
    elif not (ativo.eh_b3 or ativo.eh_cambio):   # feriado da NYSE, vencimento de opções e IPOs: só bolsa dos EUA
        fontes += [("feriados NYSE", feriados_nyse), ("vencimentos", lambda: vencimentos_opcoes(hoje)),
                   ("IPOs", lambda: ipos(hoje))]
    todos, avisos = [], []
    for nome, f in fontes:
        try:
            todos += f()
        except Exception as e:  # noqa: BLE001 — fonte fora não derruba a caixa
            avisos.append(f"{nome}: {type(e).__name__}")
    out = []
    for e in todos:
        dias = (date.fromisoformat(e["data"]) - hoje).days
        if 0 <= dias <= janela:
            e["dias_restantes"] = dias
            d = date.fromisoformat(e["data"])
            e["data_br"] = f"{d.day:02d}/{_MESES_PT[d.month]}"
            out.append(e)
    peso = {"alta": 0, "media": 1, "baixa": 2}
    out.sort(key=lambda e: (e["dias_restantes"], e["escopo"] != "ativo", peso[e["importancia"]]))
    return {"janela_dias": janela, "hoje": hoje.isoformat(), "eventos": out, "avisos": avisos}


# ------------------------------------------------------------------ eventos que JÁ aconteceram (resumo pós-evento)
def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _momento_ny(ts: pd.Timestamp, b3: bool = False) -> str | None:
    """Na hora local da bolsa: NY abre 9h30 e fecha 16h; a B3 abre 10h e fecha 17h/18h (sessão 29)."""
    if (ts.hour, ts.minute) == (0, 0):
        return None
    if (ts.hour, ts.minute) < ((10, 0) if b3 else (9, 30)):
        return "antes_abertura"
    return "apos_fechamento" if ts.hour >= (17 if b3 else 16) else "durante"


def historico_balancos(ativo: Ativo, n: int = 12) -> list[dict]:
    """Balanços JÁ divulgados, do mais recente ao mais antigo, com LPA esperado × reportado."""
    if ativo.eh_cripto or ativo.eh_cambio or ativo.classe == "indice":
        return []
    t = ativo.ticker

    def baixar():
        ed = yf.Ticker(t).get_earnings_dates(limit=n + 4)
        out = []
        for ts, r in (ed.iterrows() if ed is not None else []):
            rep = _num(r.get("Reported EPS"))
            if rep is None:
                continue
            ts = pd.Timestamp(ts)
            ny = ts.tz_convert(ativo.fuso) if ts.tzinfo else ts
            out.append({"data": ny.date().isoformat(), "momento": _momento_ny(ny, ativo.eh_b3), "lpa_estimado": _num(r.get("EPS Estimate")),
                        "lpa_reportado": rep, "surpresa_pct": _num(r.get("Surprise(%)"))})
        return sorted(out, key=lambda x: x["data"], reverse=True)[:n]

    return cache.memo(f"balancos_hist_{t}", 12, baixar) or []


def dividendos(ativo: Ativo) -> pd.Series:
    """Datas-ex (dia no fuso da bolsa: NY, ou São Paulo na B3 — a meia-noite de São Paulo em NY cai no dia anterior)
    e valor por ação."""
    if ativo.eh_cripto or ativo.eh_cambio or ativo.classe == "indice":
        return pd.Series(dtype=float)

    def baixar():
        dv = yf.Ticker(ativo.ticker).dividends
        if dv is None or dv.empty:
            return pd.Series(dtype=float)
        idx = pd.DatetimeIndex(dv.index)
        idx = idx.tz_convert(ativo.fuso).tz_localize(None) if idx.tz is not None else idx
        return pd.Series(dv.to_numpy(float), index=idx.normalize())

    s = cache.memo(f"dividendos_{ativo.ticker}", 12, baixar)
    return s if s is not None else pd.Series(dtype=float)


def decisao_fomc(dia: date) -> dict | None:
    """Teto/piso da meta antes e depois (a nova meta vale no dia SEGUINTE). None se o FRED ainda não tem."""
    teto, piso = fred.serie("DFEDTARU").dropna(), fred.serie("DFEDTARL").dropna()
    d = pd.Timestamp(dia)
    antes, depois = teto[teto.index < d], teto[teto.index >= d + pd.Timedelta(days=1)]
    piso_depois = piso[piso.index >= d + pd.Timedelta(days=1)]
    if antes.empty or depois.empty or piso_depois.empty:
        return None
    t0, t1 = float(antes.iloc[-1]), float(depois.iloc[0])
    var = round(t1 - t0, 4)
    return {"teto_antes": t0, "teto_depois": t1, "piso_depois": float(piso_depois.iloc[0]), "variacao_pp": var,
            "decisao": "subiu" if var > 0 else "cortou" if var < 0 else "manteve"}


def resultado_cpi(mes_ref: str) -> dict | None:
    """Inflação do mês de referência ("October 2026") pelo FRED: 12 meses e no mês, cheia e núcleo."""
    try:
        mes = pd.Timestamp(datetime.strptime(mes_ref.strip(), "%B %Y"))
    except ValueError:
        return None
    cheio, nucleo = fred.serie("CPIAUCSL"), fred.serie("CPILFESL")

    def var(s: pd.Series, meses: int) -> float | None:
        a, b = _num(s.get(mes)), _num(s.get(mes - pd.DateOffset(months=meses)))
        return (a / b - 1) * 100 if a is not None and b else None

    r = {"mes_ref": mes.strftime("%Y-%m"), "inflacao_12m_pct": var(cheio, 12), "variacao_mes_pct": var(cheio, 1),
         "nucleo_12m_pct": var(nucleo, 12), "nucleo_mes_pct": var(nucleo, 1),
         "nota": "dados atuais do FRED (podem ter revisão desde a divulgação)"}
    if r["inflacao_12m_pct"] is None and r["variacao_mes_pct"] is None:
        return None
    if r["inflacao_12m_pct"] is None:  # ex.: out/2025 não foi coletado (paralisação do governo dos EUA)
        r["nota"] += "; a variação em 12 meses não fecha porque o mês-base de um ano antes está vazio no FRED"
    return r


def passados(ativo: Ativo, hoje: date | None = None, dias: int = 30) -> dict:
    """Eventos que JÁ aconteceram nos últimos `dias` (data ≤ hoje), com o resultado de cada um."""
    hoje = hoje or date.today()
    ini = hoje - timedelta(days=dias)
    eventos, avisos = [], []

    def dentro(d: date) -> bool:
        return ini <= d <= hoje

    def com(e: dict, momento: str | None, resultado: dict | None) -> dict:
        d = date.fromisoformat(e["data"])
        return {**e, "momento": momento, "resultado": resultado, "dias_desde": (hoje - d).days,
                "data_br": f"{d.day:02d}/{_MESES_PT[d.month]}"}

    def balancos():
        for b in historico_balancos(ativo):
            d = date.fromisoformat(b["data"])
            if dentro(d):
                quando = {"antes_abertura": "antes da abertura", "apos_fechamento": "após o fechamento"}.get(b["momento"] or "")
                eventos.append(com(_ev(d, f"Balanço de {ativo.ticker}", "balanco", "ativo", "alta", "Yahoo Finance", "", quando),
                                   b["momento"], {k: b[k] for k in ("lpa_estimado", "lpa_reportado", "surpresa_pct")}))

    def divs():
        for ts, v in dividendos(ativo).items():
            d = ts.date()
            if dentro(d):
                eventos.append(com(_ev(d, "Data-ex de dividendo", "dividendo", "ativo", "media", "Yahoo Finance",
                                       f"{ativo.moeda} {v:.2f} por ação".replace(".", ",")), "antes_abertura",
                                   {"valor": float(v), "moeda": ativo.moeda}))

    def juros():
        for e in fomc():
            d = date.fromisoformat(e["data"])
            if dentro(d):
                eventos.append(com(e, "durante", decisao_fomc(d)))

    def inflacao():
        for e in cpi():
            d = date.fromisoformat(e["data"])
            if dentro(d):
                eventos.append(com(e, "antes_abertura", resultado_cpi(e["detalhe"].replace("referente a ", ""))))

    def vencimentos():
        if ativo.eh_b3 or ativo.eh_cambio:   # o vencimento de opções aqui é o dos EUA (3ª sexta)
            return
        lista = cripto(ativo, ini) if ativo.eh_cripto else vencimentos_opcoes(ini, meses=2)
        for e in lista:
            if e["tipo"] == "vencimento" and dentro(date.fromisoformat(e["data"])):
                eventos.append(com(e, "durante", None))

    for nome, f in (("balanços", balancos), ("dividendos", divs), ("FOMC", juros), ("CPI", inflacao), ("vencimentos", vencimentos)):
        try:
            f()
        except Exception as e:  # noqa: BLE001 — fonte fora não derruba o resumo
            avisos.append(f"{nome}: {type(e).__name__}")
    try:
        historico_fomc = [e["data"] for e in fomc() if date.fromisoformat(e["data"]) < ini][-16:]
    except Exception:  # noqa: BLE001
        historico_fomc = []
    eventos.sort(key=lambda e: (e["data"], e["escopo"] == "ativo"), reverse=True)
    return {"hoje": hoje.isoformat(), "janela_dias": dias, "eventos": eventos, "avisos": avisos, "historico_fomc": historico_fomc}
