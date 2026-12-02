"""Alertas de média móvel (sessão 16) — puro, sem I/O.

A média do dia é a dos fechamentos JÁ FECHADOS (até o pregão anterior): fica fixa durante o pregão, como uma linha no
gráfico, e não "anda junto" com o preço de agora. Simples = a mesma MM do gráfico do app; exponencial = pandas
`ewm(span=n, adjust=False)`, sobre o histórico inteiro (10 anos), que é como os gráficos costumam desenhar a MME.

"Chegou à média" no pregão = a faixa do dia (mínima..máxima) passou pela média (± margem), ou o preço cruzou a média
desde o fechamento anterior (inclusive num salto de abertura, que a faixa do dia não mostra). Descreve uma condição;
não diz o que fazer.
"""
from __future__ import annotations

import pandas as pd


def nivel(fechamentos: pd.Series, periodo: int, tipo: str = "simples", antes_de: pd.Timestamp | None = None) -> float | None:
    """Média dos fechamentos anteriores a `antes_de` (o pregão de agora). None se não há `periodo` fechamentos."""
    c = fechamentos.dropna()
    if antes_de is not None:
        c = c[c.index < antes_de]
    if len(c) < periodo:
        return None
    if tipo == "simples":
        return float(c.iloc[-periodo:].mean())
    return float(c.ewm(span=periodo, adjust=False, min_periods=periodo).mean().iloc[-1])


def avaliar(media: float, anterior: float, preco: float, minima: float | None = None, maxima: float | None = None,
            margem_pct: float = 0.0) -> str | None:
    """Como o preço chegou à média neste pregão — ou None. `anterior` = fechamento do pregão anterior.

    - cruzou_para_cima / cruzou_para_baixo: fechou de um lado ontem e está do outro agora;
    - tocou_de_cima / tocou_de_baixo: a faixa do dia encostou na média e o preço voltou para o lado de onde veio;
    - perto_de_cima / perto_de_baixo: só com margem — a faixa do dia chegou a até `margem_pct`% da média sem tocá-la.
    """
    if anterior < media <= preco:
        return "cruzou_para_cima"
    if anterior > media >= preco:
        return "cruzou_para_baixo"
    lado = "de_cima" if anterior > media else "de_baixo"
    lo = min(x for x in (minima, preco) if x is not None)
    hi = max(x for x in (maxima, preco) if x is not None)
    if lo <= media <= hi:
        return f"tocou_{lado}"
    folga = media * margem_pct / 100
    if folga > 0 and lo - folga <= media <= hi + folga:
        return f"perto_{lado}"
    return None


def distancia(preco: float, media: float) -> float:
    """Quanto o preço está acima (+) ou abaixo (−) da média, em fração."""
    return preco / media - 1


def alvo_atingido(valor: float, direcao: str, preco: float, minima: float | None, maxima: float | None, dia: str,
                  obs_dia: str | None, obs_min: float | None, obs_max: float | None) -> bool:
    """Preço-alvo (sessão 27): o preço chegou ao alvo DEPOIS de o alerta ser ligado? `direcao` = 'sobe' ou 'cai'.

    - o preço de agora já passou do alvo → sim;
    - 1ª conferência (`obs_dia` vazio): só o preço de agora — a máxima/mínima do pregão pode ser de ANTES do alerta;
    - mesmo pregão da conferência anterior: uma máxima (mínima) NOVA, além da já vista (`obs_max`/`obs_min`), no alvo;
    - pregão seguinte ao da conferência anterior: a faixa inteira dele (começou depois). Cotação de pregão ANTERIOR ao
      já visto (fonte atrasada) não conta.
    """
    return _passou(valor, direcao == "sobe", False, preco, minima, maxima, dia, obs_dia, obs_min, obs_max)


def alvo_rearmado(valor: float, direcao: str, preco: float, minima: float | None, maxima: float | None, dia: str,
                  obs_dia: str | None, obs_min: float | None, obs_max: float | None) -> bool:
    """Preço-alvo com REPETIR: depois de um aviso, o preço voltou para o OUTRO lado do alvo (estritamente: abaixo dele,
    se o alerta é de subida)? Mesmas regras de "só o que veio depois" do `alvo_atingido` (a referência `obs_*` é a faixa
    vista no aviso)."""
    return _passou(valor, direcao != "sobe", True, preco, minima, maxima, dia, obs_dia, obs_min, obs_max)


def _passou(valor: float, para_cima: bool, estrito: bool, preco: float, minima: float | None, maxima: float | None,
            dia: str, obs_dia: str | None, obs_min: float | None, obs_max: float | None) -> bool:
    def alem(x: float) -> bool:
        if para_cima:
            return x > valor if estrito else x >= valor
        return x < valor if estrito else x <= valor

    if alem(preco):
        return True
    extremo = maxima if para_cima else minima
    if extremo is None or not obs_dia:
        return False
    if dia > obs_dia:
        return alem(extremo)
    if dia < obs_dia:
        return False
    visto = obs_max if para_cima else obs_min
    if visto is None:
        return False
    return (extremo > visto if para_cima else extremo < visto) and alem(extremo)
