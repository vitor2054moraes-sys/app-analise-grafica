"""Casos de uso do app: compõem `dados/` (I/O) e `analise/` (funções puras).

Regras da camada:
- nada de HTTP aqui (isso é das rotas); nada de cálculo estatístico novo
  (isso é de `analise/`);
- cada caso de uso devolve estruturas JSON-seguras (ver `limpo`);
- `memo_ttl` evita recomputar e, com uma trava POR CHAVE, impede que os
  vários painéis da tela baixem o mesmo histórico ao mesmo tempo.
"""
from __future__ import annotations

import contextvars
import functools
import logging
import math
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .. import agenda, agenda_windows, ambiente, cache, config, email_envio
from ..acesso import carteira as ac_carteira
from ..analise import anatomia as an_anatomia, backtest as bt, regras, setups as an_setups
from ..analise import capital as an_capital, comparacao as an_comparacao
from ..analise import fluxo, liquidez as an_liq, medo as an_medo, padroes as an_padroes, qualidade, risco as an_risco
from ..analise import pos_evento as an_pos, rsi as an_rsi, sopr as an_sopr, squeeze as an_sq
from ..analise import regioes_liquidez as an_reg, relatorio_carteira as an_rel
from ..analise import topos_fundos_iguais as an_iguais
from ..analise import analogos as an_ana
from ..analise import gestao_risco as an_gr
from ..relatorio import relatorio_carteira as rel_md
from ..ativos import PERIODOS, UNIVERSO_CRIPTO, Ativo, classificar, inicio_do_periodo, normalizar, validar_periodo
from ..dados import eventos as dd_eventos, finra, livro as dd_livro, mercado, noticias as dd_noticias, opcoes, precos, sec13f
from ..dados import catalogo, derivativos, onchain, seguranca
from . import protecao

CFG = config.carregar()
ANOS = 10


class AtivoNaoEncontrado(LookupError):
    pass


# ------------------------------------------------------------------ infraestrutura
def limpo(x):
    """Converte numpy/pandas em tipos JSON; NaN/inf viram None.

    Sessão 41 (auditoria ECC, achado 4.7): atalho pelos tipos EXATOS do Python antes da cadeia de `isinstance`. Num
    gráfico de 9 mil barras são ~90 mil valores, e a cadeia levava ~0,8 s; o resultado é o mesmo."""
    tipo = type(x)
    if tipo is float:
        return x if math.isfinite(x) else None
    if tipo is str or tipo is int or tipo is bool or x is None:
        return x
    if tipo is list:
        return [limpo(v) for v in x]
    if isinstance(x, dict):
        return {str(k): limpo(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [limpo(v) for v in x]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x) if np.isfinite(x) else None
    if isinstance(x, (pd.Timestamp, date)):
        return x.isoformat()
    if isinstance(x, pd.DataFrame):
        return limpo(x.to_dict("records"))
    if isinstance(x, pd.Series):
        return limpo(x.to_dict())
    return x


ULTIMO_USO = 0.0   # hora do último pedido à API (o pré-aquecimento só trabalha se o app está em uso)
_log = logging.getLogger(__name__)

# sessão 24 (revisão ECC, achado 4.2): "serve o velho e atualiza por trás" SÓ NA BORDA.
# Antes, um memo_ttl chamado DENTRO do cálculo de outro podia devolver o valor velho na hora; o de fora gravava o
# resultado como novo (relógio zerado) e o dado velho ficava mais uma validade inteira. Agora, dentro de um cálculo,
# um valor vencido é recalculado ali mesmo (o cálculo de fora já está fora da vista de quem pediu: ou é o de fundo,
# ou é a primeira vez). E cada valor carrega `dados_de` = a hora do dado MAIS ANTIGO usado nele; a API devolve a
# do mais antigo da resposta no cabeçalho `X-Analise-Dados-De`.
_pilha = threading.local()
DADOS_DA_RESPOSTA: contextvars.ContextVar[dict | None] = contextvars.ContextVar("dados_da_resposta", default=None)


def _dentro_de_calculo() -> bool:
    return bool(getattr(_pilha, "minimos", None))


def _usou_dado(dados_de: float) -> None:
    """Registra a idade de um valor usado: no cálculo que está rodando (se houver) e na resposta HTTP (se houver)."""
    minimos = getattr(_pilha, "minimos", None)
    if minimos:
        minimos[-1] = min(minimos[-1], dados_de)
    resp = DADOS_DA_RESPOSTA.get()
    if resp is not None:
        resp["min"] = min(resp.get("min", math.inf), dados_de)


def _calcular(func, args) -> tuple[float, object, float]:
    """(hora do cálculo, valor, dados_de) — dados_de = o mais antigo entre a hora do cálculo e os valores usados nele."""
    inicio = time.time()
    if not hasattr(_pilha, "minimos"):
        _pilha.minimos = []
    _pilha.minimos.append(inicio)
    try:
        v = func(*args)
    finally:
        dados_de = _pilha.minimos.pop()
    return inicio, v, min(inicio, dados_de)


# revisão ECC 4.5 e 4.9 (sessão 24): orçamento COMUM para os recálculos de fundo (cada valor vencido abria uma thread
# e todas iam ao Yahoo ao mesmo tempo — e o Yahoo recusa parte dos pedidos simultâneos) e teto de chaves por função
# (o cache em memória crescia sem limite: cada ativo, período e fórmula do Rastreador virava uma chave para sempre).
FUNDO_SIMULTANEOS = 3
_ORCAMENTO_FUNDO = threading.BoundedSemaphore(FUNDO_SIMULTANEOS)
MAX_CHAVES_PADRAO = 256


def memo_ttl(segundos: float, velho_max: float | None = None, max_chaves: int = MAX_CHAVES_PADRAO):
    """Cache em memória com validade e trava por chave (single-flight).

    Sessão 14 — "serve o velho e atualiza por trás" (stale-while-revalidate): vencida a validade, devolve NA HORA o
    último valor e recalcula em segundo plano (uma vez por chave). Só espera o cálculo se não há valor guardado ou se
    o guardado passou de `velho_max` (padrão: 12 × a validade, no mínimo 1 h). Falha no recálculo de fundo não apaga
    o valor anterior: a próxima chamada depois de `velho_max` espera e vê o erro.
    Sessão 24: isso vale só na BORDA (chamada de fora de qualquer cálculo); ver o comentário acima. No máximo
    FUNDO_SIMULTANEOS recálculos de fundo ao mesmo tempo (no app inteiro) e `max_chaves` valores por função (sai o
    calculado há mais tempo)."""
    limite = velho_max if velho_max is not None else max(12 * segundos, 3600.0)

    def deco(func):
        valores: dict = {}       # chave → (hora do cálculo, valor, dados_de)
        travas: dict = {}
        atualizando: set = set()
        geral = threading.Lock()

        def _guardar(chave, item):
            valores[chave] = item
            if len(valores) > max_chaves:
                with geral:
                    for velha, _ in sorted(valores.items(), key=lambda kv: kv[1][0])[: len(valores) - max_chaves]:
                        if velha != chave:
                            valores.pop(velha, None)
                            t = travas.get(velha)
                            if t is not None and not t.locked():
                                travas.pop(velha, None)

        def _fundo(chave, trava):
            try:
                with _ORCAMENTO_FUNDO, trava:
                    _guardar(chave, _calcular(func, chave))
            except Exception:  # noqa: BLE001 — fonte fora: fica o valor anterior
                pass
            finally:
                with geral:
                    atualizando.discard(chave)

        def _devolver(achado):
            _usou_dado(achado[2])
            return achado[1]

        @functools.wraps(func)
        def envolto(*args):
            chave = args
            with geral:
                trava = travas.setdefault(chave, threading.Lock())
            achado = valores.get(chave)
            dentro = _dentro_de_calculo()
            if achado:
                idade = time.time() - achado[0]
                if idade < segundos:
                    return _devolver(achado)
                if idade < limite and not dentro:
                    with geral:
                        disparar = chave not in atualizando
                        atualizando.add(chave)
                    if disparar:
                        threading.Thread(target=_fundo, args=(chave, trava), daemon=True, name="memo-fundo").start()
                    return _devolver(achado)
            with trava:
                achado = valores.get(chave)
                if achado and time.time() - achado[0] < segundos:
                    return _devolver(achado)
                try:
                    _guardar(chave, _calcular(func, args))
                except Exception:
                    # dentro de outro cálculo e a fonte caiu: melhor o valor velho (ainda dentro de velho_max) que
                    # derrubar o cálculo de fora inteiro — e ele leva a hora velha em `dados_de`
                    if dentro and achado and time.time() - achado[0] < limite:
                        _log.warning("%s: recálculo falhou; usando o valor de %.0f s atrás", func.__name__,
                                     time.time() - achado[0])
                        return _devolver(achado)
                    raise
                return _devolver(valores[chave])

        envolto.limpar = valores.clear
        envolto.esquecer = lambda *args: valores.pop(args, None)   # só uma chave (a agenda não limpa a de todos)
        envolto.idade = lambda *args: (time.time() - valores[args][0]) if args in valores else None
        envolto.dados_de = lambda *args: valores[args][2] if args in valores else None
        return envolto
    return deco


SEM_VOLUME_CAMBIO = "câmbio: a fonte (Yahoo) não tem volume de moedas, então {o_que} não se aplica"


def _exigir_volume(a: Ativo, o_que: str) -> None:
    """Sessão 30: o que depende de volume vira um aviso claro no câmbio (nunca um número feito de zeros)."""
    if a.sem_volume:
        raise ValueError(SEM_VOLUME_CAMBIO.format(o_que=o_que))


# ------------------------------------------------------------------ ativo
@memo_ttl(3600)
def _tipo_do_perfil(t: str) -> str:
    """O tipo pelo perfil do Yahoo. Sem perfil LEVANTA — e o erro não fica guardado (memo_ttl só guarda acerto)."""
    tipo = (precos.perfil(t) or {}).get("tipo")
    if not tipo:
        raise LookupError("sem perfil")
    return tipo


def ativo(texto: str) -> Ativo:
    """Sessão 22 (revisão ECC): o plano B (classificar pela forma do símbolo) ficava guardado 1 h — SPY virava "ação"
    e uma cripto fora da lista ganhava o calendário de Nova York. Agora só o tipo vindo do perfil é guardado."""
    t = normalizar(texto)
    try:
        tipo = _tipo_do_perfil(t)
    except Exception:  # noqa: BLE001 — sem perfil agora: classifica pelo símbolo, sem guardar
        tipo = None
    return classificar(t, tipo)


@memo_ttl(900)
def _diario(t: str) -> pd.DataFrame:
    bruto = precos.diario(t, ANOS)
    if bruto is None or len(bruto) < 30:
        raise AtivoNaoEncontrado(f"{t}: sem histórico de preços no Yahoo")
    return fluxo.metricas_diarias(bruto)


def resumo(texto: str) -> dict:
    a = ativo(texto)
    perf = precos.perfil(a.ticker) or {}
    d = _diario(a.ticker)
    try:
        cot = precos.cotacao(a.ticker)
    except Exception:  # noqa: BLE001
        cot = None
    ultimo = float(d["close"].iloc[-1])
    if not cot or abs(cot["preco"] / ultimo - 1) < 1e-4:
        # mercado fechado: o previous_close do Yahoo fica defasado; vale o diário
        cot = {"preco": ultimo, "variacao_pct": float(d["ret"].iloc[-1] * 100), "hora": (cot or {}).get("hora")}
    return limpo({
        "ticker": a.ticker, "classe": a.classe, "nome": perf.get("nome", a.ticker), "moeda": perf.get("moeda", "USD"),
        "setor": perf.get("setor", ""), "industria": perf.get("industria", ""), "bolsa": perf.get("bolsa", ""),
        "preco": cot["preco"], "variacao_pct": cot["variacao_pct"], "cotacao_em": cot.get("hora"),
        "ultimo_fechamento": d.index[-1].strftime("%Y-%m-%d"), "benchmark": a.benchmark,
        "historico_desde": d.index[0].strftime("%Y-%m-%d"),
    })


# ------------------------------------------------------------------ capital
def _intraday_limpo(a: Ativo, d: pd.DataFrame) -> tuple[pd.DataFrame | None, list[str]]:
    """Barras de 5 min reconciliadas com o volume oficial (ações); cripto sem juiz oficial."""
    avisos = []
    bruto = precos.intraday(a.ticker, "5m")
    if bruto is None or bruto.empty:
        return None, ["sem barras intraday"]
    if not a.eh_cripto:
        vol_ref = d["volume"].copy()
        try:
            vo = precos.volume_oficial_recente(a.ticker)
            if len(vo):
                vol_ref = pd.concat([vol_ref, vo[~vo.index.isin(vol_ref.index)]]).sort_index()
        except Exception:  # noqa: BLE001
            pass
        bruto, susp, _ = qualidade.reconciliar(bruto, vol_ref, "5m")
        if len(susp):
            avisos.append(f"{len(susp)} barras de 5 min com volume incompatível com o oficial foram neutralizadas")
    else:
        bruto = bruto[bruto["volume"] > 0]
    return fluxo.metricas_intraday(bruto), avisos


@memo_ttl(600)
def capital(texto: str) -> dict:
    a = ativo(texto)
    _exigir_volume(a, "o fluxo de capital (saldo comprador − vendedor estimado pelo volume)")
    d = _diario(a.ticker)
    avisos: list[str] = []
    m5 = None
    try:
        m5, av = _intraday_limpo(a, d)
        avisos += av
    except Exception as e:  # noqa: BLE001
        avisos.append(f"intraday: {type(e).__name__}: {e}")
    por_periodo = an_capital.fluxo_por_periodo(d, a.eh_cripto, m5)
    grandes = {}
    if m5 is not None and len(m5) >= 50:
        try:
            _, eps = fluxo.grandes_negocios(m5, CFG["grandes_negocios"])
            if a.eh_cripto and len(eps):
                # metricas_intraday multiplica volume × preço; em cripto o volume já é US$
                eps = eps.assign(financeiro=eps["financeiro"] / ((eps["preco_ini"] + eps["preco_fim"]) / 2))
            fim = m5.index[-1].tz_localize(None) if m5.index.tz is not None else m5.index[-1]
            grandes = an_capital.grandes_por_periodo(eps, fim)
        except Exception as e:  # noqa: BLE001
            avisos.append(f"grandes negócios: {type(e).__name__}: {e}")
    institucional: dict
    if a.eh_cripto:
        listas = {}
        for etf in a.etfs_institucionais:
            try:
                listas[etf] = an_capital.fluxo_por_periodo(_diario(etf), False)
            except Exception:  # noqa: BLE001
                continue
        institucional = {"tipo": "etfs", "etfs": a.etfs_institucionais,
                         "por_periodo": an_capital.somar_etfs(listas) if listas else [],
                         "nota": "Não existe 13F por moeda: o capital institucional em cripto entra pelos ETFs à vista. "
                                 "Fluxo dos ETFs estimado por BVC (os ETFs de BTC existem desde jan/2024; ETH desde jul/2024)."}
        # revisão ECC 2.8 (sessão 24): ETF que a fonte não devolveu agora NÃO é "sem ETF" — diz quem ficou fora
        fora = [e for e in a.etfs_institucionais if e not in listas]
        institucional["etfs_fora"] = fora
        if not a.etfs_institucionais:
            institucional["nota"] = "Sem ETF à vista desta moeda nos EUA: só o fluxo estimado da própria moeda."
        elif not listas:
            institucional["nota"] = (f"Os ETFs à vista desta moeda ({', '.join(fora)}) não responderam agora (fonte fora): "
                                     "o fluxo institucional volta quando a fonte voltar.")
        elif fora:
            institucional["nota"] += (f" Ficaram fora agora porque a fonte não respondeu: {', '.join(fora)} — o total pode "
                                      "estar menor que o real.")
    elif a.eh_b3:
        institucional = {"tipo": "nenhum", "nota": "B3: não existe o 13F (é da SEC, dos EUA). O fluxo estimado acima vem do "
                                                    "preço e do volume do próprio papel."}
    elif a.classe == "acao":
        institucional = {"tipo": "13f", **sec13f.no_ativo(a.ticker)}
        if not institucional.get("disponivel"):
            if sec13f.estado()["identificado"]:
                sec13f.TAREFA.iniciar()
            institucional["estado"] = sec13f.estado()
    else:
        institucional = {"tipo": "nenhum", "nota": "ETF/índice: o fluxo estimado acima já é o fluxo do próprio fundo."}
    return limpo({"ticker": a.ticker, "classe": a.classe, "por_periodo": por_periodo, "grandes_negocios": grandes,
                  "institucional": institucional, "avisos": avisos,
                  "metodo": "Saldo = compra − venda estimadas por BVC (preço/volume); % = saldo ÷ financeiro negociado."})


# ------------------------------------------------------------------ risco/retorno
REFERENCIAS = [("SPY", "S&P 500"), ("QQQ", "Nasdaq 100"), ("GLD", "Ouro"), ("TLT", "Tesouro longo"), ("BTC-USD", "Bitcoin")]


@memo_ttl(900)
def risco(texto: str, periodo_dd: str = "1a") -> dict:
    a = ativo(texto)
    validar_periodo(periodo_dd)
    d = _diario(a.ticker)
    fech = d["close"]
    try:
        ref = _diario(a.benchmark)["close"]
    except Exception:  # noqa: BLE001
        ref = None
    metricas = []
    for p in PERIODOS:
        x = an_risco.recortar(fech, p)
        rf = mercado.taxa_livre_de_risco(x.index[0], x.index[-1]) if len(x) else 0.0
        m = an_risco.metricas(fech, ref, rf, a.dias_ano, p)
        m["leitura"] = an_risco.leitura(m, a.ticker)
        metricas.append(m)
    comparativos = []
    for t, nome in REFERENCIAS:
        if t == a.ticker:
            continue
        try:
            fr = _diario(t)["close"]
        except Exception:  # noqa: BLE001
            continue
        dias = 365 if t.endswith("-USD") else 252
        linha = {"ticker": t, "nome": nome, "periodos": {}}
        for p in ("1m", "6m", "1a", "5a", "10a"):
            x = an_risco.recortar(fr, p)
            rf = mercado.taxa_livre_de_risco(x.index[0], x.index[-1]) if len(x) else 0.0
            m = an_risco.metricas(fr, None, rf, dias, p)
            linha["periodos"][p] = {k: m.get(k) for k in ("retorno_total", "retorno_anualizado", "volatilidade", "sharpe",
                                                          "drawdown_max", "historico_completo")}
        comparativos.append(linha)
    return limpo({"ticker": a.ticker, "benchmark": a.benchmark, "metricas": metricas, "comparativos": comparativos,
                  "drawdown": {"periodo": periodo_dd, "serie": an_risco.serie_drawdown(fech, periodo_dd)},
                  "nota": "Retornos de fechamento ajustado; risco livre = T-bill de 13 semanas (^IRX). "
                          "VaR/CVaR: perda diária histórica a 95%."})


# ------------------------------------------------------------------ medo
@memo_ttl(900)
def medo(texto: str) -> dict:
    a = ativo(texto)
    d = _diario(a.ticker)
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
                  "diario": an_medo.leitura(an_medo.serie_diaria(so_fechados(d, a), a.dias_ano, vix=vix, fng_cripto=fng)),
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
    a = ativo(texto)
    d = so_fechados(_diario(a.ticker), a)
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
    a = ativo(texto)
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

# ------------------------------------------------------------------ eventos
@memo_ttl(1800)
def eventos(texto: str) -> dict:
    a = ativo(texto)
    return limpo({"ticker": a.ticker, **dd_eventos.proximos(a)})


# ------------------------------------------------------------------ SOPR (on-chain do Bitcoin)
@memo_ttl(1800)
def sopr() -> dict:
    """SOPR, STH-SOPR e LTH-SOPR (modelo pronto da BGeometrics) + preço do BTC + estudo contra o acaso."""
    series, avisos = {}, []
    for nome in ("sopr", "sth", "lth"):
        try:
            series[nome] = onchain.serie(nome)
        except Exception as e:  # noqa: BLE001
            if nome == "sopr":
                raise AtivoNaoEncontrado(str(e)) from e
            avisos.append(f"{nome.upper()}-SOPR indisponível agora")
    preco = _diario("BTC-USD")["close"]
    res = an_sopr.analisar(preco, series["sopr"], series.get("sth"), series.get("lth"))
    ini = series["sopr"].index[0]
    linhas = {k: [{"time": _segundos(i), "value": float(v)} for i, v in s.items()] for k, s in series.items()}
    return limpo({
        **res, "series": linhas, "avisos": avisos,
        "preco": [{"time": _segundos(i), "value": float(v)} for i, v in preco[preco.index >= ini - pd.Timedelta(days=30)].items()],
        "ultimo_dado": series["sopr"].index[-1].strftime("%Y-%m-%d"),
        "fonte": "BGeometrics (bitcoin-data.com): SOPR já calculado a partir de todas as transações do Bitcoin; "
                 "o plano grátis traz ~4 anos e o app acumula o histórico a cada atualização (2× por dia).",
    })


# ------------------------------------------------------------------ tipos de ativo (barra do topo) e carteira
@memo_ttl(900)
def categoria(tipo: str) -> dict:
    catalogo.validar_tipo(tipo)
    itens = catalogo.maiores(tipo, 20)
    cot = catalogo.cotacoes([i["ticker"] for i in itens])
    if tipo in ("acoes", "reits"):
        fonte = "valor de mercado do screener da Nasdaq"
    elif tipo == "b3":   # sessão 29
        fonte = f"lista dos mais negociados da B3 (revisada em {catalogo.REVISADO_B3}); preços em R$"
    elif tipo == "moedas":   # sessão 30
        fonte = (f"pares de câmbio do Yahoo (lista revisada em {catalogo.REVISADO_MOEDAS}); o preço de cada par está na "
                 "segunda moeda (USD/BRL em reais)")
    else:
        fonte = f"lista dos maiores por {'valor de mercado' if tipo == 'criptos' else 'patrimônio'} (revisada em {catalogo.REVISADO})"
    return limpo({"tipo": tipo, "nome": catalogo.TIPOS[tipo], "fonte": fonte,
                  "itens": [{**i, **cot.get(i["ticker"].upper(), {})} for i in itens]})


@memo_ttl(3600)
def busca(texto: str, tipo: str | None = None) -> dict:
    """Com tipo marcado: primeiro o que já está entre os maiores daquele tipo, depois a busca do Yahoo — só daquele tipo."""
    itens = catalogo.buscar(texto, tipo)
    if tipo:
        try:
            locais = catalogo.filtrar_local(categoria(tipo)["itens"], texto)
        except Exception:  # noqa: BLE001 — a lista é um atalho; a busca segue sem ela
            locais = []
        vistos = {i["ticker"] for i in locais}
        itens = [{"ticker": i["ticker"], "nome": i["nome"], "tipo": tipo, "bolsa": "",
                  **({"subtipo": i["subtipo"]} if i.get("subtipo") else {})} for i in locais] + \
            [i for i in itens if i["ticker"] not in vistos]
    return {"texto": texto, "tipo": tipo, "itens": itens[:10]}


def carteira(uid: str, cid: str) -> dict:
    """Uma carteira do usuário com cotação, variação e tipo de cada ativo (o dono é conferido em acesso/carteira)."""
    c = ac_carteira.ver(uid, cid)
    tickers = [x["ticker"] for x in c["itens"]]
    cot = catalogo.cotacoes(tickers)

    def perfil(t: str) -> dict:
        try:
            return precos.perfil(t) or {}
        except Exception:  # noqa: BLE001
            return {}

    with ThreadPoolExecutor(8) as ex:
        perfis = dict(zip(tickers, ex.map(perfil, tickers)))
    itens = [{**x, "nome": perfis[x["ticker"]].get("nome", x["ticker"]), "tipo": catalogo.tipo_do_perfil(x["ticker"], perfis[x["ticker"]]),
              **cot.get(x["ticker"].upper(), {})} for x in c["itens"]]
    return limpo({**c, "itens": itens, "maximo": ac_carteira.MAXIMO})


# ------------------------------------------------------------------ depois do evento (lateral do gráfico)
SETOR_ETF = {
    "Technology": "XLK", "Financial Services": "XLF", "Healthcare": "XLV", "Consumer Cyclical": "XLY",
    "Consumer Defensive": "XLP", "Energy": "XLE", "Industrials": "XLI", "Basic Materials": "XLB",
    "Real Estate": "XLRE", "Utilities": "XLU", "Communication Services": "XLC",
}
MAX_EVENTOS_LATERAL = 6


@memo_ttl(1800)
def pos_evento(texto: str) -> dict:
    """Eventos dos últimos 30 dias: o que aconteceu, a reação (mercado × setor × própria) e o que interfere."""
    a = ativo(texto)
    hoje = date.today()
    pas = dd_eventos.passados(a, hoje, 30)
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    avisos = list(pas["avisos"])
    try:
        mercado = _diario(a.benchmark)["close"]
    except Exception:  # noqa: BLE001
        mercado = pd.Series(dtype=float)
        avisos.append("referência de mercado indisponível")
    perf = precos.perfil(a.ticker) or {}
    etf = SETOR_ETF.get(perf.get("setor", "")) if not (a.eh_cripto or a.eh_b3 or a.eh_cambio) else None   # ETFs de setor: só EUA
    setor = None
    if etf:
        try:
            setor = _diario(etf)["close"]
        except Exception:  # noqa: BLE001
            avisos.append(f"setor ({etf}) indisponível")
    nome_mercado = {"SPY": "S&P 500", "^BVSP": "Ibovespa", "DX-Y.NYB": "índice do dólar (DXY)"}.get(a.benchmark, "Bitcoin")
    sujeito = "o ativo" if a.eh_cripto else "o par" if a.eh_cambio else ("o ETF" if a.classe == "etf" else "a ação")
    balancos = dd_eventos.historico_balancos(a, 12)
    reacoes = {}
    for e in pas["eventos"]:
        reacoes[id(e)] = an_pos.pregao_de_reacao(date.fromisoformat(e["data"]), e.get("momento"), d.index)
    saida = []
    for e in pas["eventos"][:MAX_EVENTOS_LATERAL]:
        dia = reacoes[id(e)]
        if e["tipo"] == "dividendo" and dia is not None:
            anteriores = d["close"][d.index < dia]
            if len(anteriores):
                e["resultado"] = {**(e.get("resultado") or {}), "rendimento": e["resultado"]["valor"] / float(anteriores.iloc[-1])}
        r = an_pos.reacao(d, mercado, dia, setor) if dia is not None and len(mercado) else None
        dias_tip = []
        if e["tipo"] == "balanco":
            dias_tip = [an_pos.pregao_de_reacao(date.fromisoformat(b["data"]), b["momento"], d.index)
                        for b in balancos if b["data"] != e["data"]]
        elif e["tipo"] == "fomc":
            dias_tip = [an_pos.pregao_de_reacao(date.fromisoformat(x), "durante", d.index) for x in pas["historico_fomc"]]
        tip = an_pos.tipico(d, mercado, [x for x in dias_tip if x is not None], setor, r["ret_dia"] if r else None) \
            if dias_tip and len(mercado) else None
        outros = [o for o in pas["eventos"] if o is not e and dia is not None and reacoes[id(o)] == dia]
        noticias = []
        if dia is not None and (e["escopo"] == "ativo" or (r and r.get("sar") is not None and abs(r["sar"]) >= 2)):
            base = a.ticker.split("-")[0]
            nome = perf.get("nome", base)
            consulta = f'"{nome}" OR {base}' + ("" if a.eh_cripto else " stock")
            try:
                noticias = dd_noticias.janela(consulta, date.fromisoformat(e["data"]) - timedelta(days=1), dia.date(), 6)
            except Exception:  # noqa: BLE001
                avisos.append("notícias indisponíveis agora")
        resumo = an_pos.resumir(e, r, tip, outros, noticias, nome_mercado, etf, sujeito, a.eh_cripto)
        saida.append({**e, "pregao_reacao": dia.strftime("%Y-%m-%d") if dia is not None else None,
                      "time": _segundos(dia) if dia is not None else None, "reacao": r, "tipico": tip,
                      "resumo": resumo, "noticias": noticias})
    return limpo({"ticker": a.ticker, "hoje": hoje.isoformat(), "janela_dias": 30, "eventos": saida,
                  "avisos": sorted(set(avisos)), "referencia": nome_mercado, "setor_etf": etf})


# ------------------------------------------------------------------ gráfico
def _tempo(ts: pd.Timestamp, intraday: bool) -> int:
    if intraday and ts.tzinfo is not None:
        ts = ts.tz_localize(None)  # hora local da bolsa exibida como está
    return int(pd.Timestamp(ts).value // 10 ** 9)


def _tempos(indice, intraday: bool) -> list[int]:
    """`_tempo` de cada barra, de uma vez (sessão 41, achado 4.7: barra a barra, 10 mil barras intradiárias levavam
    ~0,7 s). Índice que não é de datas cai no caminho de sempre."""
    if not isinstance(indice, pd.DatetimeIndex):
        return [_tempo(i, intraday) for i in indice]
    if intraday and indice.tz is not None:
        indice = indice.tz_localize(None)
    return (indice.as_unit("ns").asi8 // 10 ** 9).tolist()


def _colunas(df: pd.DataFrame, *nomes: str) -> list[list[float]]:
    return [df[n].to_numpy(dtype=float).tolist() for n in nomes]


def _velas_volume(df: pd.DataFrame, tempos: list[int]) -> tuple[list[dict], list[dict]]:
    o, h, lo, c, v = _colunas(df, "open", "high", "low", "close", "volume")
    velas = [{"time": t, "open": a, "high": b, "low": m, "close": f} for t, a, b, m, f in zip(tempos, o, h, lo, c)]
    sobe = (df["close"] >= df["open"]).to_numpy().tolist()
    return velas, [{"time": t, "value": x, "sobe": s} for t, x, s in zip(tempos, v, sobe)]


def _linhas(medias: dict, tempos: list[int]) -> dict:
    """Cada média como pontos {time, value}, sem os NaN (o começo da janela)."""
    saida = {}
    for nome, s in medias.items():
        vals = s.to_numpy(dtype=float)
        saida[nome] = [{"time": t, "value": x} for t, x, nan in zip(tempos, vals.tolist(), np.isnan(vals).tolist())
                       if not nan]
    return saida


@memo_ttl(120, velho_max=600)   # tem intraday: no máximo 10 min de atraso
def _barras(t: str, periodo: str) -> pd.DataFrame:
    return precos.barras(t, periodo)


def grafico(texto: str, periodo: str) -> dict:
    a = ativo(texto)
    validar_periodo(periodo)
    df = _barras(a.ticker, periodo)
    if df is None or df.empty:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem barras para {periodo}")
    intraday = periodo in ("1d", "1s", "1m")
    tempos = _tempos(df.index, intraday)
    velas, volume = _velas_volume(df, tempos)
    medias = {}
    if intraday:
        tp = (df["high"] + df["low"] + df["close"]) / 3
        dia = pd.Series(df.index.date, index=df.index)
        vwap = (tp * df["volume"]).groupby(dia).cumsum() / df["volume"].groupby(dia).cumsum().replace(0, np.nan)
        medias["VWAP do dia"] = vwap
    elif periodo in ("6m", "1a"):
        full = _diario(a.ticker)["close"]
        for n in (20, 50, 200):
            medias[f"MM{n}"] = full.rolling(n, min_periods=n).mean().reindex(df.index)
    else:
        for n in (10, 40):
            medias[f"MM{n} semanas"] = df["close"].rolling(n, min_periods=n).mean()
    linhas = _linhas(medias, tempos)
    intervalo = precos.BARRAS_GRAFICO[periodo][0]
    return limpo({"ticker": a.ticker, "periodo": periodo, "intervalo": intervalo, "intraday": intraday,
                  "velas": velas, "volume": volume, "medias": linhas, "fuso": a.fuso if intraday else None})


# ------------------------------------------------------------------ gráfico completo (todo o histórico do tempo gráfico)
INTERVALOS = tuple(precos.INTERVALOS_GRAFICO)
INTRADAY = ("1m", "5m", "15m", "60m")


@memo_ttl(120, velho_max=600)
def _historico(t: str, intervalo: str) -> pd.DataFrame:
    return precos.historico_grafico(t, intervalo)


def grafico_completo(texto: str, intervalo: str) -> dict:
    """Todo o histórico disponível no tempo gráfico escolhido (o usuário rola até o começo, como no TradingView)."""
    a = ativo(texto)
    if intervalo not in INTERVALOS:
        raise ValueError(f"tempo gráfico inválido: {intervalo!r} (use {', '.join(INTERVALOS)})")
    df = _historico(a.ticker, intervalo)
    if df is None or df.empty:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem barras de {intervalo}")
    intraday = intervalo in INTRADAY
    tempos = _tempos(df.index, intraday)
    velas, volume = _velas_volume(df, tempos)
    c = df["close"]
    if intraday:
        tp = (df["high"] + df["low"] + c) / 3
        dia = pd.Series(df.index.date, index=df.index)
        medias = {"VWAP do dia": (tp * df["volume"]).groupby(dia).cumsum() / df["volume"].groupby(dia).cumsum().replace(0, np.nan)}
    elif intervalo == "1d":
        medias = {f"MM{n}": c.rolling(n, min_periods=n).mean() for n in (20, 50, 200)}
    elif intervalo == "1wk":
        medias = {f"MM{n} semanas": c.rolling(n, min_periods=n).mean() for n in (10, 40)}
    else:
        medias = {"MM12 meses": c.rolling(12, min_periods=12).mean()}
    linhas = _linhas(medias, tempos)
    return limpo({"ticker": a.ticker, "periodo": None, "intervalo": intervalo, "intraday": intraday, "completo": True,
                  "alcance": precos.INTERVALOS_GRAFICO[intervalo], "velas": velas, "volume": volume, "medias": linhas,
                  "fuso": a.fuso if intraday else None})


# ------------------------------------------------------------------ comparação com outro ativo
_DURACAO_BARRA = {"1m": pd.Timedelta(minutes=1), "5m": pd.Timedelta(minutes=5), "15m": pd.Timedelta(minutes=15),
                  "60m": pd.Timedelta(hours=1)}


def _segunda_da_semana(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return idx.normalize() - pd.to_timedelta(idx.day_of_week, unit="D")


def _inicio_do_mes(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return idx.normalize() - pd.to_timedelta(idx.day - 1, unit="D")


def _fechamentos_alinhados(df: pd.DataFrame, b: Ativo, intervalo: str) -> tuple[pd.Series, pd.Series]:
    """Fechamentos do ativo do gráfico (`df`) e do outro (`b`) no MESMO relógio — o do gráfico.

    Diário: mesmo dia (cripto perde o fim de semana). Semanal/mensal: mesma semana (segunda-feira como
    chave) ou mesmo mês, qualquer que seja a âncora do Yahoo. Intraday: o último fechamento de `b`
    (barras de 1 ou 5 min) que TERMINA dentro da barra do gráfico — assim ação × cripto e barras de
    60 min que começam em :30 × :00 ficam alinhadas; fora do pregão de `b` não há ponto.
    """
    if intervalo in _DURACAO_BARRA:
        fuso = df.index.tz
        ia = df.index.tz_localize(None)  # mesma conversão de _tempo (hora local da bolsa do gráfico)
        sa = pd.Series(df["close"].to_numpy(), index=ia)
        fino = "1m" if intervalo == "1m" else "5m"
        outro = precos.intraday(b.ticker, fino)
        if outro is None or outro.empty:
            return sa, pd.Series(dtype=float)
        ib = outro.index.tz_convert(fuso).tz_localize(None)
        dur = _DURACAO_BARRA[intervalo]
        fim = ia + dur
        if str(fuso) == "America/New_York":  # a última barra de 60 min do pregão (15:30) dura só até 16:00
            fecha = ia.normalize() + pd.Timedelta(hours=16)
            fim = fim.where(fim <= fecha, fecha)
        esq = pd.DataFrame({"fim": fim, "t": ia}).sort_values("fim")
        dir_ = pd.DataFrame({"fim_b": ib + _DURACAO_BARRA[fino], "b": outro["close"].to_numpy()}).sort_values("fim_b")
        m = pd.merge_asof(esq, dir_, left_on="fim", right_on="fim_b", direction="backward",
                          tolerance=dur - pd.Timedelta(seconds=1))
        return sa, pd.Series(m["b"].to_numpy(), index=pd.DatetimeIndex(m["t"])).dropna().sort_index()
    sa = pd.Series(df["close"].to_numpy(), index=df.index)
    db = _historico(b.ticker, intervalo)
    if db is None or db.empty:
        return sa, pd.Series(dtype=float)
    chave = {"1wk": _segunda_da_semana, "1mo": _inicio_do_mes}.get(intervalo, lambda idx: idx.normalize())
    sb = pd.Series(db["close"].to_numpy(), index=chave(db.index))
    sb = sb[~sb.index.duplicated(keep="last")]
    return sa, pd.Series(sb.reindex(chave(df.index)).to_numpy(), index=df.index).dropna()


@memo_ttl(300)
def comparar(texto: str, com: str, intervalo: str, periodo: str = "tudo") -> dict:
    """Outro ativo sobre o gráfico (todo o histórico do tempo gráfico) + se os MOVIMENTOS andam juntos
    na janela `periodo` (analise/comparacao.py)."""
    a, b = ativo(texto), ativo(com)
    if intervalo not in INTERVALOS:
        raise ValueError(f"tempo gráfico inválido: {intervalo!r}")
    if periodo != "tudo":
        validar_periodo(periodo)
    if a.ticker == b.ticker:
        raise ValueError("escolha um ativo diferente do que está no gráfico")
    df = _historico(a.ticker, intervalo)
    if df is None or df.empty:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem barras de {intervalo}")
    sa, sb = _fechamentos_alinhados(df, b, intervalo)
    if sb.empty:
        raise AtivoNaoEncontrado(f"{b.ticker}: sem preços no mesmo período do gráfico")
    al_todo = an_comparacao.alinhar(sa, sb)
    if periodo != "tudo" and len(al_todo):
        ini = inicio_do_periodo(al_todo.index[-1], periodo)
        sa_j, sb_j = sa[sa.index >= ini], sb[sb.index >= ini]
    else:
        sa_j, sb_j = sa, sb
    res = an_comparacao.analisar(sa_j, sb_j, janela=20)
    al = an_comparacao.alinhar(sa_j, sb_j)
    tempo = lambda ts: int(pd.Timestamp(ts).value // 10 ** 9)  # noqa: E731 — mesmo relógio de _tempo
    razao = al["a"] / al["b"]
    razao = razao / razao.iloc[0] * 100 if len(razao) else razao
    movel = res.pop("movel", [])
    perf = precos.perfil(b.ticker) or {}
    return limpo({
        "ticker": a.ticker, "com": b.ticker, "nome_com": perf.get("nome", b.ticker), "classe_com": b.classe,
        "periodo": periodo, "intervalo": intervalo,
        "linha": [{"time": tempo(i), "value": float(v)} for i, v in al_todo["b"].items()],
        "razao": [{"time": tempo(i), "value": float(v)} for i, v in razao.items()],
        "movel": [{"time": tempo(x["data"]), "value": x["valor"]} for x in movel],
        **res,
    })


# ------------------------------------------------------------------ padrões gráficos
def _carregar_calibracao(t: str, escala: str) -> pd.DataFrame:
    if escala == "intraday":
        return precos.intraday(t, "60m")
    d = precos.diario(t, ANOS)
    return an_padroes.semanal(d) if escala == "semanal" else d


def calibracao(universo: str, escala: str) -> dict:
    tickers = UNIVERSO_CRIPTO if universo == "cripto" else CFG["universo"]["tickers"]
    return an_padroes.calibracao_cacheada(tickers, f"{universo}_{escala}", lambda t, _e: _carregar_calibracao(t, escala))


@memo_ttl(300)
def padroes(texto: str, periodo: str) -> dict:
    a = ativo(texto)
    validar_periodo(periodo)
    df = _barras(a.ticker, periodo)
    escala = an_padroes.ESCALA_DO_PERIODO[periodo]
    calib = calibracao(a.universo, escala)
    res = an_padroes.analisar(df, periodo in ("1d", "1s", "1m"), calib)
    res["escala"] = escala
    n_ser = (calib or {}).get("n_series") or 0      # o que de fato entrou na calibração (não o tamanho da lista)
    res["universo"] = ((f"{n_ser} criptomoedas" if a.eh_cripto else f"{n_ser} ações dos EUA") if n_ser
                       else "— calibração indisponível agora (fonte fora); tente de novo em instantes")
    if escala == "intraday" and periodo != "1m":
        res["aviso_escala"] = ("Probabilidades calibradas em barras de 60 min (o gráfico está em "
                               f"{precos.BARRAS_GRAFICO[periodo][0]}): use como referência aproximada.")
    return limpo(res)


# sessões 35–36: o tempo gráfico de cada período com histórico ANTES dele (o 1 h guarda ~2 anos; 5 e 15 min, só 60 dias)
INTERVALO_CONTEXTO = {"1m": "60m", "6m": "1d", "1a": "1d", "5a": "1wk", "10a": "1wk"}
ESCALA_CALIBRACAO_CONTEXTO = {"60m": "intraday", "1d": "diario", "1wk": "semanal"}


def _carregar_contexto(t: str, intervalo: str) -> pd.DataFrame:
    """As séries da calibração do contexto: as mesmas fontes da calibração fina (diário 10 anos, semanal dele, 60 min)."""
    if intervalo == "60m":
        return precos.intraday(t, "60m")
    d = precos.diario(t, ANOS)
    return an_padroes.semanal(d) if intervalo == "1wk" else d


def calibracao_contexto(universo: str, intervalo: str, limiar: float, barras_periodo: int) -> dict | None:
    tickers = UNIVERSO_CRIPTO if universo == "cripto" else CFG["universo"]["tickers"]
    return an_padroes.calibracao_contexto_cacheada(
        tickers, f"{universo}_{intervalo}", limiar, an_padroes.barras_tipicas(barras_periodo),
        lambda t: _carregar_contexto(t, intervalo))


@memo_ttl(300)
def contexto(texto: str, periodo: str, limiar: float | None = None) -> dict:
    """A figura GRANDE que atravessa o período, com um período de barras ANTES dele (pedidos do usuário, sessões 35–36).

    Rota própria (princípio 6): trocar a escala não refaz a análise de agora, e a fonte fora vira aviso só aqui.
    Usa as MESMAS barras do gráfico completo (`_historico`): os pontos de antes do período caem em barras que o gráfico
    mostra. A proporção histórica é medida nesta escala (`calibracao_contexto`).
    """
    a = ativo(texto)
    validar_periodo(periodo)
    if limiar is not None and limiar not in an_padroes.CONTEXTO_LIMIARES:
        raise ValueError(f"escala do contexto inválida: use uma de {', '.join(f'{x:g}' for x in an_padroes.CONTEXTO_LIMIARES)}")
    intervalo = INTERVALO_CONTEXTO.get(periodo)
    if intervalo is None:
        return {"disponivel": False, "motivo": "O contexto do período existe no 1 h, no diário e no semanal (1 mês a 10 "
                                               "anos): no 5 e no 15 min a fonte guarda só 60 dias para trás."}
    df = _barras(a.ticker, periodo)
    try:
        hist = _historico(a.ticker, intervalo)
    except Exception:  # noqa: BLE001 — fonte fora: aviso só neste bloco
        hist = None
    if hist is None or hist.empty or df is None or df.empty:
        return {"disponivel": False, "motivo": "histórico anterior ao período indisponível agora; tente de novo em instantes"}
    hist = hist.loc[:df.index[-1]]                       # termina onde o período termina
    pos = int(hist.index.searchsorted(df.index[0]))      # 1ª barra do período no histórico
    if pos >= len(hist):
        return {"disponivel": False, "motivo": "o histórico não cobre o período"}
    barras_periodo = len(hist) - pos
    corte = max(0, pos - barras_periodo)                 # um período a mais, para trás
    intraday = intervalo == "60m"
    res = an_padroes.contexto(hist.iloc[corte:], pos - corte, intraday=intraday, limiar=limiar)
    if not res.get("disponivel"):
        return limpo(res)
    try:
        calib = calibracao_contexto(a.universo, intervalo, res["limiar_atr"], barras_periodo)
    except Exception:  # noqa: BLE001 — sem calibração, a leitura segue e a proporção vira aviso
        calib = None
    base = (calib or {}).get("taxa_base_sobe", 0.5)
    for f in res["figuras"]:
        f["estatistica"] = an_padroes.estatistica_texto(f["tipo"], (calib or {}).get("figuras", {}).get(f["tipo"]), base,
                                                        barreira_atr=res["metodo"]["barreira_atr"])
    res["calibracao"] = {k: (calib or {}).get(k) for k in ("taxa_base_sobe", "n_base", "n_series")}
    n_ser = (calib or {}).get("n_series") or 0
    res["escala_calibracao"] = ESCALA_CALIBRACAO_CONTEXTO[intervalo]
    res["universo"] = ((f"{n_ser} criptomoedas" if a.eh_cripto else f"{n_ser} ações dos EUA") if n_ser
                       else "— calibração indisponível agora (fonte fora); tente de novo em instantes")
    return limpo(res)


# ------------------------------------------------------------------ movimentos parecidos (sessão 19)
# outros ativos para procurar o mesmo movimento: o universo da calibração + ETFs líquidos (um pedido a mais cada, 1×/dia)
EXTRA_ANALOGOS = ["SPY", "QQQ", "IWM", "DIA", "XLF", "XLE", "XLK", "XLV", "GLD", "TLT"]
NOME_ESCALA = {"diario": "diário", "semanal": "semanal", "intraday": "60 min"}
NOTA_ANALOGOS = (
    f"Movimento = as últimas {an_ana.JANELA} barras medidas em ATRs do próprio ativo (forma e tamanho em relação à "
    f"volatilidade). Os {an_ana.K} mais parecidos vêm de todo o histórico do universo, na mesma escala, só com o desfecho já "
    f"conhecido; no máximo 1 por ativo a cada {an_ana.HORIZONTE} barras e {an_ana.MAX_POR_SEMANA} por semana entre ativos. "
    f"Desfecho = andou primeiro {an_ana.BARREIRA:g} ATR para cima ou para baixo em até {an_ana.HORIZONTE} barras (a mesma "
    f"conta das figuras). Validação: em {an_ana.N_VALIDACAO} datas do passado, a proporção dos parecidos só conta como "
    f"vantagem se tiver ordenado o que veio depois (AUC ≥ {an_ana._br(an_ana.AUC_MIN)} e acima do acaso) e se diferir da "
    "taxa-base. Movimento parecido não é garantia de desfecho parecido. Descreve; não diz o que fazer.")


def _tickers_analogos(universo: str) -> list[str]:
    return list(UNIVERSO_CRIPTO) if universo == "cripto" else list(dict.fromkeys(CFG["universo"]["tickers"] + EXTRA_ANALOGOS))


@memo_ttl(6 * 3600, velho_max=24 * 3600)
def base_analogos(universo: str, escala: str) -> an_ana.Base:
    """A base de busca do universo (uma série por ativo, na escala pedida). Um ativo fora não derruba a base."""
    series = {}
    for t in _tickers_analogos(universo):
        try:
            df = _carregar_calibracao(t, escala)
        except Exception:  # noqa: BLE001
            continue
        if df is not None and len(df) >= 120:
            series[t] = df
    from ..dados import valor_mercado as dd_vm

    pedidos = _tickers_analogos(universo)
    if len(series) < 0.8 * len(pedidos):   # base parcial não fica guardada (nem a validação feita sobre ela)
        raise dd_vm.FonteIndisponivel(f"só {len(series)} de {len(pedidos)} ativos responderam agora — tente em instantes")
    return an_ana.montar(series)


def _validacao_analogos(universo: str, escala: str, base: an_ana.Base) -> dict:
    chave = f"analogos_valid_{an_ana.VERSAO}_{universo}_{escala}_{an_ana.JANELA}_{an_ana.K}_{pd.Timestamp.today():%G%V}"
    return cache.memo(chave, 24 * 7, lambda: an_ana.validar(base))


def _serie_analogos(a: Ativo, escala: str) -> pd.DataFrame:
    if escala == "intraday":
        return precos.intraday(a.ticker, "60m")
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    return an_padroes.semanal(d) if escala == "semanal" else d


@memo_ttl(300)
def analogos(texto: str, periodo: str) -> dict:
    """Os movimentos mais parecidos com o de agora, em outros ativos e no passado do próprio, e o que veio depois."""
    a = ativo(texto)
    validar_periodo(periodo)
    escala = an_padroes.ESCALA_DO_PERIODO[periodo]
    intraday = escala == "intraday"
    base = base_analogos(a.universo, escala)
    df = _serie_analogos(a, escala)
    x = an_ana.consulta(df)
    if x is None:
        raise AtivoNaoEncontrado(f"{a.ticker}: poucas barras para medir o movimento ({len(df)})")
    if a.ticker in base.tickers:
        b, s = base, base.tickers.index(a.ticker)
    else:                       # o próprio passado também conta: junta a série do ativo à base
        b, s = base.junto(an_ana.montar({a.ticker: df})), len(base.tickers)
    hoje = int(pd.Timestamp(df.index[-1]).value)
    esc = an_ana.buscar(b, x, hoje + 1, excluir=(s, len(df) - an_ana.JANELA))
    val = _validacao_analogos(a.universo, escala, base)
    subiu, desceu, nenhum = an_ana._proporcao(b, esc)
    fmt = "%Y-%m-%d %H:%M" if intraday else "%Y-%m-%d"
    casos = []
    for i, dist in esc:
        cx = an_ana.caso(b, i, dist)
        casos.append(cx | {"inicio": cx["inicio"].strftime(fmt), "fim": cx["fim"].strftime(fmt), "depois": cx["depois"].strftime(fmt),
                           "inicio_ts": _segundos(cx["inicio"]), "fim_ts": _segundos(cx["fim"]),
                           "depois_ts": _segundos(cx["depois"]), "proprio": cx["ticker"] == a.ticker})
    c = df["close"].to_numpy(float)
    return limpo({
        "ticker": a.ticker, "periodo": periodo, "escala": escala, "escala_nome": NOME_ESCALA[escala],
        "janela": an_ana.JANELA, "horizonte": an_ana.HORIZONTE, "barreira_atr": an_ana.BARREIRA,
        "inicio": df.index[-an_ana.JANELA].strftime(fmt), "fim": df.index[-1].strftime(fmt),
        "caminho": [round(float(v), 5) for v in c[-an_ana.JANELA:] / c[-1]],
        "universo": [t for t in b.tickers], "n_ativos": len(set(b.tickers)), "n_janelas": int(len(b.T)),
        "nenhum": nenhum, **an_ana.veredito(subiu, desceu, b.taxa_base, val), "validacao": val,
        "casos": casos, "nota": NOTA_ANALOGOS,
    })


# ------------------------------------------------------------------ gestão de risco da operação (sessão 21)
NOTA_GESTAO = (
    "Tudo medido no histórico deste ativo (pregões fechados), entrando em TODO fechamento: é o que acontece com uma entrada "
    "qualquer — a taxa-base que um setup precisa bater. Os casos se sobrepõem (um por dia), então são frequências, não "
    "teste de significância. Com mínima e máxima diárias não dá para saber se o alvo ou o stop veio antes dentro do mesmo "
    "pregão: nesses casos conta o STOP. Gaps de abertura podem passar do stop (o stop sai a preço pior). O capital e o risco "
    "por operação que você digita ficam só no seu navegador. Descreve; não diz o que fazer.")


@memo_ttl(3600, velho_max=6 * 3600)
def gestao_risco(texto: str) -> dict:
    """O que a calculadora de risco precisa do histórico do ativo (toque do stop, alvo × stop, gaps, liquidez)."""
    a = ativo(texto)
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    if len(d) < 300:
        raise AtivoNaoEncontrado(f"{a.ticker}: só {len(d)} pregões de histórico (a gestão de risco pede 300)")
    m = an_gr.medir(d, a.eh_cripto)
    if a.sem_volume:   # câmbio: volume 0 na fonte (sessão 30)
        m["volume_dia_mediana"] = None
    return limpo({"ticker": a.ticker, "cripto": a.eh_cripto, "cambio": a.eh_cambio, "inicio": d.index[0].strftime("%Y-%m-%d"),
                  "fim": d.index[-1].strftime("%Y-%m-%d"), **m, "nota": NOTA_GESTAO})


# ------------------------------------------------------------------ radar de mercado
@memo_ttl(900)
def radar_fluxo() -> dict:
    linhas = []
    for t, nome, grupo in an_capital.RADAR:
        try:
            d = _diario(t)
            pp = an_capital.fluxo_por_periodo(d, t.endswith("-USD"))
        except Exception:  # noqa: BLE001
            continue
        linhas.append({"ticker": t, "nome": nome, "grupo": grupo, "por_periodo": {x["periodo"]: x for x in pp}})
    return limpo({"ativos": linhas, "periodos": PERIODOS,
                  "nota": "Fluxo estimado (BVC) em ETFs de setor/classe: saldo ÷ financeiro do período. "
                          "Não é fluxo de criação/resgate de cotas."})


def radar_13f(periodo: str) -> dict:
    est = sec13f.estado()
    if est["identificado"] and est["status"] in ("parado", "erro"):
        sec13f.TAREFA.iniciar()
    return limpo({**sec13f.radar(periodo), "estado": sec13f.estado(),
                  "gestores": sec13f.gestores()})


# ------------------------------------------------------------------ agenda da análise gráfica
def _analisar_para_agenda(ticker: str, periodo: str) -> dict:
    # a agenda quer a leitura do momento, não a de 5 min atrás — esquece SÓ este ativo e período (revisão ECC 4.10:
    # antes limpava o cache da análise de todos os ativos de todo mundo)
    padroes.esquecer(ticker, periodo)
    contexto.esquecer(ticker, periodo, None)
    res = dict(padroes(ticker, periodo))                  # cópia: o dict do cache não é mexido
    if res.get("disponivel"):
        try:
            res["contexto"] = contexto(ticker, periodo, None)   # sessão 35: o bilhete traz também o contexto do período
        except Exception:  # noqa: BLE001 — sem contexto, o bilhete sai com a leitura de agora
            pass
    return res


def _relatar_para_agenda(ag: dict) -> tuple[str, str]:
    """Agendamento de carteira (só do admin, para a carteira DELE): o relatório de condições em Markdown."""
    comparar = agenda.COMPARAR_DA_FREQUENCIA[ag["frequencia"]]
    r = relatorio_carteira(ag["usuario_id"], ag["carteira_id"], comparar, ag.get("condicoes"), ag.get("regras") or [])
    n = len(r["mudancas"])
    return rel_md.markdown(r), f"Carteira {r['carteira']['nome']}: {n} condição(ões) mudaram ({len(r['ativos'])} ativos)"


RELOGIO = agenda.Relogio(_analisar_para_agenda, relatar=_relatar_para_agenda)


def _agendamento_publico(ag: dict) -> dict:
    x = {k: v for k, v in ag.items() if k != "memoria"}
    x["descricao"] = agenda.descrever(ag)
    return x


# revisão ECC 4.10 (sessão 24): "Executar agora" roda em segundo plano e responde na hora (a análise de vários ativos
# levava minutos com o pedido HTTP aberto). A tela acompanha por `executando` na lista da agenda.
_EXECUTANDO: dict[str, dict] = {}
_FALHAS_EXECUCAO: dict[str, str] = {}
_TRAVA_EXECUTANDO = threading.Lock()


def agenda_listar() -> dict:
    with _TRAVA_EXECUTANDO:
        executando, falhas = dict(_EXECUTANDO), dict(_FALHAS_EXECUCAO)
    return limpo({"agendamentos": [_agendamento_publico(a) for a in agenda.listar()],
                  "relogio": {"rodando": RELOGIO.rodando, "ultima_volta": RELOGIO.ultima_volta, "ultimo_erro": RELOGIO.ultimo_erro},
                  "windows": agenda_windows.estado(), "fuso": "America/Sao_Paulo (Brasília)",
                  "executando": executando, "falhas_execucao": falhas})


def agenda_criar(dados: dict) -> dict:
    return limpo(_agendamento_publico(agenda.criar(dados)))


def agenda_atualizar(id_: str, dados: dict) -> dict:
    return limpo(_agendamento_publico(agenda.atualizar(id_, dados)))


def agenda_remover(id_: str) -> dict:
    agenda.remover(id_)
    return {"ok": True}


def agenda_executar(id_: str, esperar: bool = False) -> dict:
    """Começa a análise em segundo plano e devolve na hora. `esperar` (testes, linha de comando): só volta no fim."""
    if not any(a["id"] == id_ for a in agenda.listar()):
        raise LookupError("agendamento não encontrado")
    with _TRAVA_EXECUTANDO:
        if id_ in _EXECUTANDO:
            raise agenda.AgendaOcupada("esta análise já está rodando")
        _EXECUTANDO[id_] = {"desde": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")}
        _FALHAS_EXECUCAO.pop(id_, None)

    def rodar():
        try:
            agenda.executar_agora(id_, _analisar_para_agenda, relatar=_relatar_para_agenda)
        except Exception as e:  # noqa: BLE001 — vira aviso no cartão do agendamento
            _FALHAS_EXECUCAO[id_] = str(e)
        finally:
            with _TRAVA_EXECUTANDO:
                _EXECUTANDO.pop(id_, None)

    fio = threading.Thread(target=rodar, daemon=True, name=f"agenda-agora-{id_[:8]}")
    fio.start()
    if esperar:
        fio.join()
    return {"iniciado": True, "id": id_}


def agenda_criar_carteira(uid: str, dados: dict) -> dict:
    """Agenda o relatório de condições de uma carteira do PRÓPRIO admin (a de outra pessoa dá "não encontrada")."""
    cart = ac_carteira.ver(uid, dados["carteira_id"])
    conds = dados.get("condicoes")
    an_rel.condicoes(conds, dados.get("regras"))  # valida antes de agendar (422 com a explicação)
    return agenda_criar({**dados, "tipo": "carteira", "usuario_id": uid, "carteira_nome": cart["nome"],
                         "condicoes": list(an_rel.PADRAO) if conds is None else conds})


def carteira_esquecida(cid: str) -> None:
    """Carteira apagada: o agendamento dela e os relatórios guardados vão junto (LGPD: nada sobra)."""
    agenda.esquecer_carteira(cid)


def agenda_windows_definir(instalar: bool) -> dict:
    return limpo(agenda_windows.instalar() if instalar else agenda_windows.remover())


# ------------------------------------------------------------------ segurança (as 8 ferramentas)
def seguranca_fontes() -> dict:
    nota, tem, faltam = seguranca.nota_cabecalhos({**protecao.CABECALHOS, "Content-Security-Policy": protecao.CSP},
                                                  https=False)
    return limpo({**seguranca.fontes(),
                  "proprio": {"nota": nota, "presentes": tem, "ausentes": faltam,
                              "nota_texto": "HSTS não se aplica: o app roda em http://127.0.0.1 (só no seu computador)."}})


def seguranca_reauditar() -> dict:
    return limpo(seguranca.AUDITORIA.reauditar())


class MuitosPedidos(RuntimeError):
    """Limite de uso de uma rota pesada (HTTP 429)."""


_VERIFICANDO = threading.BoundedSemaphore(2)       # no máximo 2 verificações de site ao mesmo tempo (cada uma prende threads)
_VERIFICACOES: dict[str, deque] = {}
VERIFICACOES_POR_HORA = 20


def seguranca_verificar(alvo: str, uid: str = "") -> dict:
    """Sessão 22 (revisão ECC): sem limite, ~40 verificações em paralelo esgotavam as threads do app inteiro."""
    agora = time.time()
    fila = _VERIFICACOES.setdefault(uid, deque())
    while fila and fila[0] < agora - 3600:
        fila.popleft()
    if len(fila) >= VERIFICACOES_POR_HORA:
        raise MuitosPedidos(f"limite de {VERIFICACOES_POR_HORA} verificações por hora — tente mais tarde")
    if not _VERIFICANDO.acquire(blocking=False):
        raise MuitosPedidos("já há verificações em andamento — tente em instantes")
    try:
        fila.append(agora)
        return limpo(seguranca.verificar_cacheado(alvo, horas=6))
    finally:
        _VERIFICANDO.release()


# ------------------------------------------------------------------ bilhetes
_NOME_OK = re.compile(r"^[\w.\-]+\.md$")
PASTAS_BILHETES = {"sessoes": "sessoes", "pregao": "pregao", "analise": "analise_grafica", "carteiras": "relatorios_carteira"}


def _pasta_bilhetes(tipo: str) -> Path:
    if tipo not in PASTAS_BILHETES:
        raise ValueError("tipo de bilhete inválido")
    if tipo == "carteiras":  # relatórios agendados de carteira: pasta local (dado pessoal), fora do OneDrive
        return agenda.PASTA_RELATORIOS
    return CFG["_raiz"] / "bilhetes" / PASTAS_BILHETES[tipo]


def bilhetes() -> dict:
    out = {}
    for tipo in PASTAS_BILHETES:
        pasta = _pasta_bilhetes(tipo)
        itens = []
        for arq in sorted(pasta.glob("*.md"), reverse=True) if pasta.exists() else []:
            primeira = arq.read_text(encoding="utf-8").split("\n", 1)[0].lstrip("# ").strip()
            itens.append({"nome": arq.name, "titulo": primeira, "data": arq.name[:10],
                          "modificado": pd.Timestamp(arq.stat().st_mtime, unit="s").isoformat()})
        out[tipo] = itens
    return out


def bilhete(tipo: str, nome: str) -> dict:
    if not _NOME_OK.match(nome):
        raise ValueError("nome de bilhete inválido")
    arq = (_pasta_bilhetes(tipo) / nome).resolve()
    if arq.parent != _pasta_bilhetes(tipo).resolve() or not arq.exists():
        raise LookupError("bilhete não encontrado")
    return {"tipo": tipo, "nome": nome, "markdown": arq.read_text(encoding="utf-8")}


# ------------------------------------------------------------------ setups (backtest)
ESCALAS_SETUP = ("diario", "semanal")
ANOS_SETUP = (2, 5, 10)
REGRAS_EXECUCAO = [
    "O sinal é lido no fechamento do candle; a ordem vale a partir do candle seguinte.",
    "Entrada 'stop' compra quando a máxima passa o nível (com gap, na abertura); 'abertura' compra na abertura.",
    "Stop e alvo: gap além do nível executa na abertura; se os dois cabem no mesmo candle, conta o stop.",
    "Saída por sinal: na abertura seguinte. Saída por tempo: no fechamento da barra N.",
    "Uma operação por vez, 100% do capital, sem alavancagem; custo descontado na entrada e na saída.",
    "Venda = a mesma regra no preço espelhado (ex.: 'IFR(2) < 10' vira IFR(2) > 90).",
    "Vantagem só se bater a taxa-base (corrigido pelos testes juntos), nas duas metades e com lucro após custos.",
]


def custo_padrao(a: Ativo) -> float:
    """% por lado: cripto ≈ taxa de corretora (0,10%) + slippage; ações dos EUA ≈ só slippage; câmbio ≈ spread (0,03%)."""
    return 0.15 if a.eh_cripto else 0.03 if a.eh_cambio else 0.05


def _parametros_setup(a: Ativo, escala: str, anos: int, custo: float | None) -> tuple[str, int, float]:
    if escala not in ESCALAS_SETUP:
        raise ValueError(f"escala deve ser uma de {ESCALAS_SETUP}")
    if int(anos) not in ANOS_SETUP:
        raise ValueError(f"anos deve ser um de {ANOS_SETUP}")
    c = custo_padrao(a) if custo is None else float(custo)
    if not 0 <= c <= 2:
        raise ValueError("custo por lado: 0% a 2%")
    return escala, int(anos), round(c, 4)


def _periodo_aberto(rotulo: pd.Timestamp, a: Ativo, agora: pd.Timestamp | None = None) -> bool:
    """O candle cujo rótulo é `rotulo` (dia, ou fim da semana) ainda está se formando?
    Ações: até 16h10 de Nova York (B3: 18h10 de São Paulo) do dia do rótulo; cripto: até o fim do dia UTC."""
    agora = agora or pd.Timestamp.now(tz="UTC")
    if a.eh_cripto or a.eh_cambio:   # câmbio: o dia do Yahoo é o de Londres/UTC (sessão 30)
        return rotulo.normalize() >= agora.tz_convert("UTC").tz_localize(None).normalize()
    ny = agora.tz_convert(a.fuso).tz_localize(None)
    dia = rotulo.normalize()
    return dia > ny.normalize() or (dia == ny.normalize() and (ny.hour, ny.minute) < a.fechamento)


def so_fechados(df: pd.DataFrame, a: Ativo, agora: pd.Timestamp | None = None) -> pd.DataFrame:
    """Setups leem o sinal no FECHAMENTO: o candle em andamento (pregão aberto, semana ainda
    sem fechar) não entra — senão o sinal muda ao longo do dia."""
    return df.iloc[:-1] if len(df) and _periodo_aberto(df.index[-1], a, agora) else df


def _ohlc_setup(a: Ativo, escala: str, anos: int) -> tuple[pd.DataFrame, int]:
    dia = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    df = so_fechados(an_setups.reamostrar(dia, escala, a.eh_cripto), a)
    d, i0 = an_setups.janela(df, anos)
    if len(d) - i0 < 30:
        raise ValueError("histórico curto demais para esse período")
    return d, i0


@memo_ttl(900)
def _setups_avaliados(t: str, escala: str, anos: int, custo: float) -> dict:
    a = ativo(t)
    d, i0 = _ohlc_setup(a, escala, anos)
    r = an_setups.avaliar_todos(d, i0, custo / 100)
    return {"df": d, "inicio": i0, **r}


def _periodo_testado(d: pd.DataFrame, i0: int) -> dict:
    return {"de": d.index[i0].strftime("%Y-%m-%d"), "ate": d.index[-1].strftime("%Y-%m-%d"), "barras": len(d) - i0}


def setups(texto: str, escala: str = "diario", anos: int = 10, custo: float | None = None) -> dict:
    a = ativo(texto)
    escala, anos, custo = _parametros_setup(a, escala, anos, custo)
    r = _setups_avaliados(a.ticker, escala, anos, custo)
    d, i0 = r["df"], r["inicio"]
    bh = bt.buy_and_hold(d, i0)
    return limpo({
        "ticker": a.ticker, "escala": escala, "anos": anos, "custo": custo, "custo_padrao": custo_padrao(a),
        "periodo": _periodo_testado(d, i0), "n_testes": r["n_testes"], "linhas": r["linhas"],
        "buy_and_hold": {k: v for k, v in bh.items() if k != "curva"},
        "hoje": an_setups.hoje(r["linhas"], r["resultados"], d.index),
        "regras_execucao": REGRAS_EXECUCAO,
    })


def _detalhe(a: Ativo, d: pd.DataFrame, i0: int, res: dict, linha: dict, escala: str) -> dict:
    t = _tempos(d.index, False)
    bh = bt.buy_and_hold(d, i0)
    curva = res["curva"][i0:]
    ops = [bt.operacao_dict(o, d.index) | {"t_entrada": t[o.entrada_i], "t_saida": t[o.saida_i]}
           for o in res["operacoes"]]
    aberta = res["aberta"]
    if aberta:
        aberta = {**aberta, "desde": d.index[aberta["entrada_i"]].strftime("%Y-%m-%d"), "t_entrada": t[aberta["entrada_i"]]}
    return limpo({
        "ticker": a.ticker, "escala": escala, "linha": linha, "periodo": _periodo_testado(d, i0),
        "buy_and_hold": {k: v for k, v in bh.items() if k != "curva"},
        "curva": [{"time": t[i0 + k], "setup": float(v), "buy_and_hold": float(b)}
                  for k, (v, b) in enumerate(zip(curva, bh["curva"]))],
        "velas": [{"time": t[i], "open": float(o), "high": float(h), "low": float(lo), "close": float(c)}
                  for i, (o, h, lo, c) in enumerate(zip(d["open"], d["high"], d["low"], d["close"])) if i >= i0],
        "operacoes": ops, "aberta": aberta,
    })


def setup_detalhe(texto: str, id_: str, lado: str, escala: str = "diario", anos: int = 10,
                  custo: float | None = None) -> dict:
    a = ativo(texto)
    if id_ not in an_setups.POR_ID:
        raise LookupError(f"setup desconhecido: {id_}")
    if lado not in an_setups.LADOS:
        raise ValueError("lado deve ser 'compra' ou 'venda'")
    escala, anos, custo = _parametros_setup(a, escala, anos, custo)
    r = _setups_avaliados(a.ticker, escala, anos, custo)
    chave = f"{id_}:{lado}"
    linha = next(ln for ln in r["linhas"] if ln["chave"] == chave)
    s = an_setups.POR_ID[id_]
    out = _detalhe(a, r["df"], r["inicio"], r["resultados"][chave], linha, escala)
    out["setup"] = {k: s[k] for k in ("id", "nome", "autor", "familia", "descricao", "spec")}
    out["custo"], out["anos"], out["n_testes"] = custo, anos, r["n_testes"]
    return out


def setup_testar(texto: str, spec: dict, lado: str, escala: str = "diario", anos: int = 10,
                 custo: float | None = None) -> dict:
    """Laboratório: um modelo do usuário. Um teste só — sem correção, com aviso na tela."""
    a = ativo(texto)
    if lado not in an_setups.LADOS:
        raise ValueError("lado deve ser 'compra' ou 'venda'")
    escala, anos, custo = _parametros_setup(a, escala, anos, custo)
    spec = bt.validar_spec(spec)
    d, i0 = _ohlc_setup(a, escala, anos)
    res = bt.simular(d, spec, lado, custo / 100, i0)
    m = bt.metricas(res, d.index)
    teste = bt.teste_acaso(res, d, lado)
    teste["q_valor"] = teste["p_valor"]
    veredito, motivo = bt.veredito(m["operacoes"], teste["p_valor"], teste["estavel"], m["expectativa"],
                                   m["retorno_total"], corrigido=False)
    linha = {"chave": f"laboratorio:{lado}", "id": "laboratorio", "nome": "Meu modelo", "autor": "você",
             "familia": "", "lado": lado, **m, "teste": teste, "veredito": veredito, "motivo": motivo}
    out = _detalhe(a, d, i0, res, linha, escala)
    out["setup"] = {"id": "laboratorio", "nome": "Meu modelo", "autor": "você", "familia": "", "descricao": "",
                    "spec": spec}
    out["custo"], out["anos"], out["n_testes"] = custo, anos, 1
    return out


def setups_catalogo() -> dict:
    return limpo({"setups": an_setups.catalogo_publico(), "familias": an_setups.FAMILIAS,
                  "vocabulario": regras.vocabulario(), "regras_execucao": REGRAS_EXECUCAO,
                  "escalas": ESCALAS_SETUP, "anos": ANOS_SETUP})


# ------------------------------------------------------------------ liquidez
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
    a = ativo(texto)
    _exigir_volume(a, "a liquidez por volume (financeiro, capacidade, impacto)")
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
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
        "historico": [{"time": _segundos(i), "financeiro": f, "impacto": im, "spread": sp}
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
    a = ativo(texto)
    _exigir_volume(a, "o mapa de liquidez")
    validar_periodo(periodo)
    df = _barras(a.ticker, periodo)
    if df is None or df.empty:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem barras para {periodo}")
    intraday = periodo in ("1d", "1s", "1m")
    m = an_liq.mapa_volume(df.assign(volume=an_liq.financeiro(df, a.eh_cripto)), n_faixas=40, n_colunas=60)
    if m is None:
        raise AtivoNaoEncontrado(f"{a.ticker}: sem volume para montar o mapa")
    for c in m["colunas"]:
        c["inicio"], c["fim"] = _tempo(c["inicio"], intraday), _tempo(c["fim"], intraday)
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
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    return d.assign(volume=an_liq.financeiro(d, a.eh_cripto))


@memo_ttl(900)
def regioes_liquidez(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """Regiões de negociação (nós de alto volume) e vazios da janela, com onde o último fechamento está."""
    a = ativo(texto)
    _exigir_volume(a, "a região de liquidez (perfil de volume)")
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
                  "inicio_ts": _segundos(jan.index[0]), **r, "nota": NOTA_REGIOES})


@memo_ttl(6 * 3600, velho_max=24 * 3600)   # o histórico de 10 anos muda uma barra por dia; o cálculo leva segundos
def regioes_estudo(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """O que aconteceu depois de chegar às regiões e aos vazios, em 10 anos, contra um nível qualquer do perfil."""
    a = ativo(texto)
    _exigir_volume(a, "o estudo das regiões de liquidez")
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
    out["pivos"] = [{"data": p["quando"].strftime("%Y-%m-%d"), "ts": _segundos(p["quando"]), "preco": p["preco"]}
                    for p in x["pivos"]]
    out["formado_em"] = x["formado_em"].strftime("%Y-%m-%d")
    if "tocado_em" in x:
        out["tocado_em"], out["tocado_ts"] = x["tocado_em"].strftime("%Y-%m-%d"), _segundos(x["tocado_em"])
    return out


@memo_ttl(900)
def topos_fundos_iguais(texto: str, meses: int = an_reg.JANELA_PADRAO) -> dict:
    """Topos e fundos iguais de pé (ainda não tocados) e os tocados dentro da janela, com onde o último fechamento está."""
    a = ativo(texto)
    w = an_reg.n_barras(meses, a.eh_cripto)
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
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
    a = ativo(texto)
    w = an_reg.n_barras(meses, a.eh_cripto)
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    if len(d) < w + an_reg.HORIZONTE + 30:
        raise AtivoNaoEncontrado(f"{a.ticker}: histórico curto demais para o teste ({len(d)} pregões)")
    e = an_iguais.estudo(d, w)
    for k in ("inicio", "fim"):
        e[k] = e[k].strftime("%Y-%m-%d") if e[k] is not None else None
    return limpo({"ticker": a.ticker, "meses": meses, **e})


@memo_ttl(900)
def squeeze(texto: str) -> dict:
    """Possibilidade de short squeeze e de long squeeze: as condições de hoje (analise/squeeze.py)."""
    a = ativo(texto)
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    avisos = []
    if a.eh_cripto:
        try:
            fut = derivativos.futuros(a.ticker.split("-")[0])
        except Exception as e:  # noqa: BLE001
            fut = None
            avisos.append(f"mercado futuro indisponível ({type(e).__name__})")
        res = an_sq.cripto(d, fut)
    elif a.sem_volume:
        raise ValueError("squeeze: não se aplica ao câmbio (não há posição vendida informada nem volume na fonte)")
    elif a.eh_b3:   # sessão 29: o aluguel de ações da B3 não está na fonte; FINRA é só dos EUA
        avisos.append("B3: a posição vendida (aluguel de ações) não está na fonte — a leitura usa só preço e volume")
        res = an_sq.acao(d, None, None)
    else:
        try:
            pos = precos.posicao_vendida(a.ticker)
        except Exception:  # noqa: BLE001
            pos = None
        if pos is None:
            avisos.append("posição vendida (short interest) indisponível para este ativo")
        try:
            fin = finra.volume_vendido(a.ticker, 10)
        except Exception:  # noqa: BLE001
            fin = None
            avisos.append("vendas a descoberto diárias (FINRA) indisponíveis agora")
        res = an_sq.acao(d, pos, fin)
    return limpo({"ticker": a.ticker, **res, "avisos": avisos, "nota": an_sq.NOTA,
                  "ultimo_fechamento": d.index[-1].strftime("%Y-%m-%d")})


# livro de ofertas: a foto vem a cada ~25 s; o "mapa do livro" junta as fotos ENQUANTO o app está aberto
_LIVROS: dict[str, deque] = {}
_TRAVA_LIVRO = threading.Lock()
FOTOS_LIVRO = 240  # 2 h a cada 30 s


@memo_ttl(25, velho_max=60)   # livro ao vivo: no máximo 1 min de atraso
def _livro_bruto(moeda: str) -> dict:
    return dd_livro.buscar(moeda)


def livro_ofertas(texto: str) -> dict:
    a = ativo(texto)
    if not a.eh_cripto:
        return {"ticker": a.ticker, "disponivel": False,
                "motivo": "O livro de ofertas (nível 2) das bolsas americanas é pago. Para ações, o mapa de liquidez "
                          "usa o volume negociado em cada faixa de preço."}
    moeda = a.ticker.split("-")[0]
    bruto = _livro_bruto(moeda)
    res = an_liq.livro(bruto["bids"], bruto["asks"])
    col = res.pop("coluna_mapa")
    agora = pd.Timestamp(bruto["hora"])
    with _TRAVA_LIVRO:
        fila = _LIVROS.setdefault(moeda, deque(maxlen=FOTOS_LIVRO))
        if not fila or (agora - fila[-1]["hora"]).total_seconds() >= 20:
            fila.append({"hora": agora, "meio": res["meio"], "usd": [round(x) for x in col["usd"]]})
        mapa = [{"time": int(x["hora"].value // 10 ** 9), "meio": x["meio"], "usd": x["usd"]} for x in fila]
    return limpo({"ticker": a.ticker, "disponivel": True, "fonte": bruto["fonte"], "par": bruto["par"],
                  "cotacao": bruto["cotacao"], "hora": bruto["hora"], "falhas": bruto.get("falhas", []), **res,
                  "mapa": {"faixa_pct": 5.0, "n_faixas": len(col["usd"]), "fotos": mapa}})


# ------------------------------------------------------------------ RSI
PERIODOS_RSI = ("6m", "1a", "5a", "10a")


def _segundos(iso_ou_ts) -> int:
    return int(pd.Timestamp(iso_ou_ts).value // 10 ** 9)


@memo_ttl(900)
def rsi_ativo(texto: str, periodo: str = "1a", n: int = 14, sobrecompra: float = 70, sobrevenda: float = 30) -> dict:
    """RSI diário com zonas, cruzamentos e divergências na janela pedida. O estudo ("o que aconteceu
    depois") usa o histórico inteiro de 10 anos e só candles fechados, como os setups."""
    a = ativo(texto)
    if periodo not in PERIODOS_RSI:
        raise ValueError(f"período do RSI deve ser um de {', '.join(PERIODOS_RSI)}")
    d = so_fechados(_diario(a.ticker)[["open", "high", "low", "close", "volume"]], a)
    custo = 2 * custo_padrao(a) / 100  # ida e volta, em fração
    res = an_rsi.analisar(d["close"], n, sobrecompra, sobrevenda, custo=custo)
    inicio = inicio_do_periodo(d.index[-1], periodo)
    janela = d[d.index >= inicio]
    dentro = lambda iso: pd.Timestamp(iso) >= inicio  # noqa: E731
    return limpo({
        "ticker": a.ticker, "periodo": periodo, "config": res["config"], "presets": an_rsi.PRESETS,
        "ultimo_fechamento": d.index[-1].strftime("%Y-%m-%d"),
        "historico": {"inicio": d.index[0].strftime("%Y-%m-%d"), "barras": len(d)},
        "velas": _velas_volume(janela, _tempos(janela.index, False))[0],
        "rsi": [{"time": _segundos(p["data"]), "value": p["valor"]} for p in res["serie"] if dentro(p["data"])],
        "cruzamentos": [{**x, "time": _segundos(x["data"])} for x in res["cruzamentos"] if dentro(x["data"])],
        "divergencias": [{**x, "time_1": _segundos(x["data_1"]), "time_2": _segundos(x["data_2"]),
                          "time_confirmada": _segundos(x["confirmada_em"])}
                         for x in res["divergencias"] if dentro(x["data_1"])],
        "atual": res["atual"], "estudo": res["estudo"], "custo": custo,
    })


@memo_ttl(1800)
def anatomia(texto: str) -> dict:
    a = ativo(texto)
    r = an_anatomia.analisar(so_fechados(_diario(a.ticker), a), a.eh_cripto)
    return limpo({"ticker": a.ticker, **r})


# ------------------------------------------------------------------ valor de mercado por tipo e grupo
PERIODOS_VALOR = ("1d", "1s", "1m", "6m", "1a", "5a", "10a")
_PRECO_X_TAMANHO = ("Valor no início ≈ valor de hoje ÷ (1 + variação do preço): usa o número de ações de hoje "
                    "(recompras e emissões no período não entram).")
_RETORNO_TOTAL = (" Retorno total = preço + dividendos e juros pagos no período, reinvestidos na data ex (o preço ajustado "
                  "do Yahoo, do mesmo download); quem ainda não tem o ajuste aparece sem retorno total.")
_FUNDO = ("Variação da cota sem os dividendos distribuídos (o que é pago sai do fundo; o retorno total, ao lado, soma "
          "esses pagamentos). Tamanho = patrimônio informado "
          "pelo Yahoo (em fundos com várias classes, como os da Vanguard, pode incluir as outras classes). Patrimônio no "
          "início ≈ patrimônio de hoje ÷ (1 + variação da cota): mostra o efeito do PREÇO; aplicações e resgates não "
          "entram. O que está dentro dos fundos (ações, títulos, bitcoin) já é contado nos outros tipos: não some os tipos.")
TIPOS_VALOR = {
    "acoes": {"grupo": "setor", "unidade": "valor de mercado", "itens": "ações",
              "descricao": "As {n} maiores ações listadas nos EUA (REITs à parte)",
              "nota": _PRECO_X_TAMANHO + " Empresas com duas classes de ações aparecem uma vez. Setores conforme a Nasdaq."
                      + _RETORNO_TOTAL},
    "reits": {"grupo": "subtipo", "unidade": "valor de mercado", "itens": "REITs",
              "descricao": "Os {n} maiores REITs (fundos imobiliários listados nos EUA)",
              "nota": _PRECO_X_TAMANHO + " A variação é só do preço: REITs distribuem quase todo o lucro, então o retorno "
                      "de quem investiu é o RETORNO TOTAL, ao lado. Subtipo conforme a classificação do Yahoo (galpões, torres, "
                      "saúde…)." + _RETORNO_TOTAL},
    "criptos": {"grupo": "categoria", "unidade": "valor de mercado", "itens": "criptos",
                "descricao": "As {n} maiores criptomoedas",
                "nota": "Valor de mercado = preço × moedas em circulação. Valor no início ≈ valor de hoje ÷ (1 + variação do "
                        "preço): moedas novas emitidas no período não entram."},
    "etfs": {"grupo": "categoria", "unidade": "patrimônio", "itens": "ETFs",
             "descricao": "Os {n} maiores ETFs listados nos EUA (fora os de renda fixa), pelo patrimônio",
             "nota": _FUNDO + _RETORNO_TOTAL},
    "renda_fixa": {"grupo": "categoria", "unidade": "patrimônio", "itens": "ETFs de renda fixa",
                   "descricao": "Os {n} maiores ETFs de renda fixa (títulos) listados nos EUA, pelo patrimônio",
                   "nota": "ATENÇÃO: um ETF de renda fixa distribui os juros (em geral todo mês) e a cota cai nesse valor. Por "
                           "isso a variação NÃO é o rendimento de quem investiu: mostra só o efeito do preço (juros de "
                           "mercado subindo derrubam o preço dos títulos, e vice-versa). Ex.: o SGOV fica perto de 0% mesmo "
                           "pagando juros. O rendimento é o RETORNO TOTAL, ao lado. " + _FUNDO + _RETORNO_TOTAL},
}


LOTE_COTACOES = {"acoes": "acoes", "reits": "acoes", "etfs": "etfs", "renda_fixa": "etfs"}  # criptos: só o download


@memo_ttl(900)
def _valor_completo(periodo: str, tipo: str) -> dict:
    """Mapa de um tipo + o bloco "Outros" (todo o resto do universo, que entra no valor total)."""
    from ..analise import valor_mercado as an_vm
    from ..dados import valor_mercado as dd_vm

    if periodo not in PERIODOS_VALOR:
        raise ValueError(f"período deve ser um de {PERIODOS_VALOR}")
    conf = TIPOS_VALOR[catalogo.validar_tipo(tipo)]
    u = catalogo.universo_valor(tipo)
    det, out = u["detalhe"], u["outros"]
    if det.empty:
        raise dd_vm.FonteIndisponivel(f"sem dados de tamanho para {catalogo.TIPOS[tipo]} agora (Yahoo/Nasdaq fora?)")
    longo = periodo in an_vm.LONGOS
    lote = None if longo else LOTE_COTACOES.get(tipo)   # sessão 15: barra do dia pelas cotações em lote
    com_rt = tipo != "criptos"          # sessão 15: retorno total (cripto não paga dividendo)
    fech, fator = dd_vm.fechamentos_e_fatores(det["ticker"].tolist(), longo=longo, lote=lote)
    var, inicio, fim = an_vm.variacoes(fech, periodo)
    rt = an_vm.retornos_totais(fech, fator, periodo) if com_rt else None
    var_o = pd.Series(dtype=float)
    rt_o = pd.Series(dtype=float) if com_rt else None
    if u["precificar"]:
        try:   # os primeiros dos "Outros" ganham preço do Yahoo em todos os períodos (um lote a mais)
            fech_o, fator_o = dd_vm.fechamentos_e_fatores(u["precificar"], longo=longo, lote=lote)
            var_o = an_vm.variacoes(fech_o, periodo)[0]
            if com_rt:
                rt_o = an_vm.retornos_totais(fech_o, fator_o, periodo)
        except RuntimeError:
            pass
    n_cot = 0
    if periodo == "1d" and lote and len(out) and fim is not None:
        # o resto dos "Outros": a cotação em lote do MESMO pregão (as páginas já vieram para os maiores)
        dia = dd_vm.variacao_do_dia(lote, fim.strftime("%Y-%m-%d"))
        dia = dia[dia.index.isin(out["ticker"]) & ~dia.index.isin(var_o.dropna().index)]
        n_cot = len(dia)
        var_o = var_o.combine_first(dia)
    campo_tela = {"1d": "var_1d", "1a": "var_1a"}.get(periodo)
    n_tela = 0
    if campo_tela and len(out) and fim is not None:
        # o screener informa 1 dia (e, nos ETFs, 52 semanas) de todo mundo — mas só vale se for do MESMO pregão do
        # último fechamento dos maiores (o da Nasdaq é de fim de dia; os fechamentos ficam até 4 h em cache)
        mesmo_dia = out[out["data_1d"] == fim.strftime("%Y-%m-%d")]
        tela = mesmo_dia.set_index("ticker")[campo_tela].astype(float).dropna()
        tela = tela[~tela.index.isin(var_o.dropna().index)]
        n_tela = len(tela)
        var_o = var_o.combine_first(tela)
    r = an_vm.por_setor(det, var, rt)
    o = an_vm.outros(out, var_o, rt_o) if len(out) else None
    nota = conf["nota"]
    if o:
        r["setores"].append(o["grupo"])
        r["total"] = an_vm.por_setor(pd.concat([det, out[catalogo.COLUNAS_VALOR]], ignore_index=True),
                                     pd.concat([var, var_o]), pd.concat([rt, rt_o]) if com_rt else None)["total"]
        g = o["grupo"]
        nota += (f" “Outros” = {g['n']:,} fora dos {len(det)} maiores; o valor deles entra inteiro no total, e a variação "
                 f"do bloco usa {g['cobertura']:.0%} desse valor (preço do Yahoo para os {len(u['precificar'])} seguintes"
                 f"{f'; {n_cot:,} pela cotação em lote do Yahoo' if n_cot else ''}"
                 f"{f'; {n_tela:,} pelo screener, do mesmo pregão' if n_tela else ''}; quem fica sem variação entra só no "
                 "valor).").replace(",", ".")
    if u["fora"]:
        nota += f" Sem tamanho no Yahoo agora (fora do mapa): {', '.join(u['fora'])}."
    descricao = conf["descricao"].format(n=len(det)) + (f" + {len(out):,} em “Outros”".replace(",", ".") if len(out) else "")
    resposta = limpo({
        "periodo": periodo, "tipo": tipo, "agrupado_por": conf["grupo"], "unidade": conf["unidade"], "itens": conf["itens"],
        "descricao": descricao, "universo": u["universo"],
        "de": inicio.strftime("%Y-%m-%d") if inicio is not None else None,
        "ate": fim.strftime("%Y-%m-%d") if fim is not None else None, **r,
        "fonte": f"universo: {u['universo']}; variação: fechamentos do Yahoo Finance"
                 + ("; barra do dia: cotações em lote do Yahoo, conferidas com o fechamento anterior" if lote else ""),
        "nota": nota, "fora": u["fora"], "com_retorno_total": com_rt,
    })
    return {"resposta": resposta, "outros": limpo(o["itens"]) if o else []}


def valor_mercado(periodo: str = "1d", tipo: str = "acoes") -> dict:
    return _valor_completo(periodo, tipo)["resposta"]


def valor_mercado_outros(periodo: str = "1d", tipo: str = "acoes") -> dict:
    """Todos os "Outros" de um tipo (do maior para o menor), para ampliar o bloco e ver quem são."""
    c = _valor_completo(periodo, tipo)
    grupo = next((s for s in c["resposta"]["setores"] if s.get("outros")), None)
    return {"periodo": periodo, "tipo": tipo, "itens": c["outros"], "grupo": grupo, "unidade": c["resposta"]["unidade"],
            "de": c["resposta"]["de"], "ate": c["resposta"]["ate"]}


valor_mercado.limpar = _valor_completo.limpar  # os testes limpam o cache pelo nome público


# ------------------------------------------------------------------ configuração deste computador
_NOME_SEC = re.compile(r"^[^\W\d_][\w .'\-]{1,58}$")
_EMAIL_SEC = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
_CHAVE_API = re.compile(r"^[A-Za-z0-9_\-]{10,120}$")


def config_estado() -> dict:
    return {"configurado": ambiente.configurado(), "email": email_envio.estado(),
            "arquivo": r"%LOCALAPPDATA%\AnaliseGrafica\.env (fora do git e do OneDrive)"}


def config_gravar(dados: dict) -> dict:
    """Grava no .env DESTE computador o que o usuário digitou na tela. Nunca devolve os valores."""
    valores: dict[str, str | None] = {}
    if dados.get("sec_nome") is not None or dados.get("sec_email") is not None:
        nome, email = (dados.get("sec_nome") or "").strip(), (dados.get("sec_email") or "").strip()
        if not _NOME_SEC.match(nome):
            raise ValueError("nome para a SEC: letras, espaços, ponto, apóstrofo ou hífen (2 a 59)")
        if not _EMAIL_SEC.match(email):
            raise ValueError("e-mail para a SEC inválido")
        valores["SEC_USER_AGENT"] = f"{nome} {email}"
    for campo, chave in (("virustotal", "VIRUSTOTAL_API_KEY"), ("safe_browsing", "GOOGLE_SAFE_BROWSING_KEY"),
                         ("urlscan", "URLSCAN_API_KEY")):
        v = dados.get(campo)
        if v is not None:
            v = v.strip()
            if v and not _CHAVE_API.match(v):
                raise ValueError(f"chave {campo} com formato inesperado")
            valores[chave] = v or None
    valores.update(email_envio.validar(dados))   # sessão 20: conta de e-mail dos relatórios
    for chave in dados.get("remover") or []:
        valores[chave] = None
    if not valores:
        raise ValueError("nada para gravar")
    ambiente.gravar(valores)
    capital.limpar()  # o painel de capital volta a tentar os 13F
    if valores.get("SEC_USER_AGENT") and ambiente.sec_user_agent():
        sec13f.TAREFA.iniciar()
    return config_estado()


def email_teste() -> dict:
    """Manda uma mensagem curta pela conta configurada (o admin confere se chegou). Nunca devolve o endereço."""
    email_envio.enviar("Análise Gráfica — e-mail de teste",
                       "Se você recebeu esta mensagem, o envio dos relatórios por e-mail está funcionando.\n\n"
                       "Na Agenda, marque “✉ Enviar por e-mail” nos agendamentos que você quer receber.")
    return {"ok": True, **email_envio.estado()}


# ------------------------------------------------------------------ aquecimento
def aquecer() -> None:
    """Em segundo plano ao subir o servidor: calibrações diárias e 13F."""
    for u in ("acoes", "cripto"):
        for e in ("diario",):
            try:
                calibracao(u, e)
            except Exception:  # noqa: BLE001
                pass
    if sec13f.estado()["identificado"]:
        sec13f.TAREFA.iniciar()


# ------------------------------------------------------------------ pré-aquecimento periódico (sessão 14)
AQUECER_MIN = 10          # uma volta a cada 10 min enquanto o app está aberto
AQUECER_SE_USADO_H = 3    # depois da primeira volta, só trabalha se alguém usou o app nas últimas 3 h


def aquecer_uma_vez() -> dict:
    """Deixa prontas as telas mais pesadas, para ninguém esperar download: Valor de mercado (1 dia, 5 tipos),
    cotações de todas as carteiras e dos tipos do topo e, se a Cripto ao vivo foi aberta há pouco, os históricos das
    moedas abertas. Com o "serve o velho e atualiza por trás", chamar aqui basta para disparar a atualização."""
    from . import servicos_cripto as sc   # aqui dentro: servicos_cripto importa este módulo

    feito: dict[str, str] = {}

    def passo(nome, f, *args):
        try:
            f(*args)
            feito[nome] = "ok"
        except Exception as e:  # noqa: BLE001 — uma fonte fora não para as outras
            feito[nome] = type(e).__name__

    for tipo in TIPOS_VALOR:   # a B3 ainda não tem Valor de mercado (fase 2 da sessão 29)
        passo(f"valor_{tipo}", valor_mercado, "1d", tipo)
    passo("carteiras", lambda: catalogo.cotacoes(ac_carteira.todos_os_tickers()) if ac_carteira.todos_os_tickers() else None)
    for tipo in catalogo.TIPOS:
        passo(f"categoria_{tipo}", categoria, tipo)
    abertas = sc.COLETOR._abertas()
    if abertas:
        passo("cripto_lista", sc.lista)
        for m in abertas:
            passo(f"cripto_{m}_1h", sc._velas, m, "1h")
            passo(f"cripto_{m}_1d", sc._diario, m)
    return feito


class Aquecedor:
    def __init__(self):
        self.parar = threading.Event()
        self.thread: threading.Thread | None = None
        self.ultima: dict = {}

    def iniciar(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._laco, daemon=True, name="pre-aquecimento")
        self.thread.start()

    def _laco(self) -> None:
        primeira = True
        if self.parar.wait(5):        # deixa o app subir antes
            return
        while not self.parar.is_set():
            if primeira or time.time() - ULTIMO_USO < AQUECER_SE_USADO_H * 3600:
                inicio = time.time()
                self.ultima = {"quando": inicio, "passos": aquecer_uma_vez(), "segundos": round(time.time() - inicio, 1)}
                primeira = False
            self.parar.wait(AQUECER_MIN * 60)


AQUECEDOR = Aquecedor()


# ------------------------------------------------------------------ relatório de condições da carteira (sessão 12)
def relatorio_carteira(uid: str, cid: str, comparar: str = "semana", ids: list[str] | None = None,
                       proprias: list[str] | None = None) -> dict:
    """Condições de hoje, o que mudou e o que aconteceu depois, para cada ativo da carteira, + risco da carteira.
    Não guarda nada: é calculado na hora, com as condições escolhidas na tela."""
    if comparar not in an_rel.JANELAS:
        raise ValueError(f"comparar deve ser {', '.join(an_rel.JANELAS)}")
    conds = an_rel.condicoes(ids, proprias)
    cart = ac_carteira.ver(uid, cid)  # dono ou "não encontrada"
    tickers = [i["ticker"] for i in cart["itens"]]

    def um(t: str):
        try:
            a = ativo(t)
            df = so_fechados(precos.historico_grafico(a.ticker, "1d"), a)
            if len(df) < an_rel.AQUECIMENTO + 60:
                return {"ticker": t, "erro": f"histórico curto ({len(df)} pregões)"}, None, []
            r = an_rel.analisar_ativo(df, conds, df.index[-1] - pd.Timedelta(days=an_rel.JANELAS[comparar]))
            try:
                ev = dd_eventos.proximos(a, janela=7)["eventos"]
            except Exception:  # noqa: BLE001 — calendário fora não derruba o relatório
                ev = []
            r["eventos"] = [e for e in ev if e["escopo"] == "ativo"]
            gerais = [e for e in ev if e["escopo"] != "ativo" and e.get("tipo") != "ipo"]  # IPO de terceiros não interessa
            return {"ticker": a.ticker, "cripto": a.eh_cripto, **r}, df["close"], gerais
        except Exception as e:  # noqa: BLE001 — um ativo com problema não para os outros
            return {"ticker": t, "erro": f"{type(e).__name__}: {e}"}, None, []

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(um, tickers))
    ativos = [r for r, _, _ in res]
    testes = an_rel.corrigir([a for a in ativos if not a.get("erro")])
    fech = pd.DataFrame({a["ticker"]: c for a, c, _ in res if c is not None})
    mercado = {(e["data"], e["titulo"]): e for _, _, evs in res for e in evs}
    mudancas = sorted(({"ticker": a["ticker"], "condicao": x["nome"], "mudou": x["mudou"]}
                       for a in ativos for x in a.get("condicoes") or [] if x["mudou"]),
                      key=lambda m: (m["mudou"] != "entrou", m["ticker"]))
    return limpo({
        "carteira": {"id": cart["id"], "nome": cart["nome"]}, "comparar": comparar,
        "gerado_em": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        "condicoes": [{"id": k, "nome": v["nome"], "regra": v["regra"], "leitura": v["leitura"]} for k, v in conds.items()],
        "ativos": ativos, "mudancas": mudancas, "eventos_mercado": sorted(mercado.values(), key=lambda e: e["data"]),
        "risco": an_rel.risco_carteira(fech) if fech.shape[1] else None, "testes": testes,
        "horizontes": list(an_rel.HORIZONTES), "min_casos": an_rel.MIN_CASOS,
        "observacao": ("Para cada condição que vale hoje (ou que mudou), o relatório olha as ENTRADAS anteriores nela, no "
                       "próprio ativo, e compara o que veio depois com um dia qualquer do mesmo histórico: quantas vezes "
                       "subiu e quanto caiu no caminho. 'Diferente' só com a correção para todos os testes do relatório. "
                       "Descreve condições — não é recomendação de compra ou venda."),
    })
