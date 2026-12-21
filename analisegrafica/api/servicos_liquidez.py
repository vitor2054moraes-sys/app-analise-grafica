"""Liquidez de um ativo (sessões 8, 17 e 18).

Arquivo próprio (e não mais linhas em `servicos.py`, que a revisão do ECC apontou como grande demais — achado 4.4).

- `liquidez`/`mapa_liquidez`: volume financeiro, impacto, spread e o mapa de volume por faixa de preço;
- `regioes_liquidez`/`regioes_estudo`: nós de alto volume (onde o dinheiro passou) e o que veio depois;
- `topos_fundos_iguais`/`..._estudo`: níveis tocados de novo (candidatos a stop/entrada) e o estudo contra a taxa-base.

Tudo exige volume oficial (princípio 3): câmbio e o que não tem volume na fonte respondem 422 em `_exigir_volume`.

Os ajudantes do núcleo (`ativo`, `_diario`, `_barras`, `so_fechados`, …) são chamados por `servicos.X` de propósito:
assim o monkeypatch dos testes em `servicos.ativo`/`servicos._diario` continua valendo para este módulo.
"""
from __future__ import annotations

import pandas as pd

from ..analise import liquidez as an_liq, regioes_liquidez as an_reg, topos_fundos_iguais as an_iguais
from ..ativos import Ativo, inicio_do_periodo, validar_periodo
from ..dados import precos
from . import servicos
from .servicos import AtivoNaoEncontrado, limpo, memo_ttl


def _intraday_local(t: str) -> pd.DataFrame | None:
    """Barras de 5 min na hora local da bolsa (sem fuso), no mesmo relógio do diário."""
    try:
        bruto = precos.intraday(t, "5m")
    except Exception:  # noqa: BLE001
        return None
    if bruto is None or bruto.empty:
        return None
    x = bruto.copy()
    x.index = x.index.tz_localize(None)
    return x


@memo_ttl(900)
def liquidez(texto: str) -> dict:
    """Medidas de liquidez nos 7 períodos (candles fechados) + histórico móvel de 21 pregões."""
    a = servicos.ativo(texto)
    servicos._exigir_volume(a, "a liquidez por volume (financeiro, capacidade, impacto)")
    d = servicos.so_fechados(servicos._diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    intra = _intraday_local(a.ticker)
    por_periodo = {}
    if intra is not None:
        dia = intra.index.normalize()
        for p in ("1d", "1s"):
            ini = inicio_do_periodo(d.index[-1], p)
            por_periodo[p] = intra[(dia >= ini) & (dia <= d.index[-1])]
    acoes = None
    if not a.eh_cripto:
        try:
            acoes = precos.acoes_em_circulacao(a.ticker)
        except Exception:  # noqa: BLE001
            acoes = None
    periodos = an_liq.por_periodos(d, a.eh_cripto, acoes, por_periodo)
    hist = an_liq.historico(d, a.eh_cripto).dropna(how="all")
    recente = None
    if intra is not None:
        ult = intra[intra.index >= intra.index.max() - pd.Timedelta(days=30)]
        est, _ = an_liq.spread_intraday(ult)
        if est:
            recente = {**est, "inicio": ult.index.min().strftime("%Y-%m-%d"), "fim": ult.index.max().strftime("%Y-%m-%d")}
    return limpo({
        "ticker": a.ticker, "classe": a.classe, "volume_em_dolar": a.eh_cripto, "acoes_circulacao": acoes,
        "ultimo_fechamento": d.index[-1].strftime("%Y-%m-%d"), "periodos": periodos,
        "historico": [{"time": servicos._segundos(i), "financeiro": f, "impacto": im, "spread": sp}
                      for i, f, im, sp in zip(hist.index, hist["financeiro_mediano"], hist["impacto_amihud"], hist["spread"])],
        "spread_recente": recente,
        "nota": ("Volume financeiro: ações = volume × preço típico; cripto = volume do Yahoo, que já vem em dólares "
                 "(soma de várias corretoras). Impacto de Amihud: quanto o preço anda, em média, para cada US$ 1 milhão "
                 "negociado. Spread estimado (Abdi-Ranaldo) só com máxima, mínima e fechamento: em ativos muito "
                 "líquidos ele fica abaixo do ruído da medida e aparece como \"abaixo de X%\"."),
    })


@memo_ttl(300)
def mapa_liquidez(texto: str, periodo: str) -> dict:
    """Volume negociado (US$) por faixa de preço ao longo do tempo, nas mesmas barras do gráfico."""
    a = servicos.ativo(texto)
    servicos._exigir_volume(a, "o mapa de liquidez")
    validar_periodo(periodo)
    df = servicos._barras(a.ticker, periodo)
    if df is None or df.empty:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem barras para {periodo}")
    intraday = periodo in ("1d", "1s", "1m")
    m = an_liq.mapa_volume(df.assign(volume=an_liq.financeiro(df, a.eh_cripto)), n_faixas=40, n_colunas=60)
    if m is None:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem volume para montar o mapa")
    for c in m["colunas"]:
        c["inicio"], c["fim"] = servicos._tempo(c["inicio"], intraday), servicos._tempo(c["fim"], intraday)
    return limpo({"ticker": a.ticker, "periodo": periodo, "intervalo": precos.BARRAS_GRAFICO[periodo][0],
                  "intraday": intraday, "ultimo": float(df["close"].iloc[-1]), **m})


# ------------------------------------------------------------------ regiões de liquidez (sessão 17)
NOTA_REGIOES = (
    "Perfil = o dinheiro negociado em cada pregão fechado da janela, espalhado entre a mínima e a máxima do dia "
    f"({an_reg.N_FAIXAS} faixas de preço; sem negócio a negócio, é a aproximação padrão). Região = pico do perfil "
    "(nó de alto volume), até onde o volume cai à metade; vazio = trecho entre duas regiões com menos da metade do "
    "volume médio por faixa. As regiões mudam conforme a janela anda. Para ações dos EUA não há livro de ofertas "
    "grátis: a região vem do que JÁ negociou, não de ordens paradas. Descreve onde o dinheiro passou; não diz o que fazer.")


def _diario_financeiro(a: Ativo) -> pd.DataFrame:
    """Pregões FECHADOS com `volume` em dinheiro (ações: volume × preço típico; cripto: o do Yahoo, já em US$)."""
    d = servicos.so_fechados(servicos._diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    return d.assign(volume=an_liq.financeiro(d, a.eh_cripto))


@memo_ttl(900)
def regioes_liquidez(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """Regiões de negociação (nós de alto volume) e vazios da janela, com onde o último fechamento está."""
    a = servicos.ativo(texto)
    servicos._exigir_volume(a, "a região de liquidez (perfil de volume)")
    w = an_reg.n_barras(meses, a.eh_cripto)
    d = _diario_financeiro(a)
    if len(d) < w:
        raise AtivoNaoEncontrado(f"{a.ticker}: só {len(d)} pregões de histórico (a janela pede {w})")
    jan = d.iloc[-w:]
    r = an_reg.regioes_de(jan)
    if r is None:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem volume para montar o perfil")
    return limpo({"ticker": a.ticker, "meses": meses, "janela_barras": w, "volume_em_dolar": a.eh_cripto,
                  "inicio": jan.index[0].strftime("%Y-%m-%d"), "fim": jan.index[-1].strftime("%Y-%m-%d"),
                  "inicio_ts": servicos._segundos(jan.index[0]), **r, "nota": NOTA_REGIOES})


@memo_ttl(6 * 3600, velho_max=24 * 3600)   # o histórico de 10 anos muda uma barra por dia; o cálculo leva segundos
def regioes_estudo(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """O que aconteceu depois de chegar às regiões e aos vazios, em 10 anos, contra um nível qualquer do perfil."""
    a = servicos.ativo(texto)
    servicos._exigir_volume(a, "o estudo das regiões de liquidez")
    w = an_reg.n_barras(meses, a.eh_cripto)
    d = _diario_financeiro(a)
    if len(d) < w + an_reg.HORIZONTE + 30:
        raise AtivoNaoEncontrado(f"{a.ticker}: histórico curto demais para o teste ({len(d)} pregões)")
    e = an_reg.estudo(d, w)
    for k in ("inicio", "fim"):
        e[k] = e[k].strftime("%Y-%m-%d") if e[k] is not None else None
    return limpo({"ticker": a.ticker, "meses": meses, **e})


# ------------------------------------------------------------------ topos e fundos iguais (sessão 18)
_TOL_IGUAIS = f"{an_iguais.TOL_ATR:g}".replace(".", ",")   # número em português na tela
NOTA_IGUAIS = (
    f"Topo (fundo) = pivô de {an_iguais.PIVO_K} pregões de cada lado, conhecido só {an_iguais.PIVO_K} pregões depois. "
    f"Iguais = um topo novo ABAIXO de um topo ainda não alcançado, a no máximo {_TOL_IGUAIS} ATR(14) dele e a pelo "
    f"menos {an_iguais.MIN_SEP} pregões — o preço voltou ao mesmo lugar e não passou (fundos: o espelho). A leitura corrente é "
    "que logo além deles se juntam ordens de stop e de entrada na rompida, mas onde as ordens estão de fato não é público: "
    "são regiões CANDIDATAS. Um nível vale até ser tocado ou até passar a janela sem toque. Descreve; não diz o que fazer.")


def _iguais_saida(x: dict) -> dict:
    """Datas de pregão em texto e em segundos (o gráfico posiciona pelo tempo)."""
    out = {k: v for k, v in x.items() if k not in ("pivos", "formado_em", "tocado_em")}
    out["pivos"] = [{"data": p["quando"].strftime("%Y-%m-%d"), "ts": servicos._segundos(p["quando"]), "preco": p["preco"]}
                    for p in x["pivos"]]
    out["formado_em"] = x["formado_em"].strftime("%Y-%m-%d")
    if "tocado_em" in x:
        out["tocado_em"], out["tocado_ts"] = x["tocado_em"].strftime("%Y-%m-%d"), servicos._segundos(x["tocado_em"])
    return out


@memo_ttl(900)
def topos_fundos_iguais(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """Topos e fundos iguais de pé (ainda não tocados) e os tocados dentro da janela, com onde o último fechamento está."""
    a = servicos.ativo(texto)
    w = an_reg.n_barras(meses, a.eh_cripto)
    d = servicos.so_fechados(servicos._diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    if len(d) < w:
        raise AtivoNaoEncontrado(f"{a.ticker}: só {len(d)} pregões de histórico (a janela pede {w})")
    r = an_iguais.niveis_de(d, w)
    return limpo({"ticker": a.ticker, "meses": meses, "janela_barras": w, "fim": d.index[-1].strftime("%Y-%m-%d"),
                  "preco": r["preco"], "atr": r["atr"], "de_pe": [_iguais_saida(x) for x in r["de_pe"]],
                  "tocados": [_iguais_saida(x) for x in r["tocados"]], "pivo_k": an_iguais.PIVO_K,
                  "tol_atr": an_iguais.TOL_ATR, "nota": NOTA_IGUAIS})


@memo_ttl(6 * 3600, velho_max=24 * 3600)   # 10 anos de pregões; muda uma barra por dia
def topos_fundos_iguais_estudo(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """O que aconteceu depois de chegar a topos e fundos iguais (10 anos), contra um nível qualquer e um pivô isolado."""
    a = servicos.ativo(texto)
    w = an_reg.n_barras(meses, a.eh_cripto)
    d = servicos.so_fechados(servicos._diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    if len(d) < w + an_reg.HORIZONTE + 30:
        raise AtivoNaoEncontrado(f"{a.ticker}: histórico curto demais para o teste ({len(d)} pregões)")
    e = an_iguais.estudo(d, w)
    for k in ("inicio", "fim"):
        e[k] = e[k].strftime("%Y-%m-%d") if e[k] is not None else None
    return limpo({"ticker": a.ticker, "meses": meses, **e})
