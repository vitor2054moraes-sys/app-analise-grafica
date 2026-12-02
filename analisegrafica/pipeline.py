"""Orquestra a análise completa de um ticker.

Cada etapa roda isolada: se uma fonte falhar (sem internet, Yahoo fora, CVM
sem o mês), o restante continua e o problema vai para `avisos`.
"""
from __future__ import annotations

import traceback
from datetime import datetime

import numpy as np
import pandas as pd

from . import config
from .analise import exaustao, fluxo, movimento, noticias as an_noticias, probabilidade, qualidade, regimes, universo, vpin
from .dados import finra, insiders_cvm, insiders_eua, noticias as dd_noticias, opcoes, precos


def _etapa(R: dict, nome: str, func, *a, **k):
    try:
        return func(*a, **k)
    except Exception as e:  # noqa: BLE001 — queremos seguir com as outras etapas
        R["avisos"].append(f"{nome}: {type(e).__name__}: {e}")
        if R.get("_debug"):
            traceback.print_exc()
        return None


def _nome_busca(ticker: str, info: dict, cfg: dict) -> str:
    if ticker in cfg.get("nomes", {}):
        return cfg["nomes"][ticker]
    curto = (info.get("nome_curto") or info.get("nome") or "").strip()
    if not curto or curto.upper() == ticker.upper():
        return ""
    primeira = curto.replace(",", " ").split()[0]
    return primeira.title() if len(primeira) >= 3 else curto


def analisar(ticker: str, cfg: dict | None = None, noticias: bool = True, finra_on: bool = True, debug: bool = False) -> dict:
    cfg = cfg or config.carregar()
    g = cfg["geral"]
    ticker = ticker.upper()
    b3 = config.eh_b3(ticker)
    R: dict = {"ticker": ticker, "b3": b3, "gerado_em": datetime.now(), "avisos": [], "_debug": debug, "cfg": cfg}
    R["info"] = _etapa(R, "info", precos.info, ticker) or {"nome": ticker, "moeda": ""}

    # ---------------- dados brutos
    bruto = precos.diario(ticker, g["anos_historico"])
    if bruto is None or len(bruto) < 260:
        raise RuntimeError(f"{ticker}: histórico diário insuficiente ({0 if bruto is None else len(bruto)} pregões)")
    intra = {iv: _etapa(R, f"intraday {iv}", precos.intraday, ticker, iv) for iv in ("1m", "5m", "60m")}

    # ---------------- qualidade: intraday x volume oficial
    R["qualidade"] = {}
    susp_todos = []
    vol_hoje = _etapa(R, "volume oficial recente", precos.volume_oficial_recente, ticker)
    vol_ref = bruto["volume"].copy()
    if vol_hoje is not None and len(vol_hoje):
        vol_ref = pd.concat([vol_ref, vol_hoje[~vol_hoje.index.isin(vol_ref.index)]]).sort_index()
    for iv, bruto_i in intra.items():
        if bruto_i is None or bruto_i.empty:
            continue
        intra[iv], susp, R["qualidade"][iv] = qualidade.reconciliar(bruto_i, vol_ref, iv)
        if len(susp):
            susp_todos.append(susp.assign(intervalo=iv))
    i1, i5, i60 = intra["1m"], intra["5m"], intra["60m"]
    R["prints_suspeitos"] = pd.concat(susp_todos) if susp_todos else pd.DataFrame()
    if len(R["prints_suspeitos"]):
        R["avisos"].append(
            f"qualidade: {len(R['prints_suspeitos'])} barras intraday com volume incompatível com o oficial foram neutralizadas (ver tabela de prints suspeitos)"
        )
    bruto, dias_extra = qualidade.completar_diario(bruto, i5 if i5 is not None and len(i5) else i1, vol_ref)
    R["dias_do_intraday"] = dias_extra
    tz, fecha = ("America/Sao_Paulo", 17) if b3 else ("America/New_York", 16)
    agora = pd.Timestamp.now(tz=tz)
    # durante o pregão o Yahoo já entrega o candle de hoje (ao vivo) no diário,
    # então o teste é pela data do último candle, não pela origem dele
    R["parcial"] = bruto.index.max().date() == agora.date() and agora.hour < fecha
    if R["parcial"]:
        R["avisos"].append(
            f"pregão de hoje ({agora:%d/%m}) ainda em andamento: o último candle é PARCIAL e o volume do dia está incompleto — "
            f"rode de novo após o fechamento ({fecha}h no fuso da bolsa)"
        )

    # ---------------- diário + fluxo
    d = fluxo.metricas_diarias(bruto)

    # ---------------- intraday: grandes negócios, perfil horário, VPIN
    m1 = fluxo.metricas_intraday(i1) if i1 is not None and len(i1) else pd.DataFrame()
    m5 = fluxo.metricas_intraday(i5) if i5 is not None and len(i5) else pd.DataFrame()
    m60 = fluxo.metricas_intraday(i60) if i60 is not None and len(i60) else pd.DataFrame()
    # 1 min só se o volume dele for compatível com o oficial na maioria dos dias;
    # senão (caso comum em ações dos EUA no Yahoo) usa 5 min, que vem limpo
    conf1 = R["qualidade"].get("1m")
    um_min_ok = conf1 is not None and len(conf1) and float(conf1["razao_original"].median()) <= 1.15
    base_gn = m1 if len(m1) and m1["dia"].nunique() >= 3 and um_min_ok else m5
    if len(m1) and not um_min_ok:
        R["avisos"].append(
            f"qualidade: barras de 1 min com volume {float(conf1['razao_original'].median()):.1f}x o oficial (mediana) — "
            "grandes negócios calculados em barras de 5 min"
        )
    R["intervalo_intra"] = "1 min" if base_gn is m1 else "5 min"
    R["intra"] = base_gn
    res = _etapa(R, "grandes negócios", fluxo.grandes_negocios, base_gn, cfg["grandes_negocios"])
    R["grandes"], R["episodios"] = res if res else (pd.DataFrame(), pd.DataFrame())
    R["perfil"] = _etapa(R, "perfil horário", fluxo.perfil_horario, m5 if len(m5) else base_gn)
    v = cfg["vpin"]
    R["vpin_1h"] = _etapa(R, "VPIN 1h", vpin.calcular, m60, v["buckets_por_dia_1h"], v["janela_buckets_1h"])
    R["vpin_5m"] = _etapa(R, "VPIN 5m", vpin.calcular, m5, v["buckets_por_dia_5m"], v["janela_buckets_5m"])
    if R["vpin_1h"] is not None and len(R["vpin_1h"]):
        vd = vpin.no_fechamento_diario(R["vpin_1h"])
        d = d.join(vd, how="left")
        d[["vpin", "vpin_pct"]] = d[["vpin", "vpin_pct"]].ffill(limit=3)
    else:
        d["vpin"], d["vpin_pct"] = np.nan, np.nan

    # ---------------- exaustão + probabilidades
    s, tab_div = exaustao.sinais(d)
    R["sinais"], R["divergencias"] = s, tab_div
    alvo = exaustao.alvo_reversao(d, g["horizonte_dias"], g["atr_reversao"])
    R["alvo"] = alvo
    x = exaustao.atributos(d, s)
    tab = _etapa(R, "estatística dos sinais", probabilidade.tabela_sinais, s, alvo)

    # universo de calibração (vários papéis) -> estatística com poder de verdade
    lista_u = list(dict.fromkeys(cfg["universo"]["tickers"] + [ticker]))
    U = _etapa(R, "universo", universo.montar, lista_u, g["anos_historico"], g["horizonte_dias"], g["atr_reversao"],
               g["atr_movimento"])
    R["universo"] = {"tickers": U["tickers"], "falhas": U["falhas"]} if U else {"tickers": [], "falhas": []}
    if U and tab is not None and len(U["sinais"]):
        tu = probabilidade.tabela_sinais_universo(U["sinais"])
        tab = tab.merge(tu, on="chave", how="left")
    R["tabela_sinais"] = tab
    if U and len(U["P"]):
        R["modelo"] = _etapa(R, "modelo de reversão", probabilidade.modelo_reversao, U["P"], universo.ATRIBUTOS_BASE, x,
                             ticker, g["horizonte_dias"]) or {"disponivel": False}
    else:
        R["modelo"] = {"disponivel": False}
    # movimento forte (qualquer direção): onde o fluxo mostrou vantagem (sessão 02)
    if U and len(U.get("Pm", [])):
        xm = movimento.atributos(d, s)
        R["modelo_mov"] = _etapa(R, "modelo de movimento forte", probabilidade.modelo_reversao, U["Pm"], movimento.ATRIBUTOS_MOV,
                                 xm, ticker, g["horizonte_dias"]) or {"disponivel": False}
    else:
        R["modelo_mov"] = {"disponivel": False}
    R["analogos"] = _etapa(R, "análogos", probabilidade.analogos, x[universo.ATRIBUTOS_BASE], alvo, 60, g["horizonte_dias"]) or {"disponivel": False}
    d["placar"] = exaustao.placar(s)
    if R["modelo"].get("disponivel"):
        d["p_reversao"] = R["modelo"]["serie"]
    else:
        d["p_reversao"] = np.nan

    # ---------------- regimes e tempo
    R["regime"] = _etapa(R, "regimes (HMM)", regimes.hmm, d) or {"disponivel": False}
    R["mudancas"] = _etapa(R, "mudanças estruturais", regimes.mudancas_estruturais, d) or {"disponivel": False}

    # ---------------- insiders / institucionais
    if b3:
        R["insiders"] = _etapa(R, "insiders CVM", insiders_cvm.movimentacoes, ticker)
        R["insiders_resumo"] = insiders_cvm.resumo(R["insiders"]) if R["insiders"] is not None else {"disponivel": False}
        R["institucionais"] = None
        R["opcoes"] = {"disponivel": False, "motivo": "Yahoo não fornece opções da B3"}
        R["finra"] = None
    else:
        R["insiders"] = _etapa(R, "insiders SEC", insiders_eua.transacoes, ticker)
        R["insiders_resumo"] = insiders_eua.resumo(R["insiders"]) if R["insiders"] is not None else {"disponivel": False}
        R["institucionais"] = _etapa(R, "institucionais 13F", insiders_eua.institucionais, ticker)
        R["opcoes"] = _etapa(R, "opções", opcoes.fluxo, ticker, float(d["close"].iloc[-1])) or {"disponivel": False}
        R["finra"] = _etapa(R, "FINRA short volume", finra.volume_vendido, ticker, 30) if finra_on else None

    # ---------------- notícias
    R["noticias"], R["noticias_resumo"], R["fluxo_sem_noticia"] = pd.DataFrame(), {"disponivel": False}, pd.DataFrame()
    if noticias:
        nome = _nome_busca(ticker, R["info"], cfg)
        R["nome_busca"] = nome
        brutas = _etapa(R, "coleta de notícias", dd_noticias.coletar, ticker, nome, cfg["noticias"]["dias"], b3)
        indice = _etapa(R, "índice de referência", precos.diario, config.benchmark(ticker), g["anos_historico"])
        if brutas is not None and indice is not None:
            ev = _etapa(R, "estudo de evento", an_noticias.estudo_de_evento, brutas, d, indice, b3, cfg["noticias"])
            if ev is not None:
                R["noticias"] = ev
                R["noticias_dias"] = an_noticias.por_pregao(ev)
                R["noticias_resumo"] = an_noticias.resumo(ev)
                R["fluxo_sem_noticia"] = _etapa(R, "fluxo sem notícia", an_noticias.fluxo_sem_noticia, d, ev, cfg["noticias"]["dias"])

    R["d"] = d
    R["niveis"] = niveis(d)
    from .relatorio.leitura import gerar
    R["leitura"] = gerar(R)
    return R


def niveis(d: pd.DataFrame) -> dict:
    u = d.iloc[-1]
    return {
        "preco": float(u["close"]),
        "variacao_dia": float(u["ret"]) * 100,
        "data": d.index[-1],
        "mm20": float(u["mm20"]),
        "mm50": float(u["mm50"]),
        "vwap20": float(u["vwap20"]),
        "max20": float(u["max20"]),
        "min20": float(u["min20"]),
        "atr": float(u["atr"]),
        "atr_pct": float(u["atr"] / u["close"] * 100),
        "direcao": int(u["direcao"]),
        "dias_tendencia": int(u["dias_tendencia"]),
        "extensao_atr": float(u["extensao_atr"]),
        "fluxo_5d": float(u["fluxo_5d"]),
        "fluxo_20d": float(u["fluxo_20d"]),
        "cmf": float(u["cmf"]),
        "mfi": float(u["mfi"]),
        "ifr": float(u["ifr"]),
        "vol_z": float(u["vol_z"]) if pd.notna(u["vol_z"]) else np.nan,
        "vpin_pct": float(u["vpin_pct"]) if pd.notna(u.get("vpin_pct")) else np.nan,
        "placar": int(u["placar"]),
    }
