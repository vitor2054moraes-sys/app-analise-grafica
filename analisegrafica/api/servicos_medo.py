"""Medo × ganância de um ativo (sessões 36 e 38).

Arquivo próprio (e não mais linhas em `servicos.py`, que a revisão do ECC apontou como grande demais — achado 4.4).

- `medo`: o retrato de agora na página do ativo (componentes, histórico e a leitura do dia);
- `medo_diario`/`medo_carteira`: o índice de cada FECHAMENTO (a linha do tempo do ativo e a tabela da carteira);
- `medo_estudo`/`medo_estudo_carteira`: o que aconteceu DEPOIS das entradas em medo extremo ou ganância extrema.

Falha isolada (princípio 6): uma fonte fora deixa só o item dela com aviso; um ativo sem histórico não derruba os
outros da carteira.

Os ajudantes do núcleo (`ativo`, `_diario`, `so_fechados`) são chamados por `servicos.X` de propósito: assim o
monkeypatch dos testes em `servicos.ativo`/`servicos._diario` continua valendo para este módulo.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .. import cache
from ..acesso import carteira as ac_carteira
from ..analise import medo as an_medo
from ..dados import finra, mercado, opcoes
from . import servicos
from .servicos import ANOS, limpo, memo_ttl


@memo_ttl(900)
def medo(texto: str) -> dict:
    a = servicos.ativo(texto)
    d = servicos._diario(a.ticker)
    avisos = []

    def tentar(nome, f):
        try:
            return f()
        except Exception as e:  # noqa: BLE001
            avisos.append(f"{nome}: {type(e).__name__}")
            return None

    vix = vix3m = None
    if not (a.eh_b3 or a.sem_volume):   # VIX é o medo da bolsa dos EUA; na B3 e no câmbio, só os do próprio ativo
        vix = tentar("VIX", lambda: mercado.serie_fechamento("^VIX", ANOS))
        vix3m = tentar("VIX3M", lambda: mercado.serie_fechamento("^VIX3M", ANOS))
    op = iv = fin = fng = dv = None
    if a.tem_opcoes_listadas:
        preco = float(d["close"].iloc[-1])
        op = tentar("opções", lambda: opcoes.fluxo(a.ticker, preco))
        cadeia = cache.ler(f"opcoes_{a.ticker}")  # cadeia bruta gravada por opcoes.fluxo
        iv = tentar("vol. implícita", lambda: an_medo.iv_atm_30d(cadeia, preco))
        fin = tentar("FINRA", lambda: finra.volume_vendido(a.ticker, 30))
    if a.eh_cripto:
        fng = tentar("Fear & Greed cripto", mercado.medo_ganancia_cripto)
        dv = tentar("DVOL", lambda: mercado.dvol(a.ticker.split("-")[0]))
    comps = an_medo.componentes(d, a.dias_ano, opcoes=op, iv_atm=iv, finra=fin, vix=vix, vix3m=vix3m,
                                fng_cripto=fng, dvol=dv)
    hist = an_medo.historico(d, a.dias_ano, vix=vix, fng_cripto=fng)
    return limpo({"ticker": a.ticker, "indice": an_medo.indice(comps), "componentes": comps, "historico": hist,
                  "diario": an_medo.leitura(an_medo.serie_diaria(servicos.so_fechados(d, a), a.dias_ano, vix=vix,
                                                                 fng_cripto=fng)),
                  "faixas": [{"ate": lim, "nome": n} for lim, n in an_medo.FAIXAS], "avisos": avisos,
                  "nota": "0 = medo extremo, 100 = ganância extrema. Média simples dos componentes disponíveis. "
                          "O histórico usa só os componentes que têm série (opções e FINRA são a foto do dia). "
                          "Leitura descritiva do humor, não sinal validado."})


# sessão 36: "escala medo × ganância por ativo na carteira" e o alerta de medo/ganância extremos
NOTA_MEDO_DIARIO = (
    "Medo × ganância diário: 0 = medo extremo, 100 = ganância extrema; abaixo de 25 = medo extremo, de 76 para cima = "
    "ganância extrema. É o índice de cada FECHAMENTO só com os componentes que têm série (momentum, distância da máxima "
    "de 52 semanas, volatilidade, fluxo estimado, VIX ou o Fear & Greed de cripto) — a linha do tempo da página do ativo; "
    "a foto do dia das opções e do FINRA fica só lá. Leitura descritiva do humor, não sinal validado nem recomendação.")


@memo_ttl(900)
def medo_diario(texto: str) -> dict:
    """O medo × ganância de cada fechamento de um ativo (carteira e alerta). Pregão aberto não entra: o valor do dia
    só existe no fechamento, e o alerta não pisca para dentro e para fora do extremo durante o pregão."""
    a = servicos.ativo(texto)
    d = servicos.so_fechados(servicos._diario(a.ticker), a)
    vix = fng = None
    if not (a.eh_b3 or a.sem_volume):   # as mesmas fontes de `medo` (a linha do tempo da página do ativo)
        try:
            vix = mercado.serie_fechamento("^VIX", ANOS)
        except Exception:  # noqa: BLE001 — sem VIX, segue com os componentes do próprio ativo
            vix = None
    if a.eh_cripto:
        try:
            fng = mercado.medo_ganancia_cripto()
        except Exception:  # noqa: BLE001
            fng = None
    serie = an_medo.serie_diaria(d, a.dias_ano, vix=vix, fng_cripto=fng)
    fech = d["close"].reindex(serie.index)
    return {"ticker": a.ticker, "serie": serie, "fechamento": fech, "leitura": an_medo.leitura(serie)}


def medo_carteira(uid: str, cid: str) -> dict:
    """A escala de cada ativo da carteira (rota própria: a tabela da carteira não espera por ela)."""
    itens = [x["ticker"] for x in ac_carteira.ver(uid, cid)["itens"]]   # confere o dono

    def um(t: str) -> tuple[str, dict]:
        try:
            return t, medo_diario(t)["leitura"]
        except Exception as e:  # noqa: BLE001 — um ativo sem histórico não derruba os outros
            return t, {"valor": None, "faixa": "Indisponível", "extremo": None, "motivo": type(e).__name__}

    with ThreadPoolExecutor(6) as ex:
        ativos = dict(ex.map(um, itens))
    return limpo({"ativos": ativos, "faixas": [{"ate": lim, "nome": n} for lim, n in an_medo.FAIXAS],
                  "nota": NOTA_MEDO_DIARIO})


# sessão 38: o que aconteceu DEPOIS das entradas em medo extremo ou ganância extrema (oferecido na sessão 36)
NOTA_ESTUDO_MEDO = (
    "Caso = o fechamento do dia em que o índice diário ENTROU no extremo (abaixo de 25 ou de 76 para cima). Retorno = o "
    "fechamento 5, 20 e 60 pregões depois. Base = o mesmo retorno a partir de um dia QUALQUER dos mesmos ativos. Teste de "
    "Mann-Whitney, correção de Benjamini-Hochberg entre as células e as duas metades do período. O índice histórico usa "
    "só os componentes com série. Descreve o passado; não é recomendação.")


def _series_medo(tickers) -> tuple[dict, list[str]]:
    """ticker → (índice diário, fechamento); quem não tem histórico vai para `fora` (não derruba os outros)."""
    def um(t: str):
        try:
            m = medo_diario(t)
            return t, (m["serie"], m["fechamento"])
        except Exception:  # noqa: BLE001
            return t, None
    with ThreadPoolExecutor(6) as ex:
        pares = list(ex.map(um, tickers))
    return {t: v for t, v in pares if v is not None}, [t for t, v in pares if v is None]


@memo_ttl(3600)
def medo_estudo(texto: str) -> dict:
    """O estudo dos extremos de UM ativo (página do ativo)."""
    a = servicos.ativo(texto)
    series, fora = _series_medo([a.ticker])
    if not series:
        raise ValueError(f"{a.ticker}: sem histórico para o índice diário de medo × ganância.")
    return limpo({"ticker": a.ticker, **an_medo.estudo_extremos(series), "nota": NOTA_ESTUDO_MEDO})


@memo_ttl(3600)
def _medo_estudo_ativos(tickers: tuple[str, ...]) -> dict:
    series, fora = _series_medo(tickers)
    return limpo({**an_medo.estudo_extremos(series), "fora": fora, "nota": NOTA_ESTUDO_MEDO})


def medo_estudo_carteira(uid: str, cid: str) -> dict:
    """O estudo com os ativos da carteira JUNTOS (mais casos; no máximo 3 por semana). Confere o dono antes."""
    itens = tuple(sorted({x["ticker"] for x in ac_carteira.ver(uid, cid)["itens"]}))
    return _medo_estudo_ativos(itens)
