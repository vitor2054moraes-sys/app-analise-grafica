"""Coleta de notícias: Google Notícias (RSS) + Yahoo Finance.

Só a manchete, data/hora e fonte — a análise (sentimento e se a notícia
"interferiu" no preço/volume) fica em analisegrafica/analise/noticias.py.
"""
from __future__ import annotations

import re
import urllib.parse
from datetime import date, timedelta

import feedparser
import pandas as pd
import yfinance as yf

from .. import cache
from . import http

UA = "Mozilla/5.0 (analise-grafica; leitor RSS)"


def _limpa_titulo(t: str) -> str:
    return re.sub(r"\s+-\s+[^-]{2,60}$", "", t or "").strip()


def _google(consulta: str, dias: int, b3: bool) -> list[dict]:
    q = urllib.parse.quote(f"{consulta} when:{dias}d")
    loc = "hl=pt-BR&gl=BR&ceid=BR:pt-419" if b3 else "hl=en-US&gl=US&ceid=US:en"
    url = f"https://news.google.com/rss/search?q={q}&{loc}"
    try:
        r = http.get(url, timeout=30, headers={"User-Agent": UA})
        feed = feedparser.parse(r.content)
    except Exception:
        return []
    itens = []
    for e in feed.entries:
        if not getattr(e, "published_parsed", None):
            continue
        itens.append(
            {
                "data": pd.Timestamp(*e.published_parsed[:6], tz="UTC"),
                "titulo": _limpa_titulo(e.title),
                "fonte": getattr(getattr(e, "source", None), "title", "") or "",
                "link": e.link,
                "origem": "Google Notícias",
                "idioma": "pt" if b3 else "en",
            }
        )
    return itens


def _yahoo(ticker: str) -> list[dict]:
    try:
        noticias = yf.Ticker(ticker).news or []
    except Exception:
        return []
    itens = []
    for n in noticias:
        c = n.get("content", n)
        if not c.get("pubDate"):
            continue
        prov = c.get("provider") or {}
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or ""
        itens.append(
            {
                "data": pd.Timestamp(c["pubDate"]).tz_convert("UTC"),
                "titulo": c.get("title", ""),
                "fonte": prov.get("displayName", ""),
                "link": url,
                "origem": "Yahoo Finance",
                "idioma": "en",
            }
        )
    return itens


def coletar(ticker: str, nome: str, dias: int, b3: bool) -> pd.DataFrame:
    base = ticker.upper().replace(".SA", "")
    consulta = f'"{nome}" OR {base}' if nome and nome.upper() != base else base
    if not b3:
        consulta = f'"{nome}" stock OR {base} stock' if nome else f"{base} stock"

    def baixar():
        itens = _google(consulta, dias, b3) + _yahoo(ticker)
        if not itens:
            return pd.DataFrame(columns=["data", "titulo", "fonte", "link", "origem", "idioma"])
        df = pd.DataFrame(itens)
        df["chave"] = df["titulo"].str.lower().str.replace(r"\W+", "", regex=True).str[:80]
        df = df.drop_duplicates("chave").drop(columns="chave")
        return df.sort_values("data", ascending=False).reset_index(drop=True)

    return cache.memo(f"noticias_{ticker}_{dias}", 3, baixar)


def janela(consulta: str, inicio: date, fim: date, maximo: int = 8) -> list[dict]:
    """Manchetes do Google Notícias entre `inicio` e `fim` (inclusive), para o resumo pós-evento."""
    q = urllib.parse.quote(f"{consulta} after:{inicio.isoformat()} before:{(fim + timedelta(days=1)).isoformat()}")
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"

    def baixar():
        r = http.get(url, timeout=30, headers={"User-Agent": UA})
        r.raise_for_status()
        feed = feedparser.parse(r.content)
        itens, vistos = [], set()
        for e in feed.entries:
            if not getattr(e, "published_parsed", None):
                continue
            titulo = _limpa_titulo(e.title)
            chave = re.sub(r"\W+", "", titulo.lower())[:80]
            link = getattr(e, "link", "") or ""
            if chave in vistos or not re.match(r"^https?://", link, re.I):  # feed externo: só links http(s)
                continue
            vistos.add(chave)
            itens.append({"data": pd.Timestamp(*e.published_parsed[:6], tz="UTC").isoformat(), "titulo": titulo,
                          "fonte": getattr(getattr(e, "source", None), "title", "") or "", "link": link,
                          "origem": "Google Notícias", "idioma": "en"})
        return sorted(itens, key=lambda x: x["data"], reverse=True)

    chave = re.sub(r"[^A-Za-z0-9]+", "_", consulta)[:40]
    return (cache.memo(f"noticias_janela_{chave}_{inicio}_{fim}", 6, baixar) or [])[:maximo]
