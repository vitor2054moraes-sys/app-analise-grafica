"""Motor de backtest de setups: barra a barra, sem olhar o futuro, com custo real.

Regras de execução (as mesmas para todos os setups, escritas na tela):
- o sinal é lido no FECHAMENTO da barra t (só dados ≤ t) e a ordem vale a partir de t+1;
- entrada "abertura": compra na abertura de t+1; "stop": compra se a máxima passar o
  nível (com gap, na abertura); "limite": compra se a mínima tocar o nível;
- stop e alvo são ordens na pedra: gap além delas executa na abertura; se stop e alvo
  cabem no MESMO candle, conta o stop (pessimista: o caminho dentro do candle é desconhecido);
- saída por sinal: lida no fechamento, executada na abertura seguinte; saída por tempo:
  no fechamento da barra N;
- uma posição por vez, 100% do capital, sem alavancagem; custo por lado (corretagem +
  taxas + slippage) descontado na entrada e na saída.

Venda = compra no preço espelhado (ver `regras`). Por isso o retorno é
(saída − entrada) / |entrada| no espaço espelhado.

Teste contra o acaso (`teste_acaso`): cada operação é comparada ao que o ativo rende,
em média, no mesmo número de barras e na mesma direção (a "taxa-base" de quem entra em
qualquer dia). Vantagem só com teste unilateral, correção de Benjamini-Hochberg pelo
número de setups testados juntos e o mesmo sinal nas duas metades do histórico.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy import stats

from . import regras
from .probabilidade import wilson

MIN_OPERACOES = 30
FDR_MAX = 0.10
MIN_POR_METADE = 5


# ------------------------------------------------------------------ especificação
def validar_spec(spec: dict) -> dict:
    """Normaliza e valida um setup (do catálogo ou do Laboratório). Erro → ErroRegra."""
    if not isinstance(spec, dict):
        raise regras.ErroRegra("setup inválido")
    cond = [str(c) for c in spec.get("condicoes") or []]
    if not 0 < len(cond) <= 8:
        raise regras.ErroRegra("informe de 1 a 8 condições de entrada")
    for c in cond:
        regras.condicao(c)
    ent = dict(spec.get("entrada") or {"tipo": "abertura"})
    if ent.get("tipo") not in ("abertura", "stop", "limite"):
        raise regras.ErroRegra("entrada deve ser 'abertura', 'stop' ou 'limite'")
    if ent["tipo"] != "abertura":
        regras.operando(str(ent.get("nivel") or ""))
    ent["validade"] = int(ent.get("validade") or 1)
    if not 1 <= ent["validade"] <= 20:
        raise regras.ErroRegra("validade da ordem: 1 a 20 barras")
    ent["manter"] = [str(c) for c in ent.get("manter") or []]
    for c in ent["manter"]:
        regras.condicao(c)

    stop = spec.get("stop")
    if stop:
        stop = dict(stop)
        if stop.get("tipo") == "nivel":
            regras.operando(str(stop.get("nivel") or ""))
            stop["movel"] = bool(stop.get("movel"))
        elif stop.get("tipo") == "atr":
            stop["mult"], stop["n"] = float(stop.get("mult", 2)), int(stop.get("n", 14))
            if not (0.1 <= stop["mult"] <= 20 and 1 <= stop["n"] <= 200):
                raise regras.ErroRegra("stop por ATR: multiplicador 0,1–20 e período 1–200")
        elif stop.get("tipo") == "pct":
            stop["valor"] = float(stop.get("valor", 5))
            if not 0.1 <= stop["valor"] <= 90:
                raise regras.ErroRegra("stop percentual: 0,1% a 90%")
        else:
            raise regras.ErroRegra("stop deve ser 'nivel', 'atr' ou 'pct'")
    alvo = spec.get("alvo")
    if alvo:
        alvo = dict(alvo)
        t = alvo.get("tipo")
        if t == "nivel":
            regras.operando(str(alvo.get("nivel") or ""))
        elif t in ("r", "amplitude"):
            alvo["mult"] = float(alvo.get("mult", 2))
            if not 0.1 <= alvo["mult"] <= 50:
                raise regras.ErroRegra("multiplicador do alvo: 0,1 a 50")
            if t == "r" and not stop:
                raise regras.ErroRegra("alvo em múltiplos do risco (R) precisa de stop")
        elif t == "pct":
            alvo["valor"] = float(alvo.get("valor", 5))
            if not 0.1 <= alvo["valor"] <= 1000:
                raise regras.ErroRegra("alvo percentual: 0,1% a 1000%")
        else:
            raise regras.ErroRegra("alvo deve ser 'nivel', 'r', 'amplitude' ou 'pct'")
    saida = [str(c) for c in spec.get("saida") or []]
    for c in saida:
        regras.condicao(c)
    max_barras = spec.get("max_barras")
    max_barras = int(max_barras) if max_barras else None
    if max_barras is not None and not 1 <= max_barras <= 500:
        raise regras.ErroRegra("tempo máximo: 1 a 500 barras")
    if not (stop or alvo or saida or max_barras):
        raise regras.ErroRegra("defina pelo menos uma saída: stop, alvo, sinal de saída ou tempo máximo")
    return {"condicoes": cond, "entrada": ent, "stop": stop or None, "alvo": alvo or None, "saida": saida,
            "max_barras": max_barras}


# ------------------------------------------------------------------ simulação
@dataclass
class Operacao:
    entrada_i: int
    saida_i: int
    preco_entrada: float   # preço REAL (já desespelhado)
    preco_saida: float
    stop_inicial: float | None
    alvo_inicial: float | None
    retorno: float         # bruto, na direção do lado
    liquido: float         # depois do custo de ida e volta
    barras: float          # tempo exposto, em barras
    motivo: str            # stop | alvo | sinal | tempo


def simular(df: pd.DataFrame, spec: dict, lado: str = "compra", custo: float = 0.0005, inicio: int = 0,
            precos: regras.Precos | None = None) -> dict:
    """Roda o setup sobre `df` (OHLCV). Sinais antes de `inicio` são ignorados (aquecimento
    dos indicadores). `custo` = fração por lado (0,0005 = 0,05%)."""
    p = precos or regras.Precos.de(df, lado)
    s = -1.0 if lado == "venda" else 1.0
    n = len(p)
    O, H, L, C = p.o, p.h, p.l, p.c
    sinal = np.ones(n, dtype=bool)
    for c in spec["condicoes"]:
        sinal &= p.avaliar(c)
    ent = spec["entrada"]
    manter = None
    if ent["manter"]:
        manter = np.ones(n, dtype=bool)
        for c in ent["manter"]:
            manter &= p.avaliar(c)
    sair = np.zeros(n, dtype=bool)
    for c in spec["saida"]:
        sair |= p.avaliar(c)
    nivel_ent = p.serie(ent["nivel"]) if ent["tipo"] != "abertura" else None
    st, al = spec["stop"], spec["alvo"]
    nivel_stop = p.serie(st["nivel"]) if st and st["tipo"] == "nivel" else None
    atr = p.serie(f"atr({st['n']})") if st and st["tipo"] == "atr" else None
    nivel_alvo = p.serie(al["nivel"]) if al and al["tipo"] == "nivel" else None
    max_barras = spec["max_barras"]

    def ok(x) -> bool:
        return x is not None and np.isfinite(x)

    ops: list[Operacao] = []
    curva = np.ones(n)
    capital = 1.0
    pos: dict | None = None
    pend: dict | None = None

    def novo_pendente(t: int) -> dict | None:
        if ent["tipo"] == "abertura":
            return {"tipo": "abertura", "sinal_i": t, "expira": t + 1}
        lvl = nivel_ent[t]
        return {"tipo": ent["tipo"], "nivel": lvl, "sinal_i": t, "expira": t + ent["validade"]} if ok(lvl) else None

    def niveis_iniciais(E: float, k: int) -> tuple[float | None, float | None]:
        stop = None
        if st:
            stop = {"nivel": lambda: nivel_stop[k], "atr": lambda: E - st["mult"] * atr[k],
                    "pct": lambda: E - abs(E) * st["valor"] / 100}[st["tipo"]]()
            if not ok(stop) or stop >= E:
                stop = None
        alvo = None
        if al:
            if al["tipo"] == "r":
                alvo = E + al["mult"] * (E - stop) if stop is not None else None
            elif al["tipo"] == "pct":
                alvo = E + abs(E) * al["valor"] / 100
            elif al["tipo"] == "amplitude":
                alvo = E + al["mult"] * (H[k] - L[k])
            if alvo is not None and (not ok(alvo) or alvo <= E):
                alvo = None
        return stop, alvo

    def fechar(t: int, preco: float, motivo: str, ate_fechamento: bool) -> None:
        nonlocal pos, capital
        E = pos["E"]
        r = (preco - E) / abs(E)
        capital = pos["capital_entrada"] * (1 + r) * (1 - custo)
        ops.append(Operacao(pos["i"], t, s * E, s * preco,
                            s * pos["stop0"] if pos["stop0"] is not None else None,
                            s * pos["alvo0"] if pos["alvo0"] is not None else None,
                            r, (1 - custo) ** 2 * (1 + r) - 1, t - pos["i"] + (1 if ate_fechamento else 0), motivo))
        pos = None

    for t in range(n):
        # 1) abertura/intrabarra: saída por sinal pendente, stop, alvo
        if pos is not None and pos["i"] < t:
            if pos["sair"]:
                fechar(t, O[t], "sinal", False)
            else:
                if st and st["tipo"] == "nivel" and st["movel"] and ok(nivel_stop[t - 1]):
                    pos["stop"] = nivel_stop[t - 1] if pos["stop"] is None else max(pos["stop"], nivel_stop[t - 1])
                if nivel_alvo is not None:
                    pos["alvo"] = nivel_alvo[t - 1] if ok(nivel_alvo[t - 1]) else None
                stop, alvo = pos["stop"], pos["alvo"]
                if stop is not None and O[t] <= stop:
                    fechar(t, O[t], "stop", False)
                elif alvo is not None and O[t] >= alvo:
                    fechar(t, O[t], "alvo", False)
                elif stop is not None and L[t] <= stop:
                    fechar(t, stop, "stop", True)
                elif alvo is not None and H[t] >= alvo:
                    fechar(t, alvo, "alvo", True)

        # 2) ordem de entrada pendente
        if pos is None and pend is not None and t > pend["sinal_i"]:
            preco = None
            if pend["tipo"] == "abertura":
                preco = O[t]
            elif pend["tipo"] == "stop" and H[t] >= pend["nivel"]:
                preco = max(O[t], pend["nivel"])
            elif pend["tipo"] == "limite" and L[t] <= pend["nivel"]:
                preco = min(O[t], pend["nivel"])
            stop = alvo = None
            if preco is not None:
                k = pend["sinal_i"]
                stop, alvo = niveis_iniciais(preco, k)
            if preco is not None and st and stop is None:
                # abriu além do stop (gap): o setup se invalidou antes da entrada — não entra
                pend = None
            elif preco is not None:
                if nivel_alvo is not None and ok(nivel_alvo[t - 1]) and nivel_alvo[t - 1] > preco:
                    alvo = nivel_alvo[t - 1]
                pos = {"i": t, "E": preco, "stop": stop, "alvo": alvo, "stop0": stop, "alvo0": alvo,
                       "sair": False, "capital_entrada": capital * (1 - custo)}
                pend = None
                # no candle da entrada: o stop conta sempre (pessimista: a mínima pode ter vindo
                # depois da entrada); o alvo só conta se o caminho até ele passa obrigatoriamente
                # pela entrada — não vale para a ordem limite executada no meio do candle
                if stop is not None and L[t] <= stop:
                    fechar(t, stop, "stop", True)
                elif alvo is not None and H[t] >= alvo and (ent["tipo"] != "limite" or preco >= O[t]):
                    fechar(t, alvo, "alvo", True)
            elif t >= pend["expira"]:
                # não executou: cancela, ou reposiciona no candle novo se as condições de "manter" seguem
                pend = None if manter is None or not manter[t] else novo_pendente(t)

        # 3) fechamento: tempo, sinal de saída, novo sinal de entrada
        if pos is not None:
            if max_barras and t - pos["i"] + 1 >= max_barras:
                fechar(t, C[t], "tempo", True)
            elif sair[t]:
                pos["sair"] = True
        if pos is None and pend is None and t >= inicio and sinal[t]:
            pend = novo_pendente(t)
        curva[t] = capital if pos is None else pos["capital_entrada"] * (1 + (C[t] - pos["E"]) / abs(pos["E"]))

    aberta = None
    if pos is not None:
        aberta = {"entrada_i": pos["i"], "preco_entrada": s * pos["E"],
                  "stop": s * pos["stop"] if pos["stop"] is not None else None,
                  "alvo": s * pos["alvo"] if pos["alvo"] is not None else None,
                  "retorno": (C[-1] - pos["E"]) / abs(pos["E"]), "barras": n - pos["i"], "sair_na_abertura": pos["sair"]}
    armado = None
    if pos is None and pend is not None:
        k = pend["sinal_i"]
        E = pend.get("nivel", C[k])
        stop, alvo = niveis_iniciais(E, k)
        if nivel_alvo is not None and ok(nivel_alvo[k]):
            alvo = nivel_alvo[k]
        armado = {"sinal_i": k, "tipo": pend["tipo"], "nivel": s * E if pend["tipo"] != "abertura" else None,
                  "valida_ate_i": pend["expira"], "stop": s * stop if stop is not None else None,
                  "alvo": s * alvo if alvo is not None else None, "referencia": s * C[k]}
    return {"operacoes": ops, "curva": curva, "aberta": aberta, "armado": armado, "inicio": inicio}


# ------------------------------------------------------------------ métricas
def _max_queda(curva: np.ndarray) -> float:
    if len(curva) == 0:
        return 0.0
    return float(np.min(curva / np.maximum.accumulate(curva) - 1))


def metricas(res: dict, indice: pd.DatetimeIndex) -> dict:
    ops: list[Operacao] = res["operacoes"]
    i0 = res["inicio"]
    curva = res["curva"][i0:]  # o capital começa em 1 e não há operação antes de `inicio`
    anos = max((indice[-1] - indice[i0]).days / 365.25, 1e-9)
    liq = np.array([o.liquido for o in ops])
    n = len(liq)
    ganhos, perdas = liq[liq > 0], liq[liq <= 0]
    total = float(curva[-1] - 1) if len(curva) else 0.0
    acerto = wilson(len(ganhos), n) if n else (None, None, None)
    sequencia = maior = 0
    for x in liq:
        sequencia = sequencia + 1 if x <= 0 else 0
        maior = max(maior, sequencia)
    return {
        "operacoes": n,
        "acerto": acerto[0], "acerto_ic95": [acerto[1], acerto[2]] if n else None,
        "payoff": float(ganhos.mean() / -perdas.mean()) if len(ganhos) and len(perdas) and perdas.mean() < 0 else None,
        "expectativa": float(liq.mean()) if n else None,
        "fator_lucro": float(ganhos.sum() / -perdas.sum()) if len(perdas) and perdas.sum() < 0 else None,
        "retorno_total": total,
        "cagr": float((1 + total) ** (1 / anos) - 1) if anos >= 0.9 and total > -1 else None,
        "queda_maxima": _max_queda(curva),
        "barras_medias": float(np.mean([o.barras for o in ops])) if n else None,
        "exposicao": float(sum(o.barras for o in ops) / max(1, len(curva))),
        "melhor": float(liq.max()) if n else None, "pior": float(liq.min()) if n else None,
        "maior_sequencia_perdas": int(maior),
        "anos": anos,
    }


def buy_and_hold(df: pd.DataFrame, inicio: int) -> dict:
    c = df["close"].to_numpy(dtype=float)[inicio:]
    curva = c / c[0]
    anos = max((df.index[-1] - df.index[inicio]).days / 365.25, 1e-9)
    total = float(curva[-1] - 1)
    return {"retorno_total": total, "cagr": float((1 + total) ** (1 / anos) - 1) if anos >= 0.9 else None,
            "queda_maxima": _max_queda(curva), "curva": curva}


# ------------------------------------------------------------------ contra o acaso
def teste_acaso(res: dict, df: pd.DataFrame, lado: str) -> dict:
    """Cada operação × o que o ativo rende, em média, no mesmo tempo e direção."""
    ops: list[Operacao] = res["operacoes"]
    c = df["close"].to_numpy(dtype=float)
    i0 = max(res["inicio"], 1)
    s = -1.0 if lado == "venda" else 1.0
    mu = float(np.nanmean(s * (c[i0:] / c[i0 - 1:-1] - 1))) if len(c) > i0 + 1 else 0.0
    exc = np.array([o.retorno - mu * o.barras for o in ops])
    n = len(exc)
    if n >= MIN_POR_METADE and np.std(exc) > 0:
        p = float(stats.ttest_1samp(exc, 0.0, alternative="greater").pvalue)
    else:
        p = 1.0
    meio = df.index[i0] + (df.index[-1] - df.index[i0]) / 2
    datas = df.index[[o.entrada_i for o in ops]] if n else pd.DatetimeIndex([])
    m1, m2 = exc[np.asarray(datas < meio)], exc[np.asarray(datas >= meio)]
    estavel = bool(len(m1) >= MIN_POR_METADE and len(m2) >= MIN_POR_METADE and m1.mean() > 0 and m2.mean() > 0)
    return {"p_valor": p, "excesso_medio": float(exc.mean()) if n else None, "taxa_base_barra": mu,
            "metades": [float(m1.mean()) if len(m1) else None, float(m2.mean()) if len(m2) else None],
            "n_metades": [int(len(m1)), int(len(m2))], "estavel": estavel}


def benjamini_hochberg(pvals: dict[str, float]) -> dict[str, float]:
    if not pvals:
        return {}
    chaves = sorted(pvals, key=pvals.get)
    m = len(chaves)
    q, menor = {}, 1.0
    for pos in range(m - 1, -1, -1):
        k = chaves[pos]
        menor = min(menor, pvals[k] * m / (pos + 1))
        q[k] = min(1.0, menor)
    return q


def veredito(n: int, q: float, estavel: bool, expectativa: float | None, retorno_total: float | None = None,
             corrigido: bool = True) -> tuple[str, str]:
    """(código, motivo). Vantagem exige as TRÊS coisas: bater o acaso depois da correção,
    o mesmo sinal nas duas metades e ganhar dinheiro depois dos custos — na média por operação
    E no acumulado (média positiva com acumulado negativo = a volatilidade come o ganho).
    `corrigido=False` = teste único do Laboratório (sem correção para comparações múltiplas)."""
    if n < MIN_OPERACOES:
        return "poucas", f"só {n} operações — abaixo de {MIN_OPERACOES}, o número não merece confiança"
    bate = q < FDR_MAX
    ganha = (expectativa or 0) > 0 and (retorno_total is None or retorno_total > 0)
    if bate and estavel and ganha:
        como = "corrigido pelos setups testados" if corrigido else "teste único, sem correção"
        return "vantagem", f"bate o acaso ({como}), nas duas metades, e ganha depois dos custos"
    if bate and estavel:
        return "sem_vantagem", "entra melhor que o acaso, mas perde dinheiro depois dos custos"
    if bate:
        return "sem_vantagem", "o resultado muda de lado entre as metades do histórico"
    return "sem_vantagem", "não se distingue de entrar em qualquer dia (taxa-base)"


def operacao_dict(o: Operacao, indice: pd.DatetimeIndex) -> dict:
    d = asdict(o)
    d["entrada"] = indice[o.entrada_i].strftime("%Y-%m-%d")
    d["saida"] = indice[o.saida_i].strftime("%Y-%m-%d")
    return d
