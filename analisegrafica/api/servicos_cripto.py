"""Casos de uso da área "Cripto ao vivo" (sessão 13). Mede e conta, NÃO prevê direção: todo número estimado leva
o rótulo de confiança (frequência real × modelo, "poucos casos", "agregado", "sem leitura", "só OKX")."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from .. import config_cripto as cfg
from ..analise import cripto_vivo as cv
from ..analise import livro_tempo as an_lt
from ..coletor_cripto import Coletor
from ..dados import base_mercado as base
from ..dados import hyperliquid as hl
from .servicos import limpo, memo_ttl

COLETOR = Coletor()
TIPOS_ALERTA = ("apoio_retirado", "venda_retirada")
PRINCIPIO = "mede e conta, não prevê direção"
RODAPE = (f"ordens no livro da Hyperliquid, lidas a cada {cfg.LEITURA_S} s · parede pode sumir · liquidações reais só da "
          "OKX (o mercado todo é maior) · não prevê direção")


def _moeda(texto: str) -> str:
    m = (texto or "").upper().removesuffix("-USD")
    if m not in cfg.MOEDAS:
        raise ValueError(f"moeda fora da lista ao vivo: {texto!r} (use {', '.join(cfg.MOEDAS)})")
    return m


def _agora_ms() -> int:
    return int(time.time() * 1000)


@memo_ttl(10, velho_max=30)   # preço ao vivo: no máximo 30 s de atraso enquanto atualiza
def _contextos() -> dict:
    return hl.contextos()


_VELAS: dict[tuple[str, str], object] = {}   # histórico de velas por (moeda, tempo): atualizado só na ponta


def _velas_incremental(moeda: str, tempo: str):
    """Sessão 14: a primeira leitura baixa 5.000 velas; depois, só as 30 últimas, emendadas (cripto não tem ajuste
    de dividendo, então as velas fechadas não mudam)."""
    velho = _VELAS.get((moeda, tempo))
    if velho is not None and len(velho) > 50:
        try:
            novo = hl.velas(moeda, tempo, 30)
            if len(novo) and novo.index[0] <= velho.index[-1]:       # encaixa: há sobreposição
                junto = pd.concat([velho.loc[velho.index < novo.index[0]], novo])
                junto = junto[~junto.index.duplicated(keep="last")].iloc[-5000:]
                _VELAS[(moeda, tempo)] = junto
                return junto
        except Exception:  # noqa: BLE001 — falhou a ponta: baixa tudo
            pass
    df = hl.velas(moeda, tempo, 5000)
    _VELAS[(moeda, tempo)] = df
    return df


@memo_ttl(300)
def _velas(moeda: str, tempo: str):
    return _velas_incremental(moeda, tempo)


@memo_ttl(1800)
def _diario(moeda: str):
    return _velas_incremental(moeda, "1d")


def _rsis(moeda: str) -> dict[str, cv.RsiAoVivo]:
    d = _diario(moeda)
    return {"1w": cv.RsiAoVivo(cv.semanal(d)["close"]), "1d": cv.RsiAoVivo(d["close"]),
            "4h": cv.RsiAoVivo(_velas(moeda, "4h")["close"]), "15m": cv.RsiAoVivo(_velas(moeda, "15m")["close"])}


def _rsi_lista(rsis: dict, preco: float) -> list[dict]:
    out = []
    for tempo in cfg.RSI_TEMPOS:
        r = rsis[tempo]
        v = r.em(preco)
        out.append({"tempo": tempo, "rsi": v, "anterior": r.anterior, "zona": list(cv.zona(tempo)),
                    "leitura": cv.leitura_rsi(tempo, v), "seta": None if v is None or r.anterior is None else
                    ("▲" if v > r.anterior else "▼" if v < r.anterior else "=")})
    return out


def _projetado(rsis: dict, nivel: float) -> dict:
    return {t: {"rsi": rsis[t].em(nivel), "leitura": cv.leitura_rsi(t, rsis[t].em(nivel))} for t in cfg.RSI_TEMPOS}


# ------------------------------------------------------------------ grade de moedas
def lista() -> dict:
    ctx = _contextos()
    agora = _agora_ms()
    recentes = base.eventos(cfg.MOEDAS, agora - 15 * 60_000)

    def card(m: str) -> dict:
        c = ctx.get(m)
        if not c:
            return {"moeda": m, "erro": "a Hyperliquid não lista esta moeda agora"}
        out = {"moeda": m, "preco": c["meio"], "variacao_24h": c["meio"] / c["ontem"] - 1 if c["ontem"] else None,
               "funding_h": c["funding_h"], "oi_usd": c["oi_usd"], "volume_24h": c["volume_24h"]}
        try:
            out["rsi_15m"] = cv.RsiAoVivo(_velas(m, "15m")["close"]).em(c["meio"])
            out["rsi_4h"] = cv.RsiAoVivo(_velas(m, "4h")["close"]).em(c["meio"])
        except Exception:  # noqa: BLE001 — card sem RSI, mas aparece
            out["rsi_15m"] = out["rsi_4h"] = None
        ult = COLETOR.ultima.get(m)
        if ult and agora - ult["ts"] < 120_000:
            pw = cv.paredes(ult["faixas"], c["meio"], 1)
            out["apoio"] = pw["apoio"][0]["min"] if pw["apoio"] else None
            out["venda"] = pw["venda"][0]["max"] if pw["venda"] else None
        alertas = [e for e in recentes if e["moeda"] == m and e["tipo"] in TIPOS_ALERTA]
        out["alerta"] = bool(alertas)          # borda de alerta = parede retirada nos últimos 15 min
        out["alertas"] = len(alertas)
        out["rsi_15m_leitura"] = cv.leitura_rsi("15m", out.get("rsi_15m"))
        out["rsi_4h_leitura"] = cv.leitura_rsi("4h", out.get("rsi_4h"))
        return out

    with ThreadPoolExecutor(4) as ex:
        cards = list(ex.map(card, cfg.MOEDAS))
    return limpo({"moedas": cards, "principio": PRINCIPIO, "leitura_s": cfg.LEITURA_S, "rodape": RODAPE,
                  "coletor": {"rodando": COLETOR.rodando, "abertas": sorted(COLETOR._abertas())}})


# ------------------------------------------------------------------ painel de uma moeda
def painel(texto: str) -> dict:
    m = _moeda(texto)
    COLETOR.vigiar(m)
    ctx = _contextos().get(m)
    if not ctx:
        raise LookupError(f"{m}: a Hyperliquid não lista esta moeda agora")
    with ThreadPoolExecutor(4) as ex:  # 1ª abertura: os quatro históricos ao mesmo tempo (depois vêm do cache)
        list(ex.map(lambda a: a[0](*a[1:]), [(_velas, m, "15m"), (_velas, m, "1h"), (_velas, m, "4h"), (_diario, m)]))
    agora = _agora_ms()
    ult = COLETOR.ultima.get(m)
    if not ult or agora - ult["ts"] > 2 * cfg.LEITURA_S * 1000:
        ult = COLETOR.foto(m, ctx)  # primeira vez (ou coletor parado): lê agora
    if m not in COLETOR.liq_lida:
        try:
            COLETOR.liquidacoes(m)
        except Exception as e:  # noqa: BLE001 — sem OKX, o painel sai sem liquidações reais
            COLETOR.erros[f"{m}:liq"] = Coletor._erro(e)
    agora = max(agora, ult["ts"])  # o relógio da Hyperliquid pode estar um pouco à frente do daqui
    preco, passo, fx = ctx["meio"], ult["passo"], ult["faixas"]
    rsis = _rsis(m)
    v1h, v4h = _velas(m, "1h"), _velas(m, "4h")
    toques = {1: cv.Toque(v1h, 1), 4: cv.Toque(v1h, 4), 24: cv.Toque(v1h, 24), 168: cv.Toque(v4h, 42)}

    # liquidações reais por faixa (OKX)
    liqs = base.liquidacoes(m, agora - cfg.LIQ_JANELA_H * 3_600_000)
    por_faixa: dict[float, dict] = {}
    for x in liqs:
        f = round((x["preco"] // passo) * passo, 10)
        d = por_faixa.setdefault(f, {"long": 0.0, "short": 0.0})
        d[x["lado"]] = d.get(x["lado"], 0.0) + x["usd"]
    tot = {"long_1h": 0.0, "short_1h": 0.0, "long_24h": 0.0, "short_24h": 0.0}
    for x in liqs:
        tot[f"{x['lado']}_24h"] = tot.get(f"{x['lado']}_24h", 0.0) + x["usd"]
        if x["ts"] >= agora - 3_600_000:
            tot[f"{x['lado']}_1h"] = tot.get(f"{x['lado']}_1h", 0.0) + x["usd"]

    # faixas com acumulado, liquidações, chance de toque e RSI projetado
    abaixo = sorted((f for f in fx if f["max"] <= preco), key=lambda f: -f["min"])
    acima = sorted((f for f in fx if f["min"] >= preco), key=lambda f: f["min"])
    acum = {}
    for grupo, chave in ((abaixo, "compra_usd"), (acima, "venda_usd")):
        s = 0.0
        for f in grupo:
            s += f[chave]
            acum[f["min"]] = s
    faixas = []
    for f in fx:
        lq = por_faixa.get(round(f["min"], 10), {"long": 0.0, "short": 0.0})
        faixas.append({**f, "acumulado_usd": acum.get(f["min"]), "liq_long_usd": lq["long"], "liq_short_usd": lq["short"],
                       "toque": {str(h): t.chance(preco, f["centro"]) for h, t in toques.items()},
                       "rsi_projetado": _projetado(rsis, f["centro"])})

    # paredes com firmeza (fotos guardadas dos últimos minutos)
    fotos = base.fotos(m, agora - cfg.FIRME_JANELA_S * 1000)
    momentos = sorted({r["ts"] for r in fotos})
    valores = {(r["lado"], round(r["faixa"], 10), r["ts"]): r["usd"] for r in fotos}
    pw = cv.paredes(fx, preco)

    def parede(f: dict, lado: str) -> dict:
        usd = f["compra_usd" if lado == "compra" else "venda_usd"]
        hist = [(t, valores.get((lado, round(f["min"], 10), t), 0.0)) for t in momentos]
        return {"min": f["min"], "max": f["max"], "usd": usd, "dist_pct": f["dist_pct"], "agregado": f["agregado"],
                "fracao_lado": f.get("fracao_lado"),
                "firmeza": cv.firmeza(hist, usd, agora), "rsi_projetado": _projetado(rsis, f["min"] if lado == "compra" else f["max"])}

    eventos = base.eventos([m], agora - 24 * 3_600_000)
    return limpo({
        "moeda": m, "preco": preco, "mark": ctx["mark"], "variacao_24h": ctx["meio"] / ctx["ontem"] - 1 if ctx["ontem"] else None,
        "funding_h": ctx["funding_h"], "oi_usd": ctx["oi_usd"], "volume_24h": ctx["volume_24h"],
        "alavancagem_max": ctx["alavancagem_max"], "passo": passo, "lido_em": ult["ts"],
        "rsi": _rsi_lista(rsis, preco), "faixas": faixas, "vacuos": cv.vacuos(fx, preco),
        "paredes": {"apoio": [parede(f, "compra") for f in pw["apoio"]], "venda": [parede(f, "venda") for f in pw["venda"]]},
        "liquidacoes": {"fonte": "OKX", **tot, "n_24h": len(liqs), "desde": liqs[0]["ts"] if liqs else None},
        "eventos": eventos,
        "toque_info": {"horizontes_h": list(cfg.TOQUE_HORIZONTES_H), "historico_1h": [str(v1h.index[0]), str(v1h.index[-1])],
                       "historico_4h": [str(v4h.index[0]), str(v4h.index[-1])], "min_efetivo": cfg.TOQUE_MIN_EFETIVO},
        "coleta": {"rodando": COLETOR.rodando, "fotos_5min": len(momentos), "erros": {k: v for k, v in COLETOR.erros.items()
                                                                                        if k.startswith(m) or k == "*"},
                   # sessão 15: de onde veio o livro desta foto e se os negócios ao vivo estão chegando
                   "livro": ult.get("fonte", "consulta"), "canal": COLETOR.canal.estado(m)},
        "principio": PRINCIPIO, "rodape": RODAPE,
    })


def eventos(desde_ms: int) -> dict:
    """Eventos (parede retirada…) de todas as moedas ao vivo desde `desde_ms` — o sino de alertas lê aqui."""
    agora = _agora_ms()
    desde = max(int(desde_ms or 0), agora - 24 * 3_600_000)
    ev = base.eventos(cfg.MOEDAS, desde)
    return limpo({"eventos": ev, "alertas": [e for e in ev if e["tipo"] in TIPOS_ALERTA], "agora": agora})


# ------------------------------------------------------------------ livro no tempo (sessão 18)
NOTA_LIVRO = (
    f"O livro inteiro lido da Hyperliquid, em médias de {cfg.LIVRO_TEMPO_S // 60} min, guardado por {cfg.RETER_LIVRO_DIAS} dias "
    "neste computador — só enquanto a moeda está aberta (até 30 min depois) ou marcada para guardar sempre, e só com o app "
    f"aberto. Região do livro = faixas onde, em pelo menos {cfg.PERSISTE_MIN:.0%} dos blocos em que o livro chegou até lá, havia "
    f"{cfg.FORTE_MULT:g}× ou mais o dinheiro típico àquela distância do preço (o livro é sempre mais grosso perto do preço; a "
    "comparação desconta isso). Mede onde HAVIA ordens paradas; ordem pode ser cancelada a qualquer momento. Sem teste "
    "contra o acaso: o livro guardado ainda cobre pouco tempo — a tela não diz que o preço reage nessas regiões.")


@memo_ttl(10, velho_max=40)
def livro_tempo(texto: str, periodo: str = "24h") -> dict:
    """Mapa preço × tempo do livro guardado e as regiões onde as ordens persistiram (analise/livro_tempo.py)."""
    m = _moeda(texto)
    if periodo not in cfg.LIVRO_PERIODOS_H:
        raise ValueError(f"período do livro: {', '.join(cfg.LIVRO_PERIODOS_H)}")
    agora = _agora_ms()
    desde = agora - cfg.LIVRO_PERIODOS_H[periodo] * 3_600_000
    blocos, faixas = base.livro_tempo(m, desde)
    aberto = COLETOR.bloco_aberto(m)
    if aberto and aberto[0][0] >= desde and (not blocos or aberto[0][0] > blocos[-1][0]):
        blocos, faixas = blocos + [aberto[0]], faixas + aberto[1]
    ult = COLETOR.ultima.get(m)
    preco = ult["preco"] if ult else (blocos[-1][1] if blocos else None)
    if preco is None:
        ctx = _contextos().get(m)
        if not ctx:
            raise LookupError(f"{m}: a Hyperliquid não lista esta moeda agora")
        preco = ctx["meio"]
    r = an_lt.montar(blocos, faixas, float(preco), desde, agora)
    return limpo({"moeda": m, "periodo": periodo, **r, "guardar_sempre": m in COLETOR.guardar_sempre,
                  "coletor_rodando": COLETOR.rodando, "nota": NOTA_LIVRO, "principio": PRINCIPIO,
                  "parametros": {"bloco_min": cfg.LIVRO_TEMPO_S // 60, "forte_mult": cfg.FORTE_MULT,
                                 "persiste_min": cfg.PERSISTE_MIN, "medido_min": cfg.MEDIDO_MIN,
                                 "reter_dias": cfg.RETER_LIVRO_DIAS}})


def guardar_livro(texto: str, ligado: bool) -> dict:
    """Admin: guardar o livro desta moeda mesmo com a tela fechada (enquanto o app estiver aberto)."""
    m = _moeda(texto)
    COLETOR.definir_guardar(m, bool(ligado))
    livro_tempo.limpar()
    return {"moeda": m, "guardar_sempre": m in COLETOR.guardar_sempre, "guardadas": sorted(COLETOR.guardar_sempre)}
