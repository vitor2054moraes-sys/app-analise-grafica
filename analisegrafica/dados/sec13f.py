"""Capital institucional DECLARADO: carteiras 13F (SEC EDGAR) de um grupo de gestores.

Reaproveita o leitor do trader-copycat (dados/terceiros/edgar13f.py, MIT) e
a lista de gestores conhecidos que vem com ele (filers_13f.json: Berkshire,
Bridgewater, Renaissance, Soros, Pershing, Tiger, Coatue, ...). São gestores
ATIVOS — os gigantes passivos (Vanguard, BlackRock) refletem fluxo de índice,
não decisão, e as carteiras deles têm dezenas de milhares de linhas.

Instantâneos usados: o trimestre mais recente já entregue (q0) e os trimestres
de 6 meses, 1, 5 e 10 anos antes. Cada carteira baixada fica em cache para
sempre (um 13F de um trimestre passado não muda; emendas são ignoradas).

Identificação: a SEC exige "Nome email" no User-Agent. O valor vem do .env
(SEC_USER_AGENT) e é enviado SOMENTE para *.sec.gov.

Limitações honestas (aparecem na interface):
- 13F é trimestral e sai até 45 dias depois do fim do trimestre;
- só posições compradas em ações listadas nos EUA (sem vendidos, sem caixa);
- ações são ajustadas por desdobramento com o histórico do Yahoo.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pandas as pd
import yfinance as yf

from .. import ambiente, cache
from .terceiros import edgar13f as e13

PERIODOS_13F = {"6m": 2, "1a": 4, "5a": 20, "10a": 40}  # trimestres antes de q0
_FILERS = Path(__file__).parent / "terceiros" / "filers_13f.json"


class SemIdentificacaoSEC(RuntimeError):
    pass


def gestores() -> list[dict]:
    dados = json.loads(_FILERS.read_text(encoding="utf-8"))["filers"]
    return [{"cik": f["cik"], "nome": f["name"], "pessoa": f.get("person", "")} for f in dados]


def trimestre_atual(hoje: pd.Timestamp | None = None) -> pd.Timestamp:
    """Último fim de trimestre cujo prazo de entrega (45 dias) já passou."""
    hoje = (hoje or pd.Timestamp.today()).normalize()
    q = (hoje - pd.Timedelta(days=46)).to_period("Q").end_time.normalize()
    if q + pd.Timedelta(days=46) > hoje:
        q = (q - pd.DateOffset(months=3)).to_period("Q").end_time.normalize()
    return q


def trimestres_alvo(hoje: pd.Timestamp | None = None) -> dict[str, str]:
    q0 = trimestre_atual(hoje)
    out = {"atual": q0.strftime("%Y-%m-%d")}
    for p, k in PERIODOS_13F.items():
        out[p] = (q0 - pd.DateOffset(months=3 * k)).to_period("Q").end_time.strftime("%Y-%m-%d")
    return out


def _fetcher() -> e13.Fetcher:
    ua = ambiente.sec_user_agent()
    if not ua:
        raise SemIdentificacaoSEC("Informe nome e e-mail para a SEC em Segurança → Configuração deste computador para ler os 13F.")
    return e13.Fetcher(ua=ua, pause=0.12)


def _indice_tickers(f: e13.Fetcher) -> e13.TickerIndex:
    bruto = cache.memo("sec_company_tickers", 24 * 7, lambda: f.get_json(e13.TICKERS_URL))
    return e13.TickerIndex(e13.load_company_tickers(bruto))


def _filings(f: e13.Fetcher, cik: str, mais_antigo: str) -> list[dict]:
    """13F-HR de um gestor; busca páginas antigas só se o período pedido for anterior."""
    def baixar():
        sub = f.get_json(e13.SUBMISSIONS % e13.cik10(cik))
        filings = e13.list_filings(sub)
        for arq in sub.get("filings", {}).get("files", []):
            periodos = [x["period"] for x in filings if x["period"]]
            if periodos and min(periodos) <= mais_antigo:
                break
            extra = f.get_json("https://data.sec.gov/submissions/" + arq["name"])
            filings += e13.list_filings({"filings": {"recent": extra}})
        return filings

    return cache.memo(f"sec13f_filings_{e13.cik10(cik)}_{mais_antigo[:4]}", 24, baixar) or []


def carteira(f: e13.Fetcher, idx: e13.TickerIndex, cik: str, periodo: str, filings: list[dict],
             definitivo: bool = True) -> list[dict] | None:
    """Posições em AÇÕES de um gestor num trimestre (None se ele não entregou).

    `definitivo=False` (trimestre mais recente): a AUSÊNCIA não vai para o cache,
    porque um gestor atrasado ainda pode entregar."""
    chave = f"sec13f_{e13.cik10(cik)}_{periodo}"
    salvo = cache.ler(chave)
    if salvo is not None:
        return salvo or None
    try:
        escolhido, _ = e13.pick_filing(filings, period=periodo)
    except e13.EdgarError:
        if definitivo:
            cache.gravar(chave, [])
        return None
    base = e13.archive_url(cik, escolhido["accession"])
    tabela = e13.info_table_name(f.get_json(base + "index.json"))
    linhas = e13.parse_info_table(f.get(base + tabela), multiplier=e13.value_multiplier(escolhido["filed"]))
    posicoes, total = e13.aggregate(linhas)
    posicoes = [p for p in posicoes if e13.is_stock(p)]
    e13.resolve_tickers(posicoes, idx)
    posicoes = e13.combine_classes(posicoes, total)
    out = []
    for p in posicoes:
        tks = [t.replace(".", "-") for t in (p.get("tickers") or ([p["ticker"]] if p.get("ticker") else []))]
        if not tks:
            continue
        out.append({"ticker": tks[0], "tickers": tks, "nome": p.get("name") or p["issuer"],
                    "acoes": float(p["shares"]), "valor": float(p["value"])})
    cache.gravar(chave, out)
    return out


# ------------------------------------------------------------------ tarefa em segundo plano
class _Tarefa:
    """Baixa os instantâneos uma vez, em uma thread; a API consulta o progresso."""

    def __init__(self):
        self.trava = threading.Lock()
        self.estado = {"status": "parado", "feitos": 0, "total": 0, "erro": None, "alvo": None}
        self.dados: dict | None = None

    def iniciar(self) -> dict:
        with self.trava:
            alvo = trimestres_alvo()
            if self.estado["status"] == "rodando" or (self.dados and self.estado.get("alvo") == alvo):
                return dict(self.estado)
            self.estado = {"status": "rodando", "feitos": 0, "total": 0, "erro": None, "alvo": alvo}
        threading.Thread(target=self._rodar, args=(alvo,), daemon=True).start()
        return dict(self.estado)

    def _rodar(self, alvo: dict):
        try:
            f = _fetcher()
            idx = _indice_tickers(f)
            gs = gestores()
            self.estado["total"] = len(gs) * len(alvo)
            dados: dict = {"alvo": alvo, "gestores": {}}
            for g in gs:
                try:
                    fl = _filings(f, g["cik"], min(alvo.values()))
                except e13.EdgarError as e:
                    self.estado["feitos"] += len(alvo)
                    dados["gestores"][g["cik"]] = {**g, "erro": str(e), "carteiras": {}}
                    continue
                cart = {}
                for nome, periodo in alvo.items():
                    try:
                        cart[nome] = carteira(f, idx, g["cik"], periodo, fl, definitivo=nome != "atual")
                    except e13.EdgarError:
                        cart[nome] = None
                    self.estado["feitos"] += 1
                dados["gestores"][g["cik"]] = {**g, "carteiras": cart}
            self.dados = dados
            self.estado["status"] = "pronto"
        except Exception as e:  # noqa: BLE001
            self.estado.update(status="erro", erro=f"{type(e).__name__}: {e}")


TAREFA = _Tarefa()


def estado() -> dict:
    s = dict(TAREFA.estado)
    s["identificado"] = ambiente.sec_user_agent() is not None
    return s


# ------------------------------------------------------------------ desdobramentos
def fator_desdobramento(ticker: str, desde: str) -> float:
    """Multiplicador que leva ações de `desde` para a base de hoje."""
    def baixar():
        s = yf.Ticker(ticker).splits
        return s if s is not None else pd.Series(dtype=float)

    s = cache.memo(f"splits_{ticker}", 24 * 7, baixar)
    if s is None or s.empty:
        return 1.0
    idx = s.index.tz_localize(None) if s.index.tz is not None else s.index
    s = pd.Series(s.to_numpy(), index=idx)
    return float(s[s.index > pd.Timestamp(desde)].prod() or 1.0)


# ------------------------------------------------------------------ leituras
def _posicao(cart: list[dict] | None, ticker: str) -> dict | None:
    if not cart:
        return None
    for p in cart:
        if ticker in p["tickers"]:
            return p
    return None


def no_ativo(ticker: str) -> dict:
    """Ações detidas pelo grupo de gestores em cada instantâneo e quem mexeu."""
    if TAREFA.dados is None:
        return {"disponivel": False, "estado": estado()}
    alvo = TAREFA.dados["alvo"]
    q0 = alvo["atual"]
    periodos = {}
    for p in PERIODOS_13F:
        fator = fator_desdobramento(ticker, alvo[p])
        movs, antes_tot, agora_tot, n_antes, n_agora, comparaveis = [], 0.0, 0.0, 0, 0, 0
        preco = None
        for g in TAREFA.dados["gestores"].values():
            c0, ck = g["carteiras"].get("atual"), g["carteiras"].get(p)
            if c0 is None or ck is None:
                continue  # só compara quem entregou os DOIS trimestres
            comparaveis += 1
            a, b = _posicao(c0, ticker), _posicao(ck, ticker)
            agora = a["acoes"] if a else 0.0
            antes = (b["acoes"] * fator) if b else 0.0
            if a and a["acoes"]:
                preco = a["valor"] / a["acoes"]
            elif b and b["acoes"] and preco is None:
                preco = b["valor"] / b["acoes"] / fator  # só quem zerou: preço do trimestre antigo
            agora_tot += agora
            antes_tot += antes
            n_agora += bool(agora)
            n_antes += bool(antes)
            if agora != antes:
                movs.append({"gestor": g["nome"], "pessoa": g["pessoa"], "acoes_antes": antes, "acoes_agora": agora,
                             "variacao_acoes": agora - antes,
                             "status": "novo" if not antes else "zerou" if not agora else "aumentou" if agora > antes else "reduziu"})
        for m in movs:
            m["financeiro"] = m["variacao_acoes"] * preco if preco else None
        movs.sort(key=lambda m: abs(m["variacao_acoes"]), reverse=True)
        periodos[p] = {
            "de": alvo[p], "ate": q0, "gestores_comparaveis": comparaveis,
            "acoes_antes": antes_tot, "acoes_agora": agora_tot,
            "variacao_pct": (agora_tot / antes_tot - 1) if antes_tot else None,
            "detentores_antes": n_antes, "detentores_agora": n_agora,
            "financeiro_liquido": (agora_tot - antes_tot) * preco if preco else None,
            "movimentos": movs[:8], "fator_desdobramento": fator,
        }
    return {"disponivel": True, "trimestre_atual": q0, "periodos": periodos, "n_gestores": len(TAREFA.dados["gestores"])}


def radar(periodo: str, top: int = 12) -> dict:
    """Onde o grupo de gestores colocou/tirou dinheiro entre q-k e q0 (US$ a preço de q0)."""
    if TAREFA.dados is None:
        return {"disponivel": False, "estado": estado()}
    if periodo not in PERIODOS_13F:
        return {"disponivel": False, "motivo": "13F é trimestral: use 6m, 1a, 5a ou 10a"}
    alvo = TAREFA.dados["alvo"]
    linhas: dict[str, dict] = {}
    comparaveis = 0
    for g in TAREFA.dados["gestores"].values():
        c0, ck = g["carteiras"].get("atual"), g["carteiras"].get(periodo)
        if c0 is None or ck is None:
            continue
        comparaveis += 1
        for lado, cart in (("agora", c0), ("antes", ck)):
            for p in cart:
                r = linhas.setdefault(p["ticker"], {"ticker": p["ticker"], "nome": p["nome"], "agora": 0.0, "antes": 0.0,
                                                    "valor_agora": 0.0, "valor_antes": 0.0, "gestores": set()})
                r[lado] += p["acoes"]
                r[f"valor_{lado}"] += p["valor"]
                r["gestores"].add(g["nome"])
    # preço por ação do trimestre atual; quem ZEROU não tem posição atual, então usa o
    # preço do trimestre antigo (desatualizado, mas sem ele a saída mais forte sumiria)
    tab = []
    for r in linhas.values():
        if r["agora"]:
            r["preco"] = r["valor_agora"] / r["agora"]
        elif r["antes"]:
            r["preco"] = r["valor_antes"] / r["antes"]
        else:
            r["preco"] = None
        tab.append(r)
    candidatos = sorted([r for r in tab if r["preco"]], key=lambda r: abs((r["agora"] - r["antes"]) * r["preco"]),
                        reverse=True)[:top * 5]
    for r in candidatos:  # corrige desdobramentos só onde importa
        r["antes"] *= fator_desdobramento(r["ticker"], alvo[periodo])
        r["fluxo"] = (r["agora"] - r["antes"]) * r["preco"]
    candidatos.sort(key=lambda r: r["fluxo"], reverse=True)

    def fmt(r):
        return {"ticker": r["ticker"], "nome": r["nome"], "fluxo": r["fluxo"], "acoes_antes": r["antes"],
                "acoes_agora": r["agora"], "n_gestores": len(r["gestores"])}

    entradas = [fmt(r) for r in candidatos if r["fluxo"] > 0][:top]
    saidas = [fmt(r) for r in reversed(candidatos) if r["fluxo"] < 0][:top]
    return {"disponivel": True, "periodo": periodo, "de": alvo[periodo], "ate": alvo["atual"],
            "gestores_comparaveis": comparaveis, "entradas": entradas, "saidas": saidas}
