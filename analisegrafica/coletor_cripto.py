"""Coletor da área "Cripto ao vivo" (sessão 13): thread do app que, a cada LEITURA_S, fotografa o livro da
Hyperliquid das moedas ABERTAS nos últimos VIGIA_MIN minutos, grava as maiores faixas, detecta parede RETIRADA e,
a cada minuto, acumula as liquidações reais da OKX. Não roda nada para moeda que ninguém está olhando.

Sessão 18: cada foto também entra num bloco de 5 min (o livro inteiro lido, em média), guardado por 30 dias para o
"livro no tempo"; e o admin pode mandar guardar uma moeda mesmo com a tela fechada (enquanto o app estiver aberto).

Sessão 15: o livro e os NEGÓCIOS vêm do canal ao vivo (WebSocket, `dados/hyperliquid_ws.py`) enquanto ele estiver
conectado; a consulta (REST) fica de reserva. Com os negócios, a retirada é medida pelo volume negociado CONTRA a parede
dentro da faixa — e aparece um caso novo, "parede consumida" (os negócios explicam a queda)."""
from __future__ import annotations

import threading
import time
from datetime import datetime

import pandas as pd

from . import config_cripto as cfg
from .analise import cripto_vivo as cv
from .dados import base_mercado as base
from .dados import hyperliquid as hl
from .dados import hyperliquid_ws as hlws
from .dados import liquidacoes_okx as okx

GUARDAR_POR_LADO = 10   # maiores faixas de cada lado guardadas por foto (o resto conta como "ausente" na firmeza)


class Coletor:
    def __init__(self):
        self.vigiadas: dict[str, float] = {}
        self.ultima: dict[str, dict] = {}
        self.liq_lida: dict[str, float] = {}
        self.erros: dict[str, str] = {}
        self.parar = threading.Event()
        self.thread: threading.Thread | None = None
        self._limpeza = 0.0
        self._trava = threading.Lock()
        self.canal = hlws.Canal()
        self.blocos: dict[str, dict] = {}          # sessão 18: o bloco de 5 min em formação, por moeda
        self.guardar_sempre: set[str] = set()      # moedas que o admin mandou guardar com a tela fechada

    # ------------------------------------------------------------------ controle
    def vigiar(self, moeda: str) -> None:
        self.vigiadas[moeda] = time.time()

    def iniciar(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        try:
            self.guardar_sempre = base.guardar_sempre()
        except Exception:  # noqa: BLE001 — sem a base, só as moedas abertas
            self.guardar_sempre = set()
        self.thread = threading.Thread(target=self._laco, daemon=True, name="cripto-vivo")
        self.thread.start()
        self.canal.iniciar()

    @property
    def rodando(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def _abertas(self) -> list[str]:
        """Moedas abertas há até VIGIA_MIN minutos + as que o admin mandou guardar sempre (sessão 18)."""
        agora = time.time()
        abertas = {m for m, t in list(self.vigiadas.items()) if agora - t <= cfg.VIGIA_MIN * 60}
        return sorted(abertas | self.guardar_sempre)

    def definir_guardar(self, moeda: str, ligado: bool) -> None:
        base.definir_guardar(moeda, ligado)
        (self.guardar_sempre.add if ligado else self.guardar_sempre.discard)(moeda)

    @staticmethod
    def agrupamentos(preco: float) -> tuple[float, int, int]:
        """(passo das faixas, nSigFigs do livro fino, do largo) — os mesmos de `hyperliquid.livro`."""
        passo = cv.passo_bonito(preco)
        k = hl._sig(preco, passo)
        return passo, k, max(2, k - 1)

    def _laco(self) -> None:
        while not self.parar.is_set():
            abertas = self._abertas()
            ctx, ctx_ok = {}, True
            if abertas:
                try:
                    ctx = hl.contextos()
                except Exception as e:  # noqa: BLE001 — fonte fora: tenta na próxima volta
                    ctx_ok = False
                    self.erros["*"] = self._erro(e)
            if ctx_ok:   # canal ao vivo: só as moedas abertas (vazio = desconecta); consulta fora não derruba o canal
                self.canal.querer({m: self.agrupamentos(ctx[m]["meio"])[1:] for m in abertas if m in ctx})
            if abertas:
                for m in abertas:
                    if m in ctx:
                        try:
                            self.foto(m, ctx[m])
                            self.erros.pop(m, None)
                        except Exception as e:  # noqa: BLE001
                            self.erros[m] = self._erro(e)
                    if time.time() - self.liq_lida.get(m, 0) >= cfg.LIQ_LEITURA_S:
                        try:
                            self.liquidacoes(m)
                        except Exception as e:  # noqa: BLE001
                            self.erros[f"{m}:liq"] = self._erro(e)
            if time.time() - self._limpeza > 600:
                try:
                    base.limpar()
                except Exception:  # noqa: BLE001
                    pass
                self._limpeza = time.time()
            self.parar.wait(cfg.LEITURA_S)
        self.canal.parar.set()

    @staticmethod
    def _erro(e: Exception) -> str:
        return f"{type(e).__name__}: {str(e)[:120]} ({datetime.now():%H:%M})"

    # ------------------------------------------------------------------ uma foto
    def foto(self, moeda: str, ctx: dict) -> dict:
        """Lê o livro agora, grava as maiores faixas e registra retiradas em relação à foto anterior."""
        with self._trava:
            preco = ctx["meio"]
            passo, k_fino, k_largo = self.agrupamentos(preco)
            lv = self.canal.livro(moeda, k_fino, k_largo) or hl.livro(moeda, passo, preco)   # canal ao vivo; senão, consulta
            ts = int(lv["hora"])
            fx = cv.faixas(lv, preco, passo)
            mapa = {("compra", f["min"]): f["compra_usd"] for f in fx if f["compra_usd"] > 0}
            mapa.update({("venda", f["min"]): f["venda_usd"] for f in fx if f["venda_usd"] > 0})
            # sessão 15: retirada só em faixa MEDIDA nas duas fotos — lida daquele lado e sem a estimativa do livro largo
            # ("agregado", que muda quando a cobertura do fino anda); fora da leitura é "sem leitura", não zero
            medidas = ({("compra", f["min"]) for f in fx if f["lido_compra"] and not f["agregado"]}
                       | {("venda", f["min"]) for f in fx if f["lido_venda"] and not f["agregado"]})
            mapa_medido = {k: v for k, v in mapa.items() if k in medidas}
            anterior = self.ultima.get(moeda)
            if anterior and anterior["passo"] == passo and ts > anterior["ts"]:
                antes_medido = {k: v for k, v in anterior.get("mapa_medido", anterior["mapa"]).items() if k in medidas}
                for c in cv.candidatas_retirada(antes_medido, mapa_medido, passo):
                    tipo, detalhe = self._classificar(moeda, c, anterior["ts"], ts)
                    nome = {"retirada": "apoio_retirado" if c["lado"] == "compra" else "venda_retirada",
                            "consumida": "parede_consumida"}.get(tipo, "parede_sumiu")
                    base.gravar_evento({"moeda": moeda, "ts": ts, "tipo": nome, "lado": c["lado"],
                                        "faixa_min": c["faixa_min"], "faixa_max": c["faixa_max"],
                                        "usd_antes": c["usd_antes"], "usd_depois": c["usd_depois"], "detalhe": detalhe})
            guardar = []
            for lado in ("compra", "venda"):
                topo = sorted(((f, u) for (l, f), u in mapa.items() if l == lado), key=lambda x: -x[1])[:GUARDAR_POR_LADO]
                guardar += [(lado, f, u) for f, u in topo]
            base.gravar_foto(moeda, ts, guardar)
            self._acumular(moeda, ts, preco, passo, fx)
            self.ultima[moeda] = {"ts": ts, "preco": preco, "passo": passo, "mapa": mapa, "mapa_medido": mapa_medido,
                                  "faixas": fx, "livro": lv,
                                  "fonte": lv.get("fonte", "consulta")}
            return self.ultima[moeda]

    # ------------------------------------------------------------------ livro no tempo (sessão 18)
    def _acumular(self, moeda: str, ts: int, preco: float, passo: float, fx: list[dict]) -> None:
        """Soma a foto no bloco de 5 min; ao virar o bloco, grava a MÉDIA de cada faixa lida (US$ somados ÷ vezes lida)."""
        inicio = ts - ts % (cfg.LIVRO_TEMPO_S * 1000)
        b = self.blocos.get(moeda)
        if b and b["ts"] != inicio:
            self._fechar_bloco(moeda, b)
            b = None
        if b is None:
            b = self.blocos[moeda] = {"ts": inicio, "fotos": 0, "soma_preco": 0.0, "faixas": {}}
        b["fotos"] += 1
        b["soma_preco"] += preco
        for f in fx:
            for lado, chave, lido in (("compra", "compra_usd", "lido_compra"), ("venda", "venda_usd", "lido_venda")):
                if f[lido]:
                    s = b["faixas"].setdefault((lado, f["min"], passo), [0.0, 0])
                    s[0] += f[chave]
                    s[1] += 1

    @staticmethod
    def linhas_do_bloco(b: dict) -> list[tuple[str, float, float, float]]:
        return [(lado, faixa, passo, soma / n) for (lado, faixa, passo), (soma, n) in b["faixas"].items() if n]

    def bloco_aberto(self, moeda: str) -> tuple[tuple, list[tuple]] | None:
        """O bloco de 5 min ainda em formação (ainda não está na base), copiado sob a trava da foto."""
        with self._trava:
            b = self.blocos.get(moeda)
            if not b or not b["fotos"]:
                return None
            return (b["ts"], b["soma_preco"] / b["fotos"], b["fotos"]), [(b["ts"], *x) for x in self.linhas_do_bloco(b)]

    def _fechar_bloco(self, moeda: str, b: dict) -> None:
        try:
            base.gravar_livro_tempo(moeda, b["ts"], b["soma_preco"] / b["fotos"], b["fotos"], self.linhas_do_bloco(b))
        except Exception as e:  # noqa: BLE001 — perde um bloco, não a coleta
            self.erros[f"{moeda}:livro"] = self._erro(e)

    def _classificar(self, moeda: str, c: dict, ts0: int, ts1: int) -> tuple[str, str]:
        """(tipo, detalhe). Com o canal cobrindo o intervalo: pelos NEGÓCIOS contra a parede dentro da faixa. Sem ele:
        pelas velas de 1 min (o preço chegou à faixa?)."""
        negocios = self.canal.negocios_entre(moeda, ts0, ts1)
        if negocios is not None:
            r = cv.classificar_por_negocios(c, negocios, cfg.NEGOCIADO_RETIRADA_MAX, cfg.NEGOCIADO_CONSUMIDA_MIN)
            texto = f"negociado contra a parede na faixa: {_usd(r['negociado_usd'])} de uma queda de {_usd(r['queda_usd'])}"
            return r["tipo"], {"retirada": f"{texto} — o resto foi cancelado (negócios ao vivo)",
                               "consumida": f"{texto} — os negócios explicam a queda (negócios ao vivo)"}.get(
                r["tipo"], f"{texto} — parte negociada, parte cancelada (negócios ao vivo)")
        try:
            v = hl.velas(moeda, "1m", n=int((ts1 - ts0) / 60_000) + 3, fim_ms=ts1)
            v = v[v.index >= pd.to_datetime(ts0 - 60_000, unit="ms")]
            tipo = ("consumida_ou_retirada" if v.empty
                    else cv.classificar_retirada(c, float(v["low"].min()), float(v["high"].max())))
        except Exception:  # noqa: BLE001 — sem vela, não dá para afirmar "retirada"
            tipo = "consumida_ou_retirada"
        return tipo, ("o preço não chegou à faixa: ninguém negociou ali (velas de 1 min)" if tipo == "retirada"
                      else "o preço passou pela faixa: pode ter sido negociada ou retirada (velas de 1 min)")

    def liquidacoes(self, moeda: str) -> int:
        primeira = moeda not in self.liq_lida
        itens = okx.recentes(moeda, paginas=cfg.LIQ_PAGINAS_INICIAIS if primeira else 1)
        self.liq_lida[moeda] = time.time()
        return base.gravar_liquidacoes("OKX", moeda, itens)


def _usd(x: float) -> str:
    """US$ curto para o texto do evento (o detalhe é gravado como texto na base local)."""
    for limite, sufixo in ((1e9, " bi"), (1e6, " mi"), (1e3, " mil")):
        if abs(x) >= limite:
            return f"US$ {x / limite:.1f}{sufixo}".replace(".", ",")
    return f"US$ {x:.0f}"
