"""Sessão 24 — revisão do ECC, achados 4.1 e 4.2: cache em disco sob concorrência (tmp único, cálculo único por chave,
histórico que cresce sem perder pedaço) e "serve o velho" só na borda (`memo_ttl` aninhado + `X-Analise-Dados-De`)."""
import os
import threading
import time

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import criar_conta, logar
from analisegrafica import cache
from analisegrafica.api import servicos
from analisegrafica.api.app import criar_app


@pytest.fixture
def pasta(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "CACHE", tmp_path)
    return tmp_path


def _df(inicio: int, n: int = 5) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=10_000, freq="min")[inicio:inicio + n]
    return pd.DataFrame({"close": np.arange(inicio, inicio + n, dtype=float)}, index=idx)


# ------------------------------------------------------------------ 4.1 — disco
def test_gravacoes_simultaneas_nao_se_misturam(pasta):
    def gravar(i):
        for j in range(15):
            cache.gravar("mesma", _df(i * 100 + j, 200))
    fios = [threading.Thread(target=gravar, args=(i,)) for i in range(12)]
    [f.start() for f in fios]
    [f.join() for f in fios]
    final = cache.ler("mesma")
    assert isinstance(final, pd.DataFrame) and len(final) == 200      # um dos lotes inteiro, nunca pedaço de dois
    assert not list(pasta.glob("*.tmp"))                             # nenhum .tmp esquecido


def test_memo_calcula_uma_vez_por_chave(pasta):
    chamadas = []

    def caro():
        chamadas.append(1)
        time.sleep(0.3)
        return {"ok": True}
    fios = [threading.Thread(target=cache.memo, args=("cara", 1, caro)) for _ in range(8)]
    [f.start() for f in fios]
    [f.join() for f in fios]
    assert len(chamadas) == 1 and cache.ler("cara") == {"ok": True}


def test_historico_que_cresce_nao_perde_pedaco_com_varios_fios(pasta):
    cache.acumular_serie("hist", _df(0))
    fios = [threading.Thread(target=cache.acumular_serie, args=("hist", _df(10 * (i + 1)))) for i in range(10)]
    [f.start() for f in fios]
    [f.join() for f in fios]
    h = cache.ler("hist")
    assert len(h) == 55 and h["close"].is_monotonic_increasing      # 11 pedaços de 5, nenhum perdido


def test_leitura_presa_nao_troca_o_historico_pelo_pedaco_novo(pasta, monkeypatch):
    cache.acumular_serie("hist", _df(0, 50))                         # 50 barras que o Yahoo não devolve mais

    def preso(arq):
        raise cache.CacheIlegivel(f"{arq.name}: PermissionError", preso=True)
    monkeypatch.setattr(cache, "_ler_arquivo", preso)
    volta = cache.acumular_serie("hist", _df(100))
    assert len(volta) == 5                                            # devolve o pedaço, mas…
    monkeypatch.undo()
    monkeypatch.setattr(cache, "CACHE", pasta)
    assert len(cache.ler("hist")) == 50                               # …o histórico no disco ficou intacto


def test_historico_corrompido_vai_para_o_lado_e_recomeca(pasta):
    cache.gravar("hist", _df(0))
    arq = pasta / "hist.pkl"
    arq.write_bytes(b"nao e pickle")
    junto = cache.acumular_serie("hist", _df(10))
    assert len(junto) == 5 and len(cache.ler("hist")) == 5
    assert len(list(pasta.glob("hist.corrompido-*.pkl"))) == 1        # guardado para conferir


def test_outro_processo_segurando_o_lock(pasta, monkeypatch):
    cache.acumular_serie("hist", _df(0))
    lock = pasta / "hist.pkl.lock"
    lock.write_text("outro processo")
    monkeypatch.setattr(cache, "LOCK_ESPERA_S", 0.3)
    junto = cache.acumular_serie("hist", _df(10))
    assert len(junto) == 10 and len(cache.ler("hist")) == 5           # junta na memória, não grava por cima
    velho = time.time() - cache.LOCK_VELHO_S - 5                      # .lock de processo que morreu: é removido
    os.utime(lock, (velho, velho))
    assert len(cache.acumular_serie("hist", _df(10))) == 10 and len(cache.ler("hist")) == 10
    assert not lock.exists()


# ------------------------------------------------------------------ 4.2 — memo_ttl só na borda
def test_dentro_de_um_calculo_o_valor_vencido_e_recalculado():
    versao = {"n": 0}

    @servicos.memo_ttl(0.2, velho_max=30)
    def interno():
        versao["n"] += 1
        return versao["n"]

    @servicos.memo_ttl(0.2, velho_max=30)
    def externo():
        return {"interno": interno()}

    assert externo() == {"interno": 1}
    time.sleep(0.3)                                    # os dois venceram
    assert externo() == {"interno": 1}                 # na BORDA: devolve o velho na hora e recalcula por trás
    for _ in range(50):
        time.sleep(0.05)
        if externo.idade() is not None and externo.idade() < 0.2:
            break
    # o recálculo de fundo do externo NÃO aceitou o interno velho: recalculou o interno (antes ficava 1)
    assert externo() == {"interno": 2}


def test_dados_de_e_o_mais_antigo_usado():
    @servicos.memo_ttl(60)
    def interno():
        return 1

    @servicos.memo_ttl(60)
    def externo():
        return interno() + 1

    interno()
    t_interno = interno.dados_de()
    time.sleep(0.05)
    externo()
    assert externo.dados_de() == pytest.approx(t_interno) and externo.idade() < interno.idade()


def test_fonte_fora_dentro_de_um_calculo_usa_o_velho():
    estado = {"cair": False}

    @servicos.memo_ttl(0.1, velho_max=30)
    def interno():
        if estado["cair"]:
            raise RuntimeError("fonte fora")
        return "dado"

    @servicos.memo_ttl(0.1, velho_max=30)
    def externo():
        return interno()

    assert externo() == "dado"
    estado["cair"] = True
    time.sleep(0.15)
    externo.limpar()                                   # o de fora precisa calcular de novo, agora
    assert externo() == "dado"                         # o interno caiu, mas o valor velho dele salvou o cálculo


def test_cabecalho_com_a_hora_do_dado(monkeypatch):
    from analisegrafica.api import servicos_macro as sm

    instante = time.time() - 600

    def macro():
        servicos._usou_dado(instante)                  # como se viesse de um valor guardado há 10 min
        return {"itens": [], "leitura": {"total": 0, "texto": ""}, "avisos": [], "ate": None, "nota": "", "fonte": ""}
    monkeypatch.setattr(sm, "tendencia_macro", macro)
    criar_conta("cliente", email="cliente@example.com")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    r = c.get("/api/mercado/macro")
    assert r.status_code == 200
    quando = pd.Timestamp(r.headers["X-Analise-Dados-De"])
    assert abs(quando.timestamp() - instante) < 2
    assert "X-Analise-Dados-De" not in c.get("/api/auth/estado").headers   # sem cache, sem cabeçalho


# ------------------------------------------------------------------ 4.3 — cotações da carteira por ativo
def test_cotacoes_guardadas_por_ativo(pasta, monkeypatch):
    from analisegrafica.dados import catalogo

    pedidos = []
    idx = pd.bdate_range("2025-01-01", periods=300)

    def baixar(tickers, **kw):
        pedidos.append(sorted(tickers))
        cols = pd.MultiIndex.from_product([tickers, ["Close"]])
        return pd.DataFrame(np.tile(np.linspace(10, 20, 300)[:, None], (1, len(tickers))), index=idx, columns=cols)
    monkeypatch.setattr(catalogo.yf, "download", baixar)
    a = catalogo.cotacoes(["AAA", "BBB"])
    assert set(a) == {"AAA", "BBB"} and a["AAA"]["preco"] == pytest.approx(20)
    b = catalogo.cotacoes(["BBB", "AAA", "CCC"])          # pôr um ativo: só ele é baixado
    assert set(b) == {"AAA", "BBB", "CCC"} and pedidos == [["AAA", "BBB"], ["CCC"]]
    catalogo.cotacoes(["AAA"])                             # outra carteira com o mesmo ativo: nada a baixar
    assert len(pedidos) == 2


# ------------------------------------------------------------------ 4.5 e 4.9 — orçamento de fundo e teto de chaves
def test_teto_de_chaves_por_funcao():
    @servicos.memo_ttl(60, max_chaves=3)
    def f(x):
        return x * 2

    for i in range(1, 6):
        assert f(i) == 2 * i
        time.sleep(0.01)
    assert f.idade(1) is None and f.idade(2) is None          # os calculados há mais tempo saíram
    assert all(f.idade(i) is not None for i in (3, 4, 5))


def test_recalculos_de_fundo_tem_orcamento_comum():
    agora, pico, trava = [0], [0], threading.Lock()

    @servicos.memo_ttl(0.1, velho_max=30)
    def lento(x):
        with trava:
            agora[0] += 1
            pico[0] = max(pico[0], agora[0])
        time.sleep(0.2)
        with trava:
            agora[0] -= 1
        return x

    for i in range(8):
        lento(i)
    pico[0] = 0
    time.sleep(0.15)                       # todos venceram
    for i in range(8):
        lento(i)                           # na borda: devolve o velho e dispara 8 recálculos de fundo
    time.sleep(1.2)
    assert 1 <= pico[0] <= servicos.FUNDO_SIMULTANEOS


# ------------------------------------------------------------------ 2.8 — ETF de cripto que a fonte não devolveu
def test_etf_de_cripto_fora_nao_vira_sem_etf(monkeypatch):
    from analisegrafica.analise import fluxo
    from analisegrafica.ativos import ETFS_CRIPTO

    etfs = ETFS_CRIPTO["BTC-USD"]
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2023-01-02", periods=500)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 500)))
    bruto = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)

    def diario(t):
        if t == etfs[0]:
            raise RuntimeError("fonte fora")
        return fluxo.metricas_diarias(bruto)
    monkeypatch.setattr(servicos, "_diario", diario)
    monkeypatch.setattr(servicos, "_intraday_limpo", lambda a, d: (_ for _ in ()).throw(RuntimeError("sem intraday")))
    limpar = getattr(servicos.capital, "limpar", lambda: None)   # capital() guarda o resultado em memória
    limpar()
    inst = servicos.capital("BTC-USD")["institucional"]
    assert inst["etfs_fora"] == [etfs[0]] and etfs[0] in inst["nota"] and "Sem ETF" not in inst["nota"]
    monkeypatch.setattr(servicos, "_diario", lambda t: (_ for _ in ()).throw(RuntimeError("fonte fora")) if t in etfs
                        else fluxo.metricas_diarias(bruto))
    limpar()
    inst = servicos.capital("BTC-USD")["institucional"]
    limpar()
    assert inst["etfs_fora"] == etfs and "não responderam" in inst["nota"]
