"""Casos de uso do Rastreador (sessão 23): rodar uma fórmula num universo de ativos e estudar o histórico dela.

Arquivo próprio (e não mais linhas em `servicos.py`, que a revisão do ECC apontou como grande demais — achado 4.4).

Universos: as maiores ações dos EUA (screener da Nasdaq, o mesmo do Valor de mercado), criptos e ETFs (as listas do
Valor de mercado, sem stablecoins) e as carteiras da própria pessoa. O tamanho cai no intradiário (o Yahoo entrega
barras de 1 h ativo a ativo: 500 ações em 1 h levariam minutos).
"""
from __future__ import annotations

import dataclasses
import logging
from datetime import datetime, timezone

import pandas as pd

from ..acesso import carteira as ac_carteira
from ..analise import formula as fm, rastreador as ra
from ..dados import barras_lote as bl, catalogo
from ..dados import valor_mercado as dd_vm
from .servicos import limpo, memo_ttl

UNIVERSOS = {
    "acoes": "Ações dos EUA (as maiores por valor de mercado, REITs incluídos)",
    "criptos": "Criptos (as maiores, sem stablecoins nem moedas “embrulhadas”)",
    "etfs": "ETFs dos EUA (os maiores por patrimônio, fora os de renda fixa)",
    "renda_fixa": "ETFs de renda fixa (títulos)",
    "carteira": "Uma carteira sua",
}
TAMANHO = {
    "acoes": {"1h": 150, "4h": 150, "1d": 500, "1sem": 500},
    "criptos": {"1h": 100, "4h": 100, "1d": 150, "1sem": 150},
    "etfs": {"1h": 100, "4h": 100, "1d": 200, "1sem": 200},
    "renda_fixa": {"1h": 60, "4h": 60, "1d": 100, "1sem": 100},
}
log = logging.getLogger(__name__)
# de quanto em quanto tempo um rastreador salvo é rodado de novo (= a validade das barras de cada tempo gráfico)
REAVALIAR_MIN = {"1h": 15, "4h": 30, "1d": 60, "1sem": 360}
NOTA = ("Descreve condições nos preços; não é recomendação de compra ou venda. A última barra pode estar em andamento "
        "(o pregão ou a hora ainda não fecharam) e a condição pode deixar de valer até o fechamento.")


@memo_ttl(3600, velho_max=12 * 3600)
def _lista(universo: str) -> pd.DataFrame:
    """ticker, nome, valor_mercado — do maior para o menor."""
    if universo == "acoes":
        df = dd_vm.lista(max(TAMANHO["acoes"].values()))
        df = df.assign(nome=df["nome"].map(catalogo._nome_limpo))
    else:
        u = catalogo.universo_valor(universo)
        df = pd.concat([u["detalhe"], u["outros"]], ignore_index=True)
    df = df[["ticker", "nome", "valor_mercado"]].dropna(subset=["ticker"])
    return df.sort_values("valor_mercado", ascending=False).drop_duplicates("ticker").reset_index(drop=True)


@memo_ttl(900, velho_max=6 * 3600)
def _painel(intervalo: str, tickers: tuple[str, ...]) -> dict:
    lote = bl.barras(list(tickers), intervalo)
    if intervalo == "1d":      # aqui os ativos dividem um painel só: um dia furado na fonte apagaria as médias de todos
        lote = bl.sem_barras_furadas(lote)
    d = fm.Dados(lote["open"], lote["high"], lote["low"], lote["close"], lote["volume"])
    return {"dados": d, "colunas": ra.colunas(d)}


def _contexto(nomes: set[str], intervalo: str) -> dict[str, pd.Series]:
    out = {}
    for nome in sorted(nomes & set(fm.CONTEXTO)):
        p = _painel(intervalo, (fm.CONTEXTO[nome],))
        c = p["dados"].fechamento
        if c.shape[1]:
            out[nome] = c.iloc[:, 0].dropna()
    return out


def _valores_de_mercado(tickers: list[str]) -> pd.Series:
    """Para a carteira: valor de mercado de quem estiver nas listas (ações, criptos, ETFs)."""
    achados = {}
    for u in ("acoes", "criptos", "etfs", "renda_fixa"):
        faltam = [t for t in tickers if t not in achados]
        if not faltam:
            break
        try:
            df = _lista(u)
        except Exception:  # noqa: BLE001 — sem a lista: o ativo fica sem valor de mercado
            continue
        achados.update(df[df["ticker"].isin(faltam)].set_index("ticker")["valor_mercado"].to_dict())
    return pd.Series(achados, dtype=float)


def _universo(uid: str, universo: str, intervalo: str, carteira: str | None) -> tuple[pd.DataFrame, str]:
    if universo == "carteira":
        if not carteira:
            raise ValueError("escolha a carteira")
        c = ac_carteira.ver(uid, carteira)   # confere o dono: a de outra pessoa responde "não encontrada"
        ts = [x["ticker"] for x in c["itens"]]
        if not ts:
            raise ValueError("a carteira está vazia")
        return pd.DataFrame({"ticker": ts, "nome": ts, "valor_mercado": float("nan")}), f"carteira “{c['nome']}”"
    if universo not in TAMANHO:
        raise ValueError(f"universo deve ser um de {list(UNIVERSOS)}")
    n = TAMANHO[universo][intervalo]
    return _lista(universo).head(n).copy(), f"{UNIVERSOS[universo]} — {n} maiores"


def _ordem(x: dict) -> float:
    """Do maior valor de mercado para o menor; sem valor no fim."""
    v = x["valor_mercado"]
    return -float(v) if v is not None and v == v else float("inf")


def rastrear(uid: str, universo: str, intervalo: str, texto: str, carteira: str | None = None) -> dict:
    if intervalo not in bl.INTERVALOS:
        raise ValueError(f"tempo gráfico deve ser um de {list(bl.INTERVALOS)}")
    f = fm.compilar(texto)
    lista, descricao = _universo(uid, universo, intervalo, carteira)
    if universo == "carteira" and "valor_mercado" in f.usa:
        vm = _valores_de_mercado(lista["ticker"].tolist())
        lista["valor_mercado"] = lista["ticker"].map(vm)
    nomes = dict(zip(lista["ticker"], lista["nome"]))
    vms = lista.set_index("ticker")["valor_mercado"]
    ctx = _contexto(set(f.usa), intervalo)
    falta_ctx = sorted((set(f.usa) & set(fm.CONTEXTO)) - set(ctx))
    if falta_ctx:
        raise dd_vm.FonteIndisponivel(f"sem as barras de {', '.join(falta_ctx)} agora (Yahoo fora?)")
    # um grupo por calendário (sessão 29: a B3 tem feriados e pregão próprios — não se mistura com Nova York)
    grupos = [g for c in ("cripto", "eua", "b3", "cambio") if (g := [t for t in lista["ticker"] if bl.calendario(t) == c])]
    linhas, estudos, sem_dados, curtos, com_dados, ultima = [], [], [], 0, 0, None
    for g in grupos:
        p = _painel(intervalo, tuple(sorted(g)))
        d: fm.Dados = dataclasses.replace(p["dados"], extras=ctx, valor_mercado=vms)
        col = p["colunas"]
        sem_dados += [t for t in g if t not in col.index]
        if col.empty:
            continue
        com_dados += len(col)
        curtos += int((col["barras"] <= f.aquecimento).sum())
        cond = fm.avaliar(f, d)
        ag = ra.agora(cond, d.fechamento)
        est = ra.estudo(cond, d.fechamento, intervalo, f.aquecimento)
        est["grupo"] = {"cripto": "criptos", "eua": "ações e ETFs", "b3": "Brasil (B3)", "cambio": "moedas (câmbio)"}[bl.calendario(g[0])]
        estudos.append(est)
        fim = d.fechamento.index[-1]
        ultima = fim if ultima is None or fim > ultima else ultima
        passam = ag.index[ag["passa"]] if len(ag) else []
        for t in passam:
            c = col.loc[t]
            linhas.append({"ticker": t, "nome": nomes.get(t, t), "preco": c["preco"], "var": c["var"], "ifr": c["ifr"],
                           "vol_rel": c["vol_rel"], "dist_mm200": c["dist_mm200"], "mm21": c["mm21"], "mm56": c["mm56"],
                           "mm200": c["mm200"], "valor_mercado": vms.get(t), "seguidas": int(ag.at[t, "seguidas"]),
                           "entrou": bool(ag.at[t, "entrou"]), "barra": str(c["barra"])})
    linhas.sort(key=_ordem)
    return limpo({
        "universo": universo, "descricao": descricao, "intervalo": intervalo, "nome_intervalo": bl.INTERVALOS[intervalo]["nome"],
        "formula": f.texto, "lida_como": f.normal, "aquecimento": f.aquecimento,
        "n_universo": int(len(lista)), "n_com_dados": com_dados, "n_curto": curtos, "sem_dados": sem_dados[:50],
        "total": len(linhas), "linhas": linhas[:ra.MAX_LINHAS], "cortado": len(linhas) > ra.MAX_LINHAS,
        "estudos": estudos, "horizonte": ra.HORIZONTE[intervalo], "dados_ate": str(ultima) if ultima is not None else None,
        "nota": NOTA, "fonte": "Yahoo Finance (barras em lote, preços ajustados); listas: Nasdaq e Yahoo",
    })


def ajuda() -> dict:
    return {"prontos": ra.PRONTOS, "perfis": ra.PERFIS, "universos": UNIVERSOS, "tamanho": TAMANHO,
            "horizonte": ra.HORIZONTE, "linguagem": fm.ajuda(), "max_caracteres": fm.MAX_CARACTERES}


# ------------------------------------------------------------------ rastreadores salvos (alertas)
def avaliar_salvos(agora: datetime | None = None) -> dict:
    """Roda os rastreadores com "avisar" ligado (de todo mundo) e grava um aviso por ativo que COMEÇOU a passar na
    última barra. Chamado pelo avaliador dos alertas (servicos_alertas.Avaliador), a cada volta; cada rastreador só
    roda de novo depois de REAVALIAR_MIN do tempo gráfico dele. Um rastreador com erro não para os outros."""
    from ..acesso import rastreadores as ac_r

    agora = agora or datetime.now(timezone.utc)
    lista = ac_r.para_avaliar()
    rodados = novos = erros = 0
    for r in lista:
        if r["avaliado_em"]:
            idade_min = (agora - datetime.fromisoformat(r["avaliado_em"])).total_seconds() / 60
            if idade_min < REAVALIAR_MIN.get(r["intervalo"], 60):
                continue
        try:
            res = rastrear(r["usuario_id"], r["universo"], r["intervalo"], r["formula"], r["carteira_id"])
        except Exception:  # noqa: BLE001 — fonte fora, carteira vazia: tenta na próxima volta
            erros += 1
            log.warning("rastreador salvo %s não rodou", r["id"], exc_info=True)
            continue
        itens = [{"ticker": x["ticker"], "barra": x["barra"], "preco": x["preco"]} for x in res["linhas"] if x["entrou"]]
        novos += ac_r.registrar_avisos(r, itens)
        ac_r.marcar_avaliado(r["id"])
        rodados += 1
    if lista:
        ac_r.limpar_antigos()
    return {"rastreadores": len(lista), "rodados": rodados, "novos": novos, "erros": erros}
