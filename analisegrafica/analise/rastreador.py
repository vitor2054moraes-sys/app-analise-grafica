"""Rastreador (sessão 23) — puro: quem passa na fórmula AGORA e o que aconteceu depois das vezes em que ela passou.

Pedidos do usuário: "rastreador de Pine" e "revise as funções do Cripto Control e melhore elas no site". Do que é
público sobre o Cripto Control saíram as ideias (radar de filtros por indicador, fundo semanal em cripto pequena,
volume de atenção, perfis day/swing/position); as versões daqui são NOSSAS e melhoram em três pontos:
1. Fórmula livre (formula.py), não só filtros prontos; vários filtros juntos numa fórmula só.
2. Volume "fora do normal" medido contra o PRÓPRIO normal do ativo (volume ÷ média de 20), não volume bruto.
3. Cada fórmula vem com o histórico honesto: nas vezes em que a condição COMEÇOU, o que o preço fez nas H barras
   seguintes, contra QUALQUER barra do mesmo universo e período (taxa-base), com teste e estabilidade nas metades
   (princípio 2). Sem diferença, a tela diz "sem vantagem estatística".

Nada de olhar o futuro na condição: ela só usa barras até a atual. O retorno À FRENTE só entra no estudo.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from . import formula as fm

HORIZONTE = {"1h": 24, "4h": 30, "1d": 20, "1sem": 13}          # barras à frente no estudo
BALDE = {"1h": "D", "4h": "D", "1d": "W-MON", "1sem": "M"}     # no máximo MAX_POR_BALDE casos por dia/semana/mês
MAX_POR_BALDE = 3
N_MIN = 30
ALFA = 0.05
MAX_BASE = 40_000                                                 # amostra da taxa-base para o teste (sorteio fixo)
MAX_LINHAS = 400

PRONTOS = [
    {"id": "alta_confirmada", "nome": "Tendência de alta (21 > 56 > 200)", "universo": "acoes", "intervalo": "1d",
     "formula": "fechamento > mm(fechamento, 21) e mm(fechamento, 21) > mm(fechamento, 56) e mm(fechamento, 56) > mm(fechamento, 200)",
     "descricao": "Preço acima da média de 21, e as médias de 21, 56 e 200 em fila — as mesmas médias do relatório de condições."},
    {"id": "baixa_confirmada", "nome": "Tendência de baixa (21 < 56 < 200)", "universo": "acoes", "intervalo": "1d",
     "formula": "fechamento < mm(fechamento, 21) e mm(fechamento, 21) < mm(fechamento, 56) e mm(fechamento, 56) < mm(fechamento, 200)",
     "descricao": "O espelho do anterior, para quem estuda o lado vendido."},
    {"id": "cruzamento_dourado", "nome": "Média de 50 cruzou a de 200 para cima (nesta barra)", "universo": "acoes", "intervalo": "1d",
     "formula": "cruza_acima(mm(fechamento, 50), mm(fechamento, 200))",
     "descricao": "O cruzamento clássico das médias longas, só no dia em que acontece."},
    {"id": "cruzamento_12_50", "nome": "Exponencial de 12 cruzou a de 50 para cima", "universo": "criptos", "intervalo": "4h",
     "formula": "cruza_acima(mme(fechamento, 12), mme(fechamento, 50))",
     "descricao": "Cruzamento curto, comum no cripto em 4 horas."},
    {"id": "ifr_sobrevenda_alta", "nome": "IFR abaixo de 30 com o preço acima da média de 200", "universo": "acoes", "intervalo": "1d",
     "formula": "ifr(14) < 30 e fechamento > mm(fechamento, 200)",
     "descricao": "Queda curta dentro de uma tendência longa de alta."},
    {"id": "ifr_sobrecompra_baixa", "nome": "IFR acima de 70 com o preço abaixo da média de 200", "universo": "acoes", "intervalo": "1d",
     "formula": "ifr(14) > 70 e fechamento < mm(fechamento, 200)",
     "descricao": "Subida curta dentro de uma tendência longa de baixa."},
    {"id": "retomada_mm21", "nome": "Voltou acima da média de 21 com IFR acima de 50", "universo": "criptos", "intervalo": "1d",
     "formula": "cruza_acima(fechamento, mm(fechamento, 21)) e ifr(14) > 50",
     "descricao": "Preço que estava abaixo da média de 21 e voltou para cima nesta barra, com força relativa acima do meio."},
    {"id": "fundo_semanal_cripto", "nome": "Cripto pequena com IFR semanal baixo e bitcoin em alta", "universo": "criptos", "intervalo": "1sem",
     "formula": "valor_mercado < 1e9 e ifr(14) <= 32 e btc > mm(btc, 21)",
     "descricao": "Moedas abaixo de US$ 1 bi com IFR semanal até 32, só quando o bitcoin está acima da própria média de 21 "
                  "semanas. O estudo abaixo diz se isso já funcionou — não suponha que funciona."},
    {"id": "volume_fora_do_normal", "nome": "Volume fora do normal (2× a média de 20)", "universo": "criptos", "intervalo": "1d",
     "formula": "volume_rel(20) >= 2",
     "descricao": "Atenção do mercado medida contra o normal do PRÓPRIO ativo: volume da barra ÷ média das 20 anteriores."},
    {"id": "maxima_52", "nome": "Fechou acima da máxima de 52 semanas", "universo": "acoes", "intervalo": "1d",
     "formula": "fechamento > maior(maxima, 252)[1]",
     "descricao": "Rompimento da maior máxima do último ano (sem contar a barra de hoje)."},
    {"id": "aperto_bollinger", "nome": "Bandas de Bollinger no aperto de 6 meses", "universo": "etfs", "intervalo": "1d",
     "formula": "largura_bb(20, 2) <= menor(largura_bb(20, 2), 126)[1]",
     "descricao": "Largura das bandas na menor marca dos últimos 6 meses: volatilidade comprimida (não diz o lado)."},
    {"id": "day_trade_volume_1h", "nome": "Hora com volume 3× o normal e IFR acima de 60", "universo": "criptos", "intervalo": "1h",
     "formula": "volume_rel(24) >= 3 e ifr(14) > 60",
     "descricao": "Para o perfil day trade: hora de volume anormal com força relativa alta."},
    # sessão 49: regras públicas e conhecidas, para o estudo abaixo dizer se elas se sustentam neste universo
    {"id": "momento_12_1", "nome": "Momento de 12 meses sem o último mês (acima de 30%)", "universo": "acoes", "intervalo": "1d",
     "formula": "variacao(fechamento[21], 231) > 30",
     "descricao": "O momento de Jegadeesh e Titman (1993): quanto subiu em 12 meses, pulando o mês mais recente, que "
                  "costuma devolver parte do movimento."},
    {"id": "canal_55", "nome": "Rompeu a máxima de 55 dias", "universo": "etfs", "intervalo": "1d",
     "formula": "fechamento > maior(maxima, 55)[1]",
     "descricao": "O rompimento de canal de Donchian, a regra lenta dos “Turtles”. A barra de hoje não entra na máxima."},
    {"id": "tendencia_perto_da_maxima", "nome": "Em tendência e perto da máxima do ano", "universo": "acoes", "intervalo": "1d",
     "formula": "fechamento > mm(fechamento, 50) e mm(fechamento, 50) > mm(fechamento, 150) e mm(fechamento, 150) > mm(fechamento, 200) "
                "e fechamento >= 0.75 * maior(maxima, 252) e fechamento >= 1.3 * menor(minima, 252)",
     "descricao": "Médias de 50, 150 e 200 em fila, preço a até 25% da máxima de um ano e pelo menos 30% acima da mínima."},
    {"id": "calma_em_alta", "nome": "Pouca oscilação e acima da média de 200", "universo": "acoes", "intervalo": "1d",
     "formula": "desvio(variacao(fechamento, 1), 63) < 1 e fechamento > mm(fechamento, 200)",
     "descricao": "Ações que oscilam menos de 1% por dia (desvio padrão de 63 pregões), do estudo do efeito da baixa "
                  "volatilidade, só com a tendência longa de alta."},
]

PERFIS = [
    {"id": "1h", "nome": "Day trade", "detalhe": "velas de 1 hora"},
    {"id": "4h", "nome": "Swing", "detalhe": "velas de 4 horas"},
    {"id": "1d", "nome": "Position", "detalhe": "velas diárias"},
    {"id": "1sem", "nome": "Longo prazo", "detalhe": "velas semanais"},
]


# ------------------------------------------------------------------ colunas fixas da tabela
def colunas(d: fm.Dados) -> pd.DataFrame:
    """Uma linha por ativo, na ÚLTIMA barra de cada um: preço, variação, IFR 14, volume relativo, médias."""
    c = d.fechamento
    ifr14 = fm.ifr(c, 14)
    volrel = fm._volume_rel(d, 20)
    mm21, mm56, mm200 = fm.mm(c, 21), fm.mm(c, 56), fm.mm(c, 200)
    linhas = {}
    for t in c.columns:
        s = c[t]
        ult = s.last_valid_index()
        if ult is None:
            continue
        i = c.index.get_loc(ult)
        ant = s.iloc[:i].dropna()

        def v(x):
            y = x[t].iloc[i]
            return float(y) if pd.notna(y) and np.isfinite(y) else None
        preco = float(s.iloc[i])
        m200 = v(mm200)
        linhas[t] = {"preco": preco, "barra": ult,
                     "var": (preco / float(ant.iloc[-1]) - 1) * 100 if len(ant) and ant.iloc[-1] > 0 else None,
                     "ifr": v(ifr14), "vol_rel": v(volrel),
                     "dist_mm200": (preco / m200 - 1) * 100 if m200 else None,
                     "mm21": None if v(mm21) is None else preco > v(mm21),
                     "mm56": None if v(mm56) is None else preco > v(mm56),
                     "mm200": None if m200 is None else preco > m200,
                     "barras": int(s.notna().sum())}
    return pd.DataFrame.from_dict(linhas, orient="index")


# ------------------------------------------------------------------ quem passa agora
def agora(cond: pd.DataFrame, fech: pd.DataFrame) -> pd.DataFrame:
    """Para cada ativo, na sua última barra: passa? entrou nesta barra? há quantas barras seguidas passa?"""
    out = {}
    for t in cond.columns:
        ult = fech[t].last_valid_index()
        if ult is None:
            continue
        i = fech.index.get_loc(ult)
        col = cond[t].to_numpy()[: i + 1]
        if not col[-1]:
            out[t] = {"passa": False, "seguidas": 0, "entrou": False}
            continue
        falsos = np.flatnonzero(~col)
        seguidas = len(col) - (falsos[-1] + 1 if len(falsos) else 0)
        out[t] = {"passa": True, "seguidas": int(seguidas), "entrou": seguidas == 1}
    return pd.DataFrame.from_dict(out, orient="index")


# ------------------------------------------------------------------ o que aconteceu depois
def _inicios(cond: pd.DataFrame, horizonte: int) -> list[tuple[pd.Timestamp, str, int]]:
    """Barras em que a condição COMEÇOU (era falsa na anterior), sem repetir o mesmo ativo dentro do horizonte."""
    comeco = (cond & ~cond.shift(1, fill_value=False)).to_numpy()
    out = []
    for j, t in enumerate(cond.columns):
        ultimo = -10**9
        for i in np.flatnonzero(comeco[:, j]):
            if i - ultimo >= horizonte:
                out.append((cond.index[i], t, int(i)))
                ultimo = i
    return out


def estudo(cond: pd.DataFrame, fech: pd.DataFrame, intervalo: str, aquecimento: int, semente: int = 23) -> dict:
    """Retorno das H barras seguintes nos começos da condição × em qualquer barra (taxa-base), mesmo universo e período.

    - Começo = a condição era falsa na barra anterior (estar "dentro" por 30 barras seguidas conta uma vez).
    - Mesmo ativo: um caso por horizonte. Universo inteiro: no máximo MAX_POR_BALDE casos por dia/semana/mês
      (sorteio fixo) — um dia de pânico geral não vira 300 casos "independentes".
    - Barras de aquecimento (indicador ainda sem histórico) ficam fora da base.
    - Teste de Mann-Whitney (bilateral) e a diferença de "subiu" nas duas metades do período, que precisa ter o mesmo
      sinal nas duas (princípio 2)."""
    h = HORIZONTE[intervalo]
    if fech.empty or len(fech) <= h + aquecimento:
        return {"n": 0, "horizonte": h, "veredito": "poucos_casos", "texto": "histórico curto para estudar a fórmula."}
    fech = fech.where(fech > 0)                      # preço zero ou negativo (moeda morta, erro da fonte) fica fora
    fut = (fech.shift(-h) / fech - 1).replace([np.inf, -np.inf], np.nan)
    # base: barras com retorno à frente e depois do aquecimento de cada ativo
    conta = fech.notna().cumsum()
    valido = fut.notna() & (conta > aquecimento)
    base_v = fut.where(valido)
    base = base_v.stack().dropna()
    inicios = [(dt, t, i) for dt, t, i in _inicios(cond & valido, h)]
    if not inicios or base.empty:
        return {"n": 0, "horizonte": h, "veredito": "poucos_casos", "n_base": int(len(base)),
                "texto": "a condição não começou nenhuma vez com retorno à frente conhecido."}
    ev = pd.DataFrame(inicios, columns=["data", "ticker", "i"])
    ev["ret"] = [fut.iat[i, fut.columns.get_loc(t)] for _, t, i in inicios]
    ev = ev.dropna(subset=["ret"])
    rng = np.random.default_rng(semente)
    ev["sorteio"] = rng.random(len(ev))
    ev["balde"] = pd.DatetimeIndex(ev["data"]).to_period(BALDE[intervalo]).astype(str)
    total_antes = len(ev)
    ev = ev.sort_values(["balde", "sorteio"]).groupby("balde", group_keys=False).head(MAX_POR_BALDE)
    r = ev["ret"].to_numpy()
    b = base.to_numpy()
    amostra = b if len(b) <= MAX_BASE else rng.choice(b, MAX_BASE, replace=False)

    def resumo(x):
        return {"subiu": float((x > 0).mean()), "mediana": float(np.median(x) * 100), "media": float(np.mean(x) * 100)}
    out = {"n": int(len(r)), "n_antes_do_limite": int(total_antes), "n_base": int(len(b)), "horizonte": h,
           "casos": resumo(r) if len(r) else None, "base": resumo(b),
           "de": str(pd.Timestamp(fech.index[0]).date()), "ate": str(pd.Timestamp(fech.index[-1 - h]).date())}
    if len(r) < N_MIN:
        out.update(veredito="poucos_casos", p=None,
                   texto=f"só {len(r)} casos (mínimo {N_MIN}) — pouco para separar de acaso.")
        return out
    p = float(stats.mannwhitneyu(r, amostra, alternative="two-sided").pvalue)
    # metades do período (pelo tempo): a diferença de "subiu" precisa ter o mesmo sinal nas duas
    corte = ev["data"].sort_values().iloc[len(ev) // 2]
    datas_base = pd.DatetimeIndex(base.index.get_level_values(0))
    metades = []
    for primeira in (True, False):
        sel_ev = (ev["data"] < corte) if primeira else (ev["data"] >= corte)
        sel_b = np.asarray((datas_base < corte) if primeira else (datas_base >= corte))
        x, bm = ev.loc[sel_ev, "ret"].to_numpy(), b[sel_b]
        metades.append(None if len(x) < 5 or len(bm) == 0 else float((x > 0).mean() - (bm > 0).mean()))
    dif = out["casos"]["subiu"] - out["base"]["subiu"]
    estavel = all(m is not None and np.sign(m) == np.sign(dif) and m != 0 for m in metades)
    out.update(p=p, diferenca=float(dif), metades=metades, estavel=bool(estavel))
    if p < ALFA and estavel:
        out["veredito"] = "diferenca"
        lado = "MAIS" if out["casos"]["mediana"] > out["base"]["mediana"] else "MENOS"
        out["texto"] = (f"depois que a condição começou, o preço subiu {lado} do que numa barra qualquer "
                        f"(p = {p:.3f}, igual nas duas metades do período). Vale para ESTA fórmula, escolhida antes de "
                        "olhar o resultado; testar muitas até uma passar engana.")
    else:
        out["veredito"] = "sem_vantagem"
        motivo = "o resultado muda entre as metades do período" if p < ALFA else f"p = {p:.2f}"
        out["texto"] = f"sem vantagem estatística sobre uma barra qualquer ({motivo})."
    return out
