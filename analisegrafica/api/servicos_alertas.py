"""Alertas da carteira: a situação de agora e o avaliador que roda com o app.

- Sessão 16: média móvel (simples/exponencial).
- Sessão 17: região de liquidez (tipo 'regiao'; periodo = janela do perfil em meses) — as regiões do dia vêm dos pregões
  ANTERIORES ao de agora (`analise/regioes_liquidez.regioes_de`), as mesmas da aba Liquidez e do gráfico.
- Sessão 25: suporte e resistência (tipo 'sr'; periodo = janela dos pivôs em meses) — os níveis vêm dos pivôs dos pregões
  ANTERIORES ao de agora (`analise/suporte_resistencia`).
- Sessão 27: preço-alvo (tipo 'preco'; valor = o alvo, direcao = 'sobe'/'cai') — só a cotação, sem histórico; avisa uma
  vez e desliga (`acesso/alertas.disparar_preco`); só conta o que o preço fez depois de o alerta ser ligado.
- Sessão 36: medo × ganância (tipo 'medo'; direcao = 'ambos'/'medo'/'ganancia') — o índice diário de cada FECHAMENTO
  (`servicos_medo.medo_diario`); avisa quando ele ENTRA no extremo, com a data do dia em que entrou: se o app estava fechado
  nesse dia, o aviso sai na próxima conferência (até DIAS_ATRAS_MEDO). Só contam entradas depois de o alerta ser criado.

Dados: barras diárias de 10 anos (`precos.diario`, o MESMO histórico das médias do gráfico, cache de 4 h) e o
preço de agora com a faixa do dia pelas cotações em lote do Yahoo (sessão 15; ações, ETFs e criptos), cache de 5 min.
O avaliador roda a cada AVALIAR_MIN enquanto o app está aberto e só busca dado se alguém tem regra ligada.
"""
from __future__ import annotations

import logging
import threading
import time
from zoneinfo import ZoneInfo

import pandas as pd

from ..acesso import alertas as ac_alertas
from ..acesso import carteira as ac_carteira
from ..analise import alertas_media as am
from ..analise import liquidez as an_liq, medo as am_medo, regioes_liquidez as an_reg, suporte_resistencia as an_sr
from ..ativos import sem_volume
from ..dados import catalogo, precos
from ..dados import valor_mercado as dd_vm
from . import servicos
from . import servicos_medo
from .servicos import limpo, memo_ttl

log = logging.getLogger(__name__)
AVALIAR_MIN = 5
LOTE_DO_TIPO = {"acoes": "acoes", "reits": "acoes", "etfs": "etfs", "renda_fixa": "etfs", "criptos": "criptos", "b3": "b3",
                "moedas": "moedas"}
AVISO = ("Aviso de condição (o preço chegou à média, à região, a um suporte/resistência ou ao preço-alvo que você "
         "escolheu, ou o medo × ganância do ativo entrou no extremo), não recomendação de compra ou venda. Suporte e "
         "resistência = onde o preço virou antes; não quer dizer que vai virar de novo. Medo ou ganância extremos descrevem "
         "o humor; não dizem para onde o preço vai.")
DIAS_ATRAS_MEDO = 7          # entradas no extremo até 7 dias atrás ainda viram aviso (app fechado naquele dia)
LIMIAR_LADO = {"medo": 25, "ganancia": 76}   # o aviso guarda o lado em `periodo` (as bordas das faixas extremas)
COMO_LADO = {"medo": "entrou_medo_extremo", "ganancia": "entrou_ganancia_extrema"}


def _lote(t: str) -> str:
    if t.endswith("-USD"):
        return "criptos"
    if t.upper().endswith(".SA"):
        return "b3"
    if sem_volume(t):   # câmbio e índice do dólar (sessão 30)
        return "moedas"
    try:
        return LOTE_DO_TIPO.get(catalogo.tipo_do_perfil(t, precos.perfil(t)) or "", "acoes")
    except Exception:  # noqa: BLE001 — sem perfil: tenta como ação (e depois ETF)
        return "acoes"


def _cotacoes(tickers: list[str]) -> dict[str, dict]:
    grupos: dict[str, list[str]] = {}
    for t in tickers:
        grupos.setdefault(_lote(t), []).append(t)
    out: dict[str, dict] = {}
    for lote, ts in grupos.items():
        if lote in ("b3", "moedas"):        # sessões 29 e 30: B3 e câmbio não estão no screener dos EUA
            out.update(dd_vm.cotacoes_b3(ts) if lote == "b3" else dd_vm.cotacoes_diarias(ts, ZoneInfo("UTC")))
            continue
        out.update(dd_vm.cotacoes(lote, ts))
        faltam = [t for t in ts if t not in out]
        if faltam and lote != "criptos":   # tipo do perfil errado ou desconhecido: tenta o outro lote
            out.update(dd_vm.cotacoes("etfs" if lote == "acoes" else "acoes", faltam))
    return out


def _barras_diarias(t: str) -> pd.DataFrame | None:
    try:
        df = precos.diario(t, 10)
    except Exception:  # noqa: BLE001 — um ativo sem histórico não derruba os outros
        return None
    return df[["open", "high", "low", "close", "volume"]] if df is not None and len(df) else None


@memo_ttl(120, velho_max=600)
def _mercado(tickers: tuple[str, ...], com_historico: tuple[str, ...] | None = None) -> dict:
    """Cotações de `tickers` e as barras diárias só dos que precisam de histórico (médias, regiões, suporte/resistência;
    o preço-alvo só usa a cotação). `com_historico` None = todos."""
    cot = _cotacoes(list(tickers))
    hist = tickers if com_historico is None else com_historico
    return {"cotacoes": cot, "diarios": {t: _barras_diarias(t) for t in hist}}


def _medir_preco(q: dict | None, r: dict) -> dict:
    """Preço-alvo de um ativo agora (para a tela): o alvo, a direção e quanto falta. O aviso sai do avaliador."""
    out = {"media": r["valor"], "valor": r["valor"], "direcao": r["direcao"], "disparado_em": r.get("disparado_em"),
           "repetir": bool(r.get("repetir")), "armado": bool(r.get("armado", True))}
    if not q:
        return out | {"preco": None, "motivo": "sem cotação ao vivo agora"}
    return out | {"preco": q["preco"], "distancia": am.distancia(q["preco"], r["valor"]),
                  "lado": "acima" if q["preco"] >= r["valor"] else "abaixo"}


def _medir_medo(t: str, r: dict) -> dict:
    """Medo × ganância de um ativo agora (para a tela): o índice do último fechamento, a faixa e se entrou no extremo
    nesse fechamento."""
    out = {"media": None, "direcao": r.get("direcao") or "ambos"}
    try:
        md = servicos_medo.medo_diario(t)
    except Exception:  # noqa: BLE001 — sem histórico: a célula diz
        return out | {"motivo": "sem histórico para o medo × ganância"}
    le = md["leitura"]
    if le.get("valor") is None:
        return out | {"motivo": "índice indisponível"}
    ult = am_medo.entradas_em_extremo(md["serie"].iloc[-2:])
    hoje = COMO_LADO[ult[0]["lado"]] if ult and _vale(r, ult[0]["lado"]) else None
    return out | {"media": le["valor"], "faixa_medo": le["faixa"], "extremo": le["extremo"], "data_medo": le["data"],
                  "variacao_5": le.get("variacao_5"), "pregoes_na_faixa": le.get("pregoes_na_faixa"), "hoje": hoje}


def _vale(r: dict, lado: str) -> bool:
    return (r.get("direcao") or "ambos") in ("ambos", lado)


def _avaliar_medo(r: dict, t: str, hoje: pd.Timestamp | None = None) -> int:
    """Grava um aviso por ENTRADA no extremo (dia em que entrou), desde a criação do alerta e até DIAS_ATRAS_MEDO dias."""
    try:
        md = servicos_medo.medo_diario(t)
    except Exception:  # noqa: BLE001 — sem histórico agora: tenta na próxima volta
        return 0
    hoje = pd.Timestamp(hoje or pd.Timestamp.now().normalize())
    criado = pd.Timestamp(str(r.get("criado_em") or "")[:10]) if r.get("criado_em") else hoje
    desde = max(criado, hoje - pd.Timedelta(days=DIAS_ATRAS_MEDO))
    novos = 0
    for e in am_medo.entradas_em_extremo(md["serie"], desde=desde):
        if not _vale(r, e["lado"]):
            continue
        preco = md["fechamento"].get(e["data"])
        novos += ac_alertas.registrar_disparo(r["usuario_id"], {**r, "periodo": LIMIAR_LADO[e["lado"]]}, t,
                                              e["data"].strftime("%Y-%m-%d"), e["valor"],
                                              float(preco) if preco is not None and pd.notna(preco) else 0.0,
                                              COMO_LADO[e["lado"]])
    return novos


def _medir(diario: pd.DataFrame | None, q: dict | None, periodo: int, tipo: str, margem: float, ticker: str = "") -> dict:
    """Uma regra de um ativo agora: nível, distância, lado e se chegou nele neste pregão."""
    if diario is None:
        return {"media": None, "motivo": "sem histórico de preços"}
    if tipo == "regiao":
        return _medir_regiao(diario, q, periodo, margem, ticker.endswith("-USD"))
    if tipo == "sr":
        return _medir_sr(diario, q, periodo, margem, ticker.endswith("-USD"))
    fech = diario["close"]
    antes = pd.Timestamp(q["data"]) if q else None
    m = am.nivel(fech, periodo, tipo, antes_de=antes)
    if m is None:
        return {"media": None, "motivo": f"menos de {periodo} pregões de histórico"}
    if not q:
        return {"media": m, "preco": None, "motivo": "sem cotação ao vivo agora"}
    return {"media": m, "preco": q["preco"], "distancia": am.distancia(q["preco"], m),
            "lado": "acima" if q["preco"] >= m else "abaixo",
            "hoje": am.avaliar(m, q["anterior"], q["preco"], q.get("minima"), q.get("maxima"), margem)}


def _medir_regiao(diario: pd.DataFrame, q: dict | None, meses: int, margem: float, cripto: bool) -> dict:
    """Região de liquidez de um ativo agora. `media` = a borda da região mais perto (o nível que o preço tocaria; o
    pico, se o preço já está dentro), `faixa` = a região; `hoje` = como chegou a uma região neste pregão
    (`faixa_hoje`/`nivel_hoje` = qual região e qual borda)."""
    antes = pd.Timestamp(q["data"]) if q else None
    x = diario[diario.index < antes] if antes is not None else diario
    w = an_reg.n_barras(meses, cripto)
    if len(x) < w:
        return {"media": None, "motivo": f"menos de {w} pregões de histórico"}
    jan = x.iloc[-w:]
    ref = q["preco"] if q else float(jan["close"].iloc[-1])
    r = an_reg.regioes_de(jan.assign(volume=an_liq.financeiro(jan, cripto)), preco=ref)
    regs = [z for z in (r["zonas"] if r else []) if z["tipo"] == "regiao"]
    if not regs:
        return {"media": None, "motivo": "sem região clara no perfil desta janela"}
    perto = min(regs, key=lambda z: abs(z["distancia"]))
    nivel = {"acima": perto["ate"], "abaixo": perto["de"]}.get(perto["lado"], perto["pico"])
    out = {"media": nivel, "faixa": [perto["de"], perto["ate"]], "volume_pct": perto["volume_pct"],
           "n_regioes": len(regs), "lado": perto["lado"], "distancia": perto["distancia"]}
    if not q:
        return out | {"preco": None, "motivo": "sem cotação ao vivo agora"}
    out["preco"] = q["preco"]
    out["hoje"] = None
    achou = an_reg.primeira_chegada(regs, q["anterior"], q["preco"], q.get("minima"), q.get("maxima"), margem)
    if achou:
        z, como = achou
        de_cima = q["anterior"] > z["ate"]
        out.update(hoje=como, faixa_hoje=[z["de"], z["ate"]], nivel_hoje=z["ate"] if de_cima else z["de"])
    return out


def _nivel_publico(n: dict | None, preco: float) -> dict | None:
    if n is None:
        return None
    return {"preco": n["preco"], "toques": n["toques"], "topos": n["topos"], "fundos": n["fundos"],
            "ultimo": n["ultimo"], "distancia": am.distancia(preco, n["preco"])}


def _medir_sr(diario: pd.DataFrame, q: dict | None, meses: int, margem: float, cripto: bool) -> dict:
    """Suporte e resistência de um ativo agora: o suporte mais perto abaixo e a resistência mais perto acima do preço de
    agora; `media` = o mais perto dos dois; `hoje` = como chegou a um deles neste pregão (`nivel_hoje`, `papel_hoje`)."""
    antes = pd.Timestamp(q["data"]) if q else None
    x = diario[diario.index < antes] if antes is not None else diario
    w = an_reg.n_barras(meses, cripto)
    if len(x) < w:
        return {"media": None, "motivo": f"menos de {w} pregões de histórico"}
    nivs = an_sr.niveis(x.iloc[-w:])
    if not nivs:
        return {"media": None, "motivo": "sem topo nem fundo marcado nesta janela"}
    ref = q["preco"] if q else float(x["close"].iloc[-1])
    sup, res = an_sr.mais_perto(nivs, ref)
    perto = min((n for n in (sup, res) if n), key=lambda n: abs(n["preco"] - ref))
    out = {"media": perto["preco"], "suporte": _nivel_publico(sup, ref), "resistencia": _nivel_publico(res, ref),
           "n_niveis": len(nivs), "lado": "acima" if ref >= perto["preco"] else "abaixo",
           "distancia": am.distancia(ref, perto["preco"])}
    if not q:
        return out | {"preco": None, "motivo": "sem cotação ao vivo agora"}
    out["preco"], out["hoje"] = q["preco"], None
    achou = an_sr.chegada(nivs, q["anterior"], q["preco"], q.get("minima"), q.get("maxima"), margem)
    if achou:
        n, papel, como = achou
        out.update(hoje=como, nivel_hoje=n["preco"], papel_hoje=papel, toques_hoje=n["toques"])
    return out


# ------------------------------------------------------------------ tela: a situação de uma carteira
def situacao(uid: str, cid: str) -> dict:
    """As regras da carteira e, para cada ativo, onde o preço está em relação a cada média pedida."""
    regras = ac_alertas.da_carteira(uid, cid)          # confere o dono
    itens = [i["ticker"] for i in ac_carteira.ver(uid, cid)["itens"]]
    por_ativo: dict[str, list[dict]] = {t: [] for t in itens}
    for r in regras:
        for t in (itens if r["ticker"] is None else [r["ticker"]]):
            if t in por_ativo and not any(x["periodo"] == r["periodo"] and x["tipo"] == r["tipo"] for x in por_ativo[t]):
                por_ativo[t].append(r)
    # cotação de TODOS os ativos (sessão 27: o formulário do preço-alvo mostra o preço de agora); histórico só dos que
    # têm alerta de média, região ou suporte/resistência
    com_historico = tuple(sorted(t for t, rs in por_ativo.items() if any(r["tipo"] not in ("preco", "medo") for r in rs)))
    dados = _mercado(tuple(sorted(itens)), com_historico) if itens else {"cotacoes": {}, "diarios": {}}
    linhas = []
    for t in itens:
        q = dados["cotacoes"].get(t)
        medias = [{"periodo": r["periodo"], "tipo": r["tipo"], "margem": r["margem"], "ligado": r["ligado"],
                   **(_medir_preco(q, r) if r["tipo"] == "preco" else _medir_medo(t, r) if r["tipo"] == "medo"
                      else _medir(dados["diarios"].get(t), q, r["periodo"], r["tipo"], r["margem"], t))}
                  for r in sorted(por_ativo[t], key=lambda r: (r["tipo"] == "preco", -(r["valor"] or r["periodo"]), r["tipo"]))]
        linhas.append({"ticker": t, "preco": q["preco"] if q else None, "pregao": q["data"] if q else None,
                       "minima": q.get("minima") if q else None, "maxima": q.get("maxima") if q else None,
                       "medias": medias})
    return limpo({"regras": regras, "ativos": linhas, "avisos": ac_alertas.disparos(uid, 30, carteira_id=cid)["disparos"],
                  "limites": {"periodo_min": ac_alertas.PERIODO_MIN, "periodo_max": ac_alertas.PERIODO_MAX,
                              "margem_max": ac_alertas.MARGEM_MAX, "max_regras": ac_alertas.MAX_REGRAS,
                              "janelas_regiao": list(ac_alertas.JANELAS_REGIAO)},
                  "avaliar_min": AVALIAR_MIN, "aviso": AVISO})


# ------------------------------------------------------------------ avaliador (thread do app)
def avaliar_uma_vez() -> dict:
    """Confere todas as regras ligadas de todo mundo; grava um aviso por pessoa, ativo, média e dia."""
    regras = ac_alertas.para_avaliar()
    if not regras:
        return {"regras": 0, "ativos": 0, "novos": 0}
    tickers = tuple(sorted({t for r in regras for t in r["tickers"]}))
    com_historico = tuple(sorted({t for r in regras if r["tipo"] not in ("preco", "medo") for t in r["tickers"]}))
    dados = _mercado(tickers, com_historico)
    novos = 0
    for r in regras:
        for t in r["tickers"]:
            q = dados["cotacoes"].get(t)
            if r["tipo"] == "preco":
                novos += _avaliar_preco(r, t, q)
                continue
            if r["tipo"] == "medo":
                novos += _avaliar_medo(r, t)
                continue
            med = _medir(dados["diarios"].get(t), q, r["periodo"], r["tipo"], r["margem"], t)
            if not med.get("hoje"):
                continue
            if r["tipo"] == "regiao":
                novos += ac_alertas.registrar_disparo(r["usuario_id"], r, t, q["data"], med["nivel_hoje"], q["preco"],
                                                      med["hoje"], faixa=tuple(med["faixa_hoje"]))
            elif r["tipo"] == "sr":
                novos += ac_alertas.registrar_disparo(r["usuario_id"], r, t, q["data"], med["nivel_hoje"], q["preco"], med["hoje"])
            else:
                novos += ac_alertas.registrar_disparo(r["usuario_id"], r, t, q["data"], med["media"], q["preco"], med["hoje"])
    return {"regras": len(regras), "ativos": len(tickers), "com_cotacao": len(dados["cotacoes"]), "novos": novos}


def _avaliar_preco(r: dict, t: str, q: dict | None) -> int:
    """Preço-alvo: chegou → aviso + alerta desligado (uma vez) ou desarmado (repetir), numa transação; não chegou →
    guarda a faixa vista agora. Repetir: no pregão em que avisou, nada; desarmado → espera o preço voltar para o outro
    lado do alvo (aí arma de novo)."""
    if not q or q.get("preco") is None or not q.get("data"):
        return 0
    lim = (q["preco"], q.get("minima"), q.get("maxima"), q["data"], r.get("obs_dia"), r.get("obs_min"), r.get("obs_max"))
    if r.get("repetir"):
        if r.get("disparado_dia") == q["data"]:
            return 0                                  # no máximo um aviso por pregão
        if not r.get("armado", True):
            if am.alvo_rearmado(r["valor"], r["direcao"], *lim):
                ac_alertas.rearmar_preco(r["id"], r["periodo"], q["data"], q.get("minima"), q.get("maxima"))
            else:
                ac_alertas.observar_preco(r["id"], r["periodo"], q["data"], q.get("minima"), q.get("maxima"))
            return 0
    if am.alvo_atingido(r["valor"], r["direcao"], *lim):
        return int(ac_alertas.disparar_preco(r, t, q["data"], q["preco"], "subiu_ate" if r["direcao"] == "sobe" else "caiu_ate",
                                             q.get("minima"), q.get("maxima")))
    ac_alertas.observar_preco(r["id"], r["periodo"], q["data"], q.get("minima"), q.get("maxima"))
    return 0


class Avaliador:
    def __init__(self):
        self.parar = threading.Event()
        self.thread: threading.Thread | None = None
        self.ultima: dict = {}
        self.ultima_rastreadores: dict = {}
        self.ultima_email: dict = {}

    def iniciar(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._laco, daemon=True, name="alertas-media")
        self.thread.start()

    def _laco(self) -> None:
        if self.parar.wait(20):        # deixa o app subir (e o pré-aquecimento começar) antes
            return
        while not self.parar.is_set():
            inicio = time.time()
            try:
                self.ultima = {"quando": inicio, **avaliar_uma_vez(), "segundos": round(time.time() - inicio, 1)}
            except Exception:  # noqa: BLE001 — fonte fora: tenta na próxima volta
                log.exception("avaliação dos alertas de média falhou")
            try:   # sessão 23: rastreadores salvos com "avisar" (cada um no ritmo do seu tempo gráfico)
                from . import servicos_rastreador
                self.ultima_rastreadores = servicos_rastreador.avaliar_salvos()
            except Exception:  # noqa: BLE001
                log.exception("avaliação dos rastreadores salvos falhou")
            try:   # sessão 26: os avisos novos do administrador também por e-mail (se ele ligou)
                from .. import alertas_email
                self.ultima_email = alertas_email.enviar_pendentes()
            except Exception:  # noqa: BLE001
                log.exception("envio dos alertas por e-mail falhou")
            self.parar.wait(AVALIAR_MIN * 60)


AVALIADOR = Avaliador()
