"""Depois do evento: o que aconteceu e o que interfere. (puro, sem I/O)

Estudo de evento (MacKinlay 1997), o mesmo método do "a notícia interferiu?" (analise/noticias.py):
1. Pregão de REAÇÃO: divulgado após o fechamento → o pregão seguinte; antes da abertura ou durante →
   o próprio dia (ou o próximo pregão, se cair em dia sem negociação).
2. Modelo estimado SÓ com o passado: [dia − folga − janela, dia − folga) por MQO,
   r = α + β_m·r_mercado (+ β_s·u_setor), onde u_setor é a parte do setor que o mercado NÃO explica
   (resíduo do ETF do setor contra o mercado na mesma janela) — fatores ortogonais, então as partes
   SOMAM: retorno do dia = α + parte do mercado + parte do setor + parte própria (retorno anormal).
3. A parte própria é comparada com a história: em desvios-padrão (SAR) e em frequência empírica
   (em quantos pregões da janela houve um resíduo tão grande).
4. "Típico": a mesma medida nos eventos anteriores do mesmo tipo (ex.: últimos balanços).
Não é previsão nem recomendação: descreve o que aconteceu e quanto cada parte pesou.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

MIN_ESTIMACAO = 60
PESO = {"alto": 0, "medio": 1, "baixo": 2}


# ------------------------------------------------------------------ formatação (pt-BR)
def _br(x: float, casas: int = 1) -> str:
    return f"{x:.{casas}f}".replace(".", ",").replace("-", "−")


def _pct(x: float | None, casas: int = 1, sinal: bool = True) -> str:
    if x is None or not np.isfinite(x):
        return "—"
    s = _br(abs(x) * 100, casas)
    return (("+" if x > 0 else "−" if x < 0 else "") if sinal else ("−" if x < 0 else "")) + s + "%"


def _dia(ts) -> str:
    return pd.Timestamp(ts).strftime("%d/%m")


# ------------------------------------------------------------------ medidas
def pregao_de_reacao(data_evento: date, momento: str | None, dias: pd.DatetimeIndex) -> pd.Timestamp | None:
    d = pd.Timestamp(data_evento)
    if momento == "apos_fechamento":
        d += pd.Timedelta(days=1)
    pos = dias.searchsorted(d)
    return dias[pos] if pos < len(dias) else None


def _ret(s: pd.Series, idx: pd.DatetimeIndex) -> pd.Series:
    return s.astype(float).pct_change().reindex(idx)


def reacao(d: pd.DataFrame, mercado: pd.Series, dia: pd.Timestamp, setor: pd.Series | None = None,
           janela: int = 250, folga: int = 10, car_dias: int = 1) -> dict | None:
    """Reação no pregão `dia` (índice de `d`). Parâmetros só com dados ANTERIORES a dia − folga."""
    idx = d.index
    if dia not in idx:
        return None
    i = idx.get_loc(dia)
    if i < 1:
        return None
    c, o, v = (d[k].astype(float) for k in ("close", "open", "volume"))
    r = c.pct_change()
    rm = _ret(mercado, idx)
    out = {"dia": pd.Timestamp(dia).isoformat(), "ret_dia": float(r.iloc[i]), "gap": float(o.iloc[i] / c.iloc[i - 1] - 1),
           "intradia": float(c.iloc[i] / o.iloc[i] - 1), "ret_mercado": _f(rm.iloc[i]), "alfa": None, "beta_mercado": None,
           "beta_setor": None, "parte_mercado": None, "parte_setor": None, "anormal": None, "sar": None, "p_empirico": None,
           "car": None, "car_dias_usados": 0, "n_estimacao": 0, "avisos": []}
    ini, fim = max(0, i - folga - janela), i - folga
    fatores = [rm]
    if setor is not None:
        rs = _ret(setor, idx)
        ok = (rs.iloc[ini:fim].notna() & rm.iloc[ini:fim].notna()).to_numpy()
        if ok.sum() >= MIN_ESTIMACAO:
            b_s, a_s = np.polyfit(rm.iloc[ini:fim].to_numpy()[ok], rs.iloc[ini:fim].to_numpy()[ok], 1)
            fatores.append(rs - (a_s + b_s * rm))  # parte do setor que o mercado não explica
        else:
            out["avisos"].append("histórico do setor curto: só o mercado entra no modelo")
    X = np.column_stack([np.ones(len(idx))] + [f.to_numpy(float) for f in fatores])
    y = r.to_numpy(float)
    est = slice(ini, fim)
    ok = np.isfinite(y[est]) & np.isfinite(X[est]).all(axis=1)
    out["n_estimacao"] = n = int(ok.sum())
    if n < MIN_ESTIMACAO or not np.isfinite(X[i]).all():
        out["avisos"].append(f"só {n} pregões antes do evento para estimar o normal (mínimo {MIN_ESTIMACAO})")
        return _volume_e_recorde(out, r, v, i)
    coef, *_ = np.linalg.lstsq(X[est][ok], y[est][ok], rcond=None)
    resid = y[est][ok] - X[est][ok] @ coef
    sigma = float(resid.std(ddof=X.shape[1]))
    ar = float(y[i] - X[i] @ coef)
    out.update(alfa=float(coef[0]), beta_mercado=float(coef[1]), parte_mercado=float(coef[1] * X[i, 1]), anormal=ar)
    if X.shape[1] > 2:
        out.update(beta_setor=float(coef[2]), parte_setor=float(coef[2] * X[i, 2]))
    if sigma > 0:
        out["sar"] = ar / sigma
        out["p_empirico"] = float((1 + (np.abs(resid) >= abs(ar)).sum()) / (n + 1))
    ars = []
    for k in range(i, min(i + car_dias, len(idx) - 1) + 1):
        if np.isfinite(y[k]) and np.isfinite(X[k]).all():
            ars.append(float(y[k] - X[k] @ coef))
    out["car"], out["car_dias_usados"] = float(sum(ars)), len(ars) - 1
    return _volume_e_recorde(out, r, v, i)


def _f(x) -> float | None:
    return float(x) if x is not None and np.isfinite(x) else None


def _volume_e_recorde(out: dict, r: pd.Series, v: pd.Series, i: int) -> dict:
    base = v.iloc[max(0, i - 20):i]
    base = base[base > 0]
    out["volume_x"] = float(v.iloc[i] / base.median()) if len(base) and base.median() > 0 else None
    ri = r.iloc[i]
    antes = r.iloc[:i]
    mesmo = antes[(np.sign(antes) == np.sign(ri)) & (antes.abs() >= abs(ri))] if np.isfinite(ri) and ri != 0 else antes.iloc[:0]
    out["maior_desde"] = pd.Timestamp(mesmo.index[-1]).isoformat() if len(mesmo) else None
    out["historico_desde"] = pd.Timestamp(r.index[0]).isoformat()
    return out


def tipico(d: pd.DataFrame, mercado: pd.Series, dias: list[pd.Timestamp], setor: pd.Series | None = None,
           atual: float | None = None) -> dict | None:
    """Como o ativo reagiu nos eventos anteriores do mesmo tipo."""
    reacoes = [x for x in (reacao(d, mercado, dd, setor) for dd in dias if dd is not None) if x is not None]
    if not reacoes:
        return None
    rets = np.array([x["ret_dia"] for x in reacoes])
    anormais = np.array([x["anormal"] for x in reacoes if x["anormal"] is not None])
    lista = sorted(reacoes, key=lambda x: x["dia"], reverse=True)[:8]
    return {
        "n": len(reacoes), "mediana_abs_ret": float(np.median(np.abs(rets))), "fracao_alta": float((rets > 0).mean()),
        "media_abs_anormal": float(np.abs(anormais).mean()) if len(anormais) else None,
        "percentil_atual": float((np.abs(rets) <= abs(atual)).mean() * 100) if atual is not None and np.isfinite(atual) else None,
        "lista": [{"dia": x["dia"], "ret_dia": x["ret_dia"], "anormal": x["anormal"]} for x in lista],
    }


# ------------------------------------------------------------------ o texto da lateral
def _o_que_foi(e: dict) -> list[str]:
    res, tipo = e.get("resultado") or {}, e.get("tipo")
    if tipo == "balanco" and res.get("lpa_reportado") is not None:
        frase = f"Lucro por ação (LPA) de {_br(res['lpa_reportado'], 2)}"
        if res.get("lpa_estimado") is not None:
            frase += f" contra {_br(res['lpa_estimado'], 2)} esperado"
            if res.get("surpresa_pct") is not None:
                frase += f" (surpresa de {_pct(res['surpresa_pct'] / 100)})"
        quando = {"apos_fechamento": "após o fechamento", "antes_abertura": "antes da abertura"}.get(e.get("momento") or "")
        return [frase + "." + (f" Divulgado {quando} de {_dia(e['data'])}." if quando else "")]
    if tipo == "dividendo" and res.get("valor") is not None:
        txt = f"Data-ex do dividendo de {res.get('moeda') or 'US$'} {_br(res['valor'], 2)} por ação"
        if res.get("rendimento") is not None:
            txt += f" ({_pct(res['rendimento'], 2, sinal=False)} do preço)"
        return [txt + ": quem comprou a partir desse dia não recebe esse pagamento."]
    if tipo == "fomc":
        if not res:
            return [f"Decisão de juros do Fed em {_dia(e['data'])} (a nova meta ainda não aparece no FRED)."]
        faixa = f"{_br(res['piso_depois'], 2)}%–{_br(res['teto_depois'], 2)}%"
        if res["decisao"] == "manteve":
            return [f"O Fed manteve os juros na faixa de {faixa}."]
        verbo = "subiu" if res["decisao"] == "subiu" else "cortou"
        return [f"O Fed {verbo} os juros em {_br(abs(res['variacao_pp']), 2)} ponto percentual, para {faixa}."]
    if tipo == "cpi":
        if not res:
            return [f"Divulgação da inflação ao consumidor (CPI) em {_dia(e['data'])}."]
        partes = []
        if res.get("inflacao_12m_pct") is not None:
            partes.append(f"{_br(res['inflacao_12m_pct'], 1)}% em 12 meses")
        if res.get("variacao_mes_pct") is not None:
            partes.append(f"{_br(res['variacao_mes_pct'], 2)}% no mês")
        txt = f"Inflação ao consumidor de {pd.Timestamp(res['mes_ref']).strftime('%m/%Y')}: " + ", ".join(partes)
        if res.get("nucleo_12m_pct") is not None:
            txt += f"; núcleo {_br(res['nucleo_12m_pct'], 1)}% em 12 meses"
        return [txt + "."]
    if tipo == "vencimento":
        return [f"{e.get('titulo', 'Vencimento')}: volume e volatilidade costumam subir perto do horário de vencimento."]
    return [f"{e.get('titulo', 'Evento')} em {_dia(e['data'])}."]


def resumir(evento: dict, reac: dict | None, tip: dict | None, outros: list[dict], noticias: list[dict],
            nome_mercado: str = "S&P 500", nome_setor: str | None = None, sujeito: str = "a ação", cripto: bool = False) -> dict:
    aconteceu = _o_que_foi(evento)
    pregao = "dia" if cripto else "pregão"  # cripto negocia 24 h: não há abertura nem pregão
    pregoes = "dias" if cripto else "pregões"
    interfere: list[dict] = []
    if reac is None:
        aconteceu.append(f"O {pregao} de reação ainda não fechou: a medida aparece depois do fechamento.")
    else:
        r = reac["ret_dia"]
        verbo = "subiu" if r > 0 else "caiu" if r < 0 else "ficou estável"
        frase = f"No {pregao} de {_dia(reac['dia'])}, {sujeito} {verbo} {_pct(abs(r), 1, sinal=False)}" if r else \
            f"No {pregao} de {_dia(reac['dia'])}, {sujeito} ficou estável"
        if not cripto and abs(reac["gap"]) > 1e-6:
            frase += f" (abertura {_pct(reac['gap'])}; da abertura ao fechamento {_pct(reac['intradia'])})"
        aconteceu.append(frase + ".")
        if reac.get("anormal") is not None:
            texto = f"A parte própria — o que sobra depois do mercado{' e do setor' if reac.get('parte_setor') is not None else ''} — foi {_pct(reac['anormal'])}"
            if reac.get("sar") is not None and reac.get("p_empirico") is not None:
                texto += (f", {_br(abs(reac['sar']), 1)} desvio{'s' if abs(reac['sar']) >= 1.95 else ''} do normal: "
                          f"algo desse tamanho aconteceu em {_pct(reac['p_empirico'], 0, sinal=False)} dos {pregoes} do último ano")
            aconteceu.append(texto + ".")
            if reac.get("car_dias_usados", 0) >= 1 and reac.get("car") is not None:
                aconteceu.append(f"Somando o {pregao} seguinte, a parte própria acumulou {_pct(reac['car'])}.")
        if reac.get("volume_x") is not None:
            aconteceu.append(f"Volume {_br(reac['volume_x'], 1)}× o normal dos 20 {pregoes} anteriores.")
        if r:
            sentido = "alta" if r > 0 else "queda"
            aconteceu.append(f"Maior {sentido} em um dia desde {pd.Timestamp(reac['maior_desde']).strftime('%d/%m/%Y')}."
                             if reac.get("maior_desde") else f"Maior {sentido} em um dia do histórico disponível.")
        total = abs(r) or 1e-9
        if reac.get("ret_mercado") is not None:
            pm = reac.get("parte_mercado")
            texto = f"{nome_mercado} no mesmo dia: {_pct(reac['ret_mercado'])}"
            if pm is not None and reac.get("beta_mercado") is not None:
                texto += f" — pelo beta de {_br(reac['beta_mercado'], 2)}, explica {_pct(pm)} do movimento"
            interfere.append({"fator": "Mercado", "texto": texto + ".", "peso": _peso(abs(pm or 0) / total)})
        if reac.get("parte_setor") is not None:
            interfere.append({"fator": "Setor", "texto": f"Setor{f' ({nome_setor})' if nome_setor else ''}, além do mercado: "
                              f"explica {_pct(reac['parte_setor'])}.", "peso": _peso(abs(reac['parte_setor']) / total)})
        if reac.get("sar") is not None and abs(reac["sar"]) >= 2:
            interfere.append({"fator": "Próprio do ativo", "texto": "A maior parte do movimento é do próprio ativo, não do mercado: "
                              "o resultado e as notícias do dia pesaram.", "peso": "alto"})
    if tip and tip["n"] >= 3:
        artigo, nome_tipo = {"balanco": ("Nos últimos", "balanços"), "fomc": ("Nas últimas", "decisões do Fed"),
                             "cpi": ("Nas últimas", "divulgações do CPI"), "dividendo": ("Nas últimas", "datas-ex")}.get(
            evento.get("tipo"), ("Nos últimos", "eventos"))
        texto = f"{artigo} {tip['n']} {nome_tipo}, o movimento típico no dia foi de ±{_br(tip['mediana_abs_ret'] * 100, 1)}%"
        texto += f" (subiu em {_pct(tip['fracao_alta'], 0, sinal=False)} das vezes)"
        peso = "baixo"
        if tip.get("percentil_atual") is not None:
            p = tip["percentil_atual"]
            leitura = "acima do normal" if p >= 80 else "abaixo do normal" if p <= 20 else "dentro do normal"
            texto += f"; este ficou {leitura} (percentil {_br(p, 0)})"
            peso = "alto" if p >= 80 else "medio"
        interfere.append({"fator": "Histórico do evento", "texto": texto + ".", "peso": peso})
    if evento.get("tipo") == "dividendo" and (evento.get("resultado") or {}).get("rendimento") is not None:
        interfere.append({"fator": "Efeito mecânico", "texto": f"Na data-ex o preço cai ~{_pct(evento['resultado']['rendimento'], 2, sinal=False)} "
                          "porque o dividendo sai do preço (o histórico ajustado já desconta).", "peso": "medio"})
    for o in outros[:3]:
        interfere.append({"fator": "Mesmo pregão", "texto": f"No mesmo pregão: {o.get('titulo', 'outro evento')}.", "peso": "medio"})
    for n in noticias[:3]:
        quando = pd.Timestamp(n["data"]).tz_convert("America/New_York").strftime("%d/%m %H:%M") if n.get("data") else ""
        interfere.append({"fator": "Notícia", "texto": f"{n['titulo']} — {n.get('fonte') or 'fonte não informada'} ({quando}, NY)",
                          "peso": "baixo", "link": n.get("link")})
    interfere.sort(key=lambda x: PESO[x["peso"]])
    return {"o_que_aconteceu": aconteceu, "o_que_interfere": interfere}


def _peso(fracao: float) -> str:
    return "alto" if fracao >= 0.5 else "medio" if fracao >= 0.2 else "baixo"
