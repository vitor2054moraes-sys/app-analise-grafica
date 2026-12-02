"""Relatório de CONDIÇÕES da carteira (sessão 12) — puro, sem I/O.

Não diz compre/venda (princípio 5). Para cada ativo da carteira:
- quais condições valem HOJE (abaixo da média de 200, RSI extremo, longe da máxima…) e há quantos pregões;
- o que MUDOU desde o último relatório (ontem, semana passada ou mês passado);
- para as condições que valem hoje ou mudaram: o que aconteceu DEPOIS das entradas anteriores nessa condição,
  NESSE ativo — retorno e queda no caminho em 20 e 60 pregões — contra um dia qualquer do mesmo histórico
  (taxa-base), com Benjamini-Hochberg para TODOS os testes do relatório e estabilidade nas duas metades.
E o risco da carteira inteira: quanto ela é "a mesma aposta" (correlação, apostas efetivas) e a queda de 1 ano.

Tudo é datado no fechamento: a condição do dia t usa só preços até t; o retorno depois começa no fechamento de t.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from scipy import stats

from . import regras
from .backtest import benjamini_hochberg
from .probabilidade import wilson
from .rsi import sem_sobreposicao

QUEDA_20 = "fechamento < 0,8 × fmax(252)"
CONDICOES = {
    "abaixo_mm200": {"nome": "Abaixo da média de 200 pregões", "regra": "fechamento < mms(200)",
                     "leitura": "tendência longa de baixa; estudos de seguir a tendência mostram mais redução de quedas "
                                "grandes do que ganho de retorno"},
    # sessão 18 (pedido do usuário): as médias que ele acompanha — 200, 56 e 21 (as mesmas dos alertas da carteira)
    "abaixo_mm56": {"nome": "Abaixo da média de 56 pregões", "regra": "fechamento < mms(56)",
                    "leitura": "tendência intermediária de baixa (cerca de um trimestre de pregões)"},
    "abaixo_mm21": {"nome": "Abaixo da média de 21 pregões", "regra": "fechamento < mms(21)",
                    "leitura": "tendência curta de baixa (cerca de um mês de pregões)"},
    "abaixo_mm50": {"nome": "Abaixo da média de 50 pregões", "regra": "fechamento < mms(50)",
                    "leitura": "tendência intermediária de baixa"},
    "rsi_sobrevenda": {"nome": "RSI(14) abaixo de 30", "regra": "ifr(14) < 30", "leitura": "queda forte e rápida"},
    "rsi_sobrecompra": {"nome": "RSI(14) acima de 70", "regra": "ifr(14) > 70", "leitura": "alta forte e rápida"},
    "queda_20": {"nome": "20% ou mais abaixo da máxima de 1 ano", "regra": QUEDA_20, "leitura": "correção ou mercado de baixa"},
}
# as escolhidas quando ninguém escolheu (a de 50 continua disponível, mas fora do padrão desde a sessão 18)
PADRAO = tuple(k for k in CONDICOES if k != "abaixo_mm50")
HORIZONTES = (20, 60)
AQUECIMENTO = 252          # as médias e a máxima de 1 ano precisam de histórico antes de valer
MIN_CASOS = 20
MIN_POR_METADE = 5
FDR_MAX = 0.10
MAX_PROPRIAS = 3
JANELAS = {"dia": 1, "semana": 7, "mes": 30}   # "o que mudou desde…" (dias corridos)


def condicoes(ids: list[str] | None = None, proprias: list[str] | None = None) -> dict[str, dict]:
    """As condições do relatório: as prontas escolhidas + até MAX_PROPRIAS na linguagem do Laboratório."""
    ids = list(PADRAO) if ids is None else ids
    errado = [i for i in ids if i not in CONDICOES]
    if errado:
        raise ValueError(f"condição desconhecida: {', '.join(errado)} (use {', '.join(CONDICOES)})")
    proprias = [p.strip() for p in (proprias or []) if p and p.strip()]
    if len(proprias) > MAX_PROPRIAS:
        raise ValueError(f"no máximo {MAX_PROPRIAS} condições suas")
    out = {i: CONDICOES[i] for i in ids}
    for k, texto in enumerate(proprias, 1):
        if len(texto) > 80:
            raise ValueError("condição sua com mais de 80 caracteres")
        regras.condicao(texto)  # ErroRegra (ValueError) com a explicação se não entender
        out[f"propria_{k}"] = {"nome": texto, "regra": texto, "leitura": "condição sua (linguagem do Laboratório)"}
    if not out:
        raise ValueError("escolha ao menos uma condição")
    return out


def mascara(df: pd.DataFrame, regra: str) -> np.ndarray:
    """Condição verdadeira no fechamento de cada dia (NaN do aquecimento = falso)."""
    p = regras.Precos.de(df)
    if regra == QUEDA_20:
        with np.errstate(invalid="ignore"):
            return np.asarray(p.c < 0.8 * p.base("fmax", (252,)), dtype=bool)
    return np.asarray(p.avaliar(regra), dtype=bool)


def entradas(m: np.ndarray) -> np.ndarray:
    """Dias em que a condição PASSOU a valer (ontem não valia), depois do aquecimento."""
    ant = np.r_[False, m[:-1]]
    idx = np.flatnonzero(m & ~ant)
    return idx[idx >= AQUECIMENTO]


def ha_quanto(m: np.ndarray) -> int:
    """Há quantos pregões seguidos a condição vale (0 se não vale hoje)."""
    if not len(m) or not m[-1]:
        return 0
    falsos = np.flatnonzero(~m)
    return int(len(m) - 1 - falsos[-1]) if len(falsos) else int(len(m))


def estudar(c: np.ndarray, m: np.ndarray, horizontes: tuple[int, ...] = HORIZONTES) -> list[dict]:
    """O que aconteceu depois de cada ENTRADA na condição (sem sobreposição), contra um dia qualquer:
    retorno em h pregões (teste binomial: subiu mais vezes que a taxa-base?) e a pior queda dentro desses h
    pregões (teste binomial: mais vezes pior que a mediana de um dia qualquer?)."""
    n_total, meio = len(c), len(c) // 2
    ent = entradas(m)
    out = []
    for h in horizontes:
        fwd = np.full(n_total, np.nan)
        dd = np.full(n_total, np.nan)
        if n_total > h:
            with np.errstate(divide="ignore", invalid="ignore"):
                fwd[:-h] = c[h:] / c[:-h] - 1
                dd[:-h] = sliding_window_view(c[1:], h).min(axis=1) / c[:-h] - 1  # janela i = c[i+1 … i+h]
        valido = np.isfinite(fwd) & np.isfinite(dd) & (np.arange(n_total) >= AQUECIMENTO)
        base_r, base_d = fwd[valido], dd[valido]
        if not len(base_r):
            out.append({"horizonte": h, "n": 0})
            continue
        p_base, m_base, dmed = float((base_r > 0).mean()), float(base_r.mean()), float(np.median(base_d))
        pos = np.array([i for i in sem_sobreposicao(ent, h) if valido[i]], dtype=int)
        r, d, n = fwd[pos], dd[pos], len(pos)
        k = int((r > 0).sum())
        p, lo, hi = wilson(k, n)
        k_d = int((d < dmed).sum())
        metades = []
        for sel, base in ((pos < meio, fwd[:meio][valido[:meio]]), (pos >= meio, fwd[meio:][valido[meio:]])):
            rs = r[sel] if n else np.array([])
            metades.append(float(rs.mean() - base.mean()) if len(rs) >= MIN_POR_METADE and len(base) else None)
        out.append({
            "horizonte": h, "n": n, "p_sobe": p, "ic": [lo, hi],
            "media": float(r.mean()) if n else None, "mediana": float(np.median(r)) if n else None,
            "base_p_sobe": p_base, "base_media": m_base, "excesso": float(r.mean() - m_base) if n else None,
            "queda_mediana": float(np.median(d)) if n else None, "base_queda_mediana": dmed,
            "pior_queda_frac": k_d / n if n else None,
            "p_valor": float(stats.binomtest(k, n, p_base).pvalue) if n and 0 < p_base < 1 else None,
            "p_valor_queda": float(stats.binomtest(k_d, n, 0.5).pvalue) if n else None,
            "metades": metades, "estavel": bool(None not in metades and np.sign(metades[0]) == np.sign(metades[1]) != 0),
        })
    return out


def analisar_ativo(df: pd.DataFrame, conds: dict[str, dict], desde: pd.Timestamp) -> dict:
    """Condições de hoje, o que mudou desde `desde` e, para o que vale hoje ou mudou, o estudo do histórico."""
    c = df["close"].to_numpy(dtype=float)
    datas = df.index
    j = int(datas.searchsorted(desde, side="right")) - 1
    linhas = []
    for cid, info in conds.items():
        m = mascara(df, info["regra"])
        hoje = bool(m[-1])
        antes = bool(m[j]) if j >= 0 else None
        mudou = None if antes is None or antes == hoje else ("entrou" if hoje else "saiu")
        linhas.append({"id": cid, "nome": info["nome"], "regra": info["regra"], "leitura": info["leitura"],
                       "hoje": hoje, "ha_pregoes": ha_quanto(m), "mudou": mudou,
                       "vezes_no_historico": int(len(entradas(m))),
                       "estudo": estudar(c, m) if (hoje or mudou) else None})
    return {"preco": float(c[-1]), "data": datas[-1].strftime("%Y-%m-%d"),
            "comparado_com": datas[j].strftime("%Y-%m-%d") if j >= 0 else None,
            "variacao_desde": float(c[-1] / c[j] - 1) if j >= 0 else None,
            "desde_inicio": datas[0].strftime("%Y-%m-%d"), "condicoes": linhas}


def _veredito(e: dict, q_ret: float, q_queda: float) -> tuple[str, str]:
    if e["n"] < MIN_CASOS:
        return "poucos", f"só {e['n']} vez(es) no histórico — não dá para concluir"
    partes = []
    if q_ret < FDR_MAX and e["estavel"]:
        partes.append("o preço subiu MAIS que num dia qualquer" if e["excesso"] > 0
                      else "o preço subiu MENOS (ou caiu mais) que num dia qualquer")
    if q_queda < FDR_MAX:
        partes.append("as quedas no caminho foram MAIORES que num dia qualquer" if e["pior_queda_frac"] > 0.5
                      else "as quedas no caminho foram MENORES que num dia qualquer")
    if partes:
        return "diferente", "; ".join(partes) + " (passou na correção para todos os testes do relatório)"
    return "igual", "não se distinguiu de um dia qualquer (taxa-base)"


def corrigir(ativos: list[dict]) -> int:
    """Benjamini-Hochberg sobre TODOS os testes do relatório; grava `q`, `veredito` e `motivo`. Devolve o nº de testes."""
    pvals = {}
    for a in ativos:
        for cnd in a.get("condicoes") or []:
            for e in cnd["estudo"] or []:
                for tipo, campo in (("ret", "p_valor"), ("queda", "p_valor_queda")):
                    if e.get(campo) is not None and np.isfinite(e[campo]):
                        pvals[f"{a['ticker']}|{cnd['id']}|{e['horizonte']}|{tipo}"] = e[campo]
    q = benjamini_hochberg(pvals) if pvals else {}
    for a in ativos:
        for cnd in a.get("condicoes") or []:
            for e in cnd["estudo"] or []:
                if not e.get("n"):
                    e["veredito"], e["motivo"] = "poucos", "nenhuma vez no histórico"
                    continue
                chave = f"{a['ticker']}|{cnd['id']}|{e['horizonte']}"
                e["q"], e["q_queda"] = q.get(chave + "|ret", 1.0), q.get(chave + "|queda", 1.0)
                e["veredito"], e["motivo"] = _veredito(e, e["q"], e["q_queda"])
    return len(pvals)


def risco_carteira(fech: pd.DataFrame) -> dict | None:
    """Carteira de pesos iguais no último ano (dias em que TODOS negociaram): retorno, volatilidade, queda máxima,
    queda atual, correlação média, pares quase iguais e "apostas efetivas" (razão de participação dos autovalores
    da correlação: 1 = tudo a mesma aposta; N = N apostas independentes)."""
    # dias em que TODOS têm preço, e só então o retorno (sessão 22, revisão ECC): o contrário apagava toda segunda-feira
    # de uma carteira com ação + cripto (o domingo é NaN na ação) e o movimento de sexta para segunda dos dois
    r = fech.sort_index().dropna().pct_change().dropna().iloc[-252:]
    if len(r) < 60:
        return None
    port = r.mean(axis=1)
    curva = (1 + port).cumprod()
    queda = curva / curva.cummax() - 1
    out = {"dias": int(len(r)), "de": r.index[0].strftime("%Y-%m-%d"), "ate": r.index[-1].strftime("%Y-%m-%d"),
           "retorno": float(curva.iloc[-1] - 1), "vol_anual": float(port.std() * np.sqrt(252)),
           "queda_maxima": float(queda.min()), "queda_atual": float(queda.iloc[-1]), "n_ativos": int(r.shape[1]),
           "ativos": [{"ticker": t, "vol_anual": float(r[t].std() * np.sqrt(252)),
                       "correlacao_carteira": float(r[t].corr(port))} for t in r.columns]}
    if r.shape[1] >= 2:
        corr = r.corr()
        sup = corr.where(np.triu(np.ones(corr.shape, dtype=bool), 1)).stack()
        auto = np.clip(np.linalg.eigvalsh(corr.to_numpy()), 0, None)
        out.update({
            "correlacao_media": float(sup.mean()),
            "pares_altos": [{"a": a, "b": b, "correlacao": float(v)} for (a, b), v in sup[sup >= 0.8].sort_values(ascending=False).items()],
            "apostas_efetivas": float(auto.sum() ** 2 / (auto ** 2).sum()),
        })
    return out
