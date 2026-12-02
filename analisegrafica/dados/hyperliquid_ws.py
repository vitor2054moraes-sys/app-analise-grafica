"""Canal ao vivo (WebSocket público) da Hyperliquid — sessão 15. Sem conta e sem chave: wss://api.hyperliquid.xyz/ws.

Testado deste computador em 25/11/2026:
- `l2Book` aceita `nSigFigs`; as duas assinaturas da mesma moeda (fino e largo, como em `hyperliquid.livro`) convivem
  numa conexão. A mensagem NÃO diz qual é: separamos pela grade dos preços (no largo, todo nível é múltiplo do
  agrupamento largo — no fino, com 40 níveis, isso por acaso é impossível na prática).
- No modo normal chega uma foto do livro a cada ~4–8 s; `trades` traz CADA negócio (BTC: ~10 por segundo) com o lado
  AGRESSOR ("B" = comprou a mercado, "A" = vendeu a mercado). O campo `users` (carteiras) NÃO é guardado.
- O servidor fecha a conexão que passa 60 s sem mensagem: ping a cada 50 s. Caiu: reconecta com espera crescente
  (até 60 s) e a cobertura dos negócios recomeça — o intervalo sem canal volta para as velas de 1 min.
Só conecta enquanto houver moeda aberta na tela (o coletor diz quais em `querer`).
"""
from __future__ import annotations

import asyncio
import json
import math
import threading
import time
from collections import deque
from datetime import datetime

URL = "wss://api.hyperliquid.xyz/ws"
UA = "analise-grafica/0.9 (dados publicos)"
PING_S = 50
ESPERA_MAX_S = 60
GUARDAR_NEGOCIOS_S = 600        # negócios em memória: 10 min (a classificação usa o intervalo entre duas fotos, ~12 s)
LIVRO_MAX_IDADE_S = 15          # livro do canal mais velho que isso: o coletor lê pela consulta (REST)


def agrupamento(preco: float, sig: int) -> float:
    """US$ por nível com `nSigFigs` = sig (o mesmo de `hyperliquid.livro`)."""
    return 10 ** (math.floor(math.log10(preco)) - sig + 1)


def _multiplo(px: float, g: float) -> bool:
    q = px / g
    return abs(q - round(q)) < 1e-6


def qual_livro(dados: dict, sig_fino: int, sig_largo: int) -> str | None:
    """"fino" ou "largo" pela grade dos preços (a mensagem não diz o nSigFigs)."""
    bids, asks = dados.get("levels") or ([], [])
    precos = [float(x["px"]) for x in (*bids, *asks)]
    if not precos:
        return None
    if sig_fino == sig_largo:
        return "fino"
    g_largo = agrupamento(precos[0], sig_largo)
    return "largo" if all(_multiplo(p, g_largo) for p in precos) else "fino"


class Canal:
    """Livro e negócios ao vivo das moedas que o coletor pedir. Thread própria com um laço asyncio."""

    def __init__(self):
        self._trava = threading.Lock()
        self.desejado: dict[str, tuple[int, int]] = {}     # moeda → (sig fino, sig largo)
        self.assinado: dict[str, tuple[int, int]] = {}
        self.livros: dict[tuple[str, str], dict] = {}       # (moeda, "fino"/"largo") → {"bids","asks","hora","recebido"}
        self.negocios: dict[str, deque] = {}                # moeda → (ms, preço, qtd, agressor "A"/"B")
        self.cobertura: dict[str, int] = {}                 # moeda → negócios completos desde (ms do servidor)
        self._esperando_cobertura: set[str] = set()
        self.conectado = False
        self.erro = ""
        self.parar = threading.Event()
        self.thread: threading.Thread | None = None

    # ------------------------------------------------------------------ lado do coletor (síncrono)
    def iniciar(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.parar.clear()
        self.thread = threading.Thread(target=lambda: asyncio.run(self._rodar()), daemon=True, name="hyperliquid-ws")
        self.thread.start()

    def querer(self, moedas: dict[str, tuple[int, int]]) -> None:
        """As moedas abertas agora e o agrupamento de cada uma. Vazio = desconecta."""
        with self._trava:
            self.desejado = dict(moedas)

    def livro(self, moeda: str, sig_fino: int, sig_largo: int, agora: float | None = None) -> dict | None:
        """No mesmo formato de `hyperliquid.livro`, se os dois agrupamentos chegaram há menos de LIVRO_MAX_IDADE_S."""
        agora = time.time() if agora is None else agora
        with self._trava:
            if self.assinado.get(moeda) != (sig_fino, sig_largo):
                return None
            fino, largo = self.livros.get((moeda, "fino")), self.livros.get((moeda, "largo"))
        if not fino or not largo or agora - min(fino["recebido"], largo["recebido"]) > LIVRO_MAX_IDADE_S:
            return None
        ref = (fino["bids"] or fino["asks"])[0][0] if (fino["bids"] or fino["asks"]) else None
        if ref is None:
            return None
        return {"moeda": moeda, "hora": max(fino["hora"], largo["hora"]), "fonte": "canal",
                "fino": {"bids": fino["bids"], "asks": fino["asks"], "agrupamento": agrupamento(ref, sig_fino)},
                "largo": {"bids": largo["bids"], "asks": largo["asks"], "agrupamento": agrupamento(ref, sig_largo)}}

    def negocios_entre(self, moeda: str, de_ms: int, ate_ms: int) -> list[tuple] | None:
        """Negócios em (de_ms, ate_ms] — ou None se o canal não cobriu o intervalo inteiro (caiu, assinou depois)."""
        with self._trava:
            desde = self.cobertura.get(moeda)
            if desde is None or desde > de_ms:
                return None
            return [n for n in self.negocios.get(moeda, ()) if de_ms < n[0] <= ate_ms]

    def estado(self, moeda: str | None = None) -> dict:
        with self._trava:
            return {"conectado": self.conectado, "erro": self.erro, "assinadas": sorted(self.assinado),
                    "negocios_desde": self.cobertura.get(moeda) if moeda else None}

    # ------------------------------------------------------------------ mensagens (puro: testável sem rede)
    def tratar(self, msg: dict, agora: float | None = None) -> None:
        agora = time.time() if agora is None else agora
        canal, dados = msg.get("channel"), msg.get("data")
        if canal == "subscriptionResponse":
            s = (dados or {}).get("subscription") or {}
            if (dados or {}).get("method") == "subscribe" and s.get("type") == "trades":
                with self._trava:
                    self._esperando_cobertura.add(s.get("coin"))
        elif canal == "l2Book" and isinstance(dados, dict):
            moeda = dados.get("coin")
            with self._trava:
                sigs = self.assinado.get(moeda)
            if not sigs:
                return
            nome = qual_livro(dados, *sigs)
            if nome is None:
                return
            bids, asks = dados["levels"]
            livro = {"bids": [(float(x["px"]), float(x["sz"])) for x in bids],
                     "asks": [(float(x["px"]), float(x["sz"])) for x in asks],
                     "hora": int(dados["time"]), "recebido": agora}
            with self._trava:
                self.livros[(moeda, nome)] = livro
                if sigs[0] == sigs[1]:                       # agrupamento único (moeda de preço baixo)
                    self.livros[(moeda, "largo")] = livro
        elif canal == "trades" and isinstance(dados, list) and dados:
            moeda = dados[0].get("coin")
            novos = [(int(x["time"]), float(x["px"]), float(x["sz"]), x.get("side")) for x in dados]   # sem `users`
            with self._trava:
                fila = self.negocios.setdefault(moeda, deque())
                fila.extend(novos)
                limite = max(n[0] for n in novos) - GUARDAR_NEGOCIOS_S * 1000
                while fila and fila[0][0] < limite:
                    fila.popleft()
                if moeda in self._esperando_cobertura:
                    # a 1ª mensagem pode trazer negócios ANTERIORES à assinatura (lista parcial): a cobertura começa no fim dela
                    self.cobertura[moeda] = max(n[0] for n in novos)
                    self._esperando_cobertura.discard(moeda)

    def _ao_cair(self) -> None:
        with self._trava:
            self.conectado = False
            self.assinado.clear()
            self.livros.clear()
            self.cobertura.clear()
            self._esperando_cobertura.clear()

    # ------------------------------------------------------------------ laço (rede)
    @staticmethod
    def _assinaturas(moeda: str, sigs: tuple[int, int]) -> list[dict]:
        livros = sorted(set(sigs), reverse=True)
        return [{"type": "l2Book", "coin": moeda, "nSigFigs": s} for s in livros] + [{"type": "trades", "coin": moeda}]

    async def _sincronizar(self, ws) -> None:
        """Assina o que falta e cancela o que sobrou (ou mudou de agrupamento)."""
        with self._trava:
            desejado, assinado = dict(self.desejado), dict(self.assinado)
        for moeda, sigs in assinado.items():
            if desejado.get(moeda) != sigs:
                for s in self._assinaturas(moeda, sigs):
                    await ws.send(json.dumps({"method": "unsubscribe", "subscription": s}))
                with self._trava:
                    self.assinado.pop(moeda, None)
                    self.livros.pop((moeda, "fino"), None)
                    self.livros.pop((moeda, "largo"), None)
                    self.cobertura.pop(moeda, None)
        for moeda, sigs in desejado.items():
            if assinado.get(moeda) != sigs:
                with self._trava:
                    self.assinado[moeda] = sigs
                for s in self._assinaturas(moeda, sigs):
                    await ws.send(json.dumps({"method": "subscribe", "subscription": s}))

    async def _rodar(self) -> None:
        from websockets.asyncio.client import connect

        espera = 1.0
        while not self.parar.is_set():
            with self._trava:
                quer = bool(self.desejado)
            if not quer:                                         # ninguém olhando: sem conexão
                await asyncio.sleep(1)
                continue
            try:
                async with connect(URL, open_timeout=15, ping_interval=None, max_size=2 ** 22,
                                   user_agent_header=UA) as ws:
                    with self._trava:
                        self.conectado, self.erro = True, ""
                    espera = 1.0
                    ultimo_ping = time.time()
                    while not self.parar.is_set():
                        await self._sincronizar(ws)
                        with self._trava:
                            if not self.desejado:
                                break
                        try:
                            self.tratar(json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0)))
                        except asyncio.TimeoutError:
                            pass
                        if time.time() - ultimo_ping >= PING_S:
                            await ws.send(json.dumps({"method": "ping"}))
                            ultimo_ping = time.time()
            except Exception as e:  # noqa: BLE001 — rede caiu, servidor fechou: tenta de novo com espera crescente
                with self._trava:
                    self.erro = f"{type(e).__name__}: {str(e)[:120]} ({datetime.now():%H:%M})"
                await asyncio.sleep(espera)
                espera = min(ESPERA_MAX_S, espera * 2)
            finally:
                self._ao_cair()
