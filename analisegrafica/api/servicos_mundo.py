"""Casos de uso da aba "Mundo e inflação" e do mapa de relações da carteira (sessão 49).

Cada painel tem a própria rota (princípio 6): o índice geopolítico fora do ar não apaga a inflação. O `servicos` é
chamado por módulo (`s.`) para a troca nos testes alcançar.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from ..acesso import carteira as ac_carteira
from ..analise import geopolitica, inflacao, mapa_relacoes
from ..dados import bcb, fred, gpr, precos
from . import servicos as s
from .servicos import limpo, memo_ttl


@memo_ttl(6 * 3600, velho_max=48 * 3600)
def risco_geopolitico() -> dict:
    return limpo({**geopolitica.resumo(gpr.diario()), "credito": gpr.CREDITO, "pagina": gpr.PAGINA})


def _ultimo(serie: pd.Series) -> float | None:
    x = serie.dropna()
    return float(x.iloc[-1]) if len(x) else None


@memo_ttl(3 * 3600, velho_max=24 * 3600)
def inflacao_juro_real() -> dict:
    """IPCA e IGP-M (SGS 433 e 189), CPI (FRED), meta Selic (SGS 432) e Fed Funds (DFF)."""
    avisos: list[str] = []

    def buscar(rotulo: str, func, codigo: str) -> pd.Series:
        try:
            return func(codigo)
        except Exception as e:  # noqa: BLE001 — uma série fora deixa só a linha dela sem dado
            avisos.append(f"{rotulo}: {type(e).__name__}")
            return pd.Series(dtype=float, index=pd.DatetimeIndex([]))

    ipca, igpm = buscar("IPCA", bcb.serie, "433"), buscar("IGP-M", bcb.serie, "189")
    # 12 meses sem ajuste sazonal (CPIAUCNS), que é o número da manchete; o do mês, com ajuste (CPIAUCSL)
    cpi, cpi_sa = buscar("CPI", fred.serie, "CPIAUCNS"), buscar("CPI do mês", fred.serie, "CPIAUCSL")
    selic, ff = _ultimo(buscar("Selic", bcb.serie, "432")), _ultimo(buscar("Fed Funds", fred.serie, "DFF"))
    cpi_mes = ((cpi_sa / cpi_sa.shift(1) - 1) * 100).dropna() if len(cpi_sa) else None
    itens = [
        {"id": "ipca", "pais": "BR", **inflacao.medida(inflacao.acumulado_12m(ipca), ipca)},
        {"id": "igpm", "pais": "BR", **inflacao.medida(inflacao.acumulado_12m(igpm), igpm)},
        {"id": "cpi", "pais": "US", **inflacao.medida(inflacao.indice_12m(cpi), cpi_mes)},
    ]
    doze = {i["id"]: i.get("doze") for i in itens}
    return limpo({"itens": itens, "avisos": avisos,
                  "juros": [{"pais": "BR", "juro": selic, "inflacao": doze["ipca"], "real": inflacao.juro_real(selic, doze["ipca"])},
                            {"pais": "US", "juro": ff, "inflacao": doze["cpi"], "real": inflacao.juro_real(ff, doze["cpi"])}]})


def _fechamento_do_dia(c: pd.Series, a) -> pd.Series:
    """O fechamento no dia CERTO. Nos pares "=X", o "close" diário do Yahoo é o preço do COMEÇO do dia (medido em
    23/12/2026: EUR/USD × FXE dá 0,10 no mesmo dia e 0,89 com a data seguinte; USD/BRL × PTAX, o mesmo). Sem isto, o
    câmbio parece não ter relação com nada. O DXY vem na data certa."""
    return c.shift(-1).dropna() if a.ticker.upper().endswith("=X") else c


def relacoes_carteira(uid: str, cid: str, periodo: str = "1a") -> dict:
    """O mapa de relações dos ativos da carteira. Não guarda nada: é calculado na hora."""
    cart = ac_carteira.ver(uid, cid)  # dono ou "não encontrada"
    tickers = [i["ticker"] for i in cart["itens"]]

    def um(t: str):
        try:
            a = s.ativo(t)
            return t, _fechamento_do_dia(s.so_fechados(precos.historico_grafico(a.ticker, "1d"), a)["close"], a)
        except Exception:  # noqa: BLE001 — um ativo sem histórico não derruba o mapa: aparece em "sem_dados"
            return t, None

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(um, tickers))
    fech = pd.DataFrame({t: c for t, c in res if c is not None and len(c)})
    vazio = {"ok": False, "fora": [], "motivo": "poucos_ativos", "dias": 0}
    return limpo({"carteira": {"id": cart["id"], "nome": cart["nome"]}, "periodo": periodo,
                  "sem_dados": [t for t, c in res if c is None or not len(c)],
                  **(mapa_relacoes.calcular(fech, periodo) if fech.shape[1] else vazio)})
