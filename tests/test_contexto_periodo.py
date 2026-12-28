"""Contexto do período (sessão 35): a figura GRANDE que atravessa o período, inclusive a que começou antes dele.

Pedido do usuário: "de 3/12/25 a 3/12/26 na NVIDIA se formou uma cunha ascendente que virou para baixo, mas ela já
estava se formando desde antes". Sem internet: série sintética com essa forma.
"""
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from analisegrafica.analise import padroes
from analisegrafica.api import servicos as s
from analisegrafica.api import servicos_agenda
from analisegrafica.api.app import criar_app

from conftest import criar_conta, logar

N_TOTAL, INICIO = 420, 220          # o período são as últimas 200 barras; as 220 de antes são o contexto


def _cunha_que_comecou_antes() -> pd.DataFrame:
    """Oscila entre duas retas que SOBEM e CONVERGEM (fundos sobem mais rápido), começando bem antes do período;
    na barra 350 o preço desaba e rompe a reta de baixo."""
    i = np.arange(N_TOTAL, dtype=float)
    sup = 100 + 0.10 * i
    inf = 60 + 0.18 * i                                  # mais inclinada: as retas se encontram na barra 500
    close = inf + (sup - inf) * (1 - np.cos(2 * np.pi * i / 160)) / 2     # topos em 80, 240; fundos em 160, 320
    queda = i > 350
    close[queda] = close[350] - 1.0 * (i[queda] - 350)
    rng = np.random.default_rng(5)
    alto = close + 0.15 + np.abs(rng.normal(0, 0.05, N_TOTAL))
    baixo = close - 0.15 - np.abs(rng.normal(0, 0.05, N_TOTAL))
    idx = pd.bdate_range("2024-01-02", periods=N_TOTAL)
    return pd.DataFrame({"open": close, "high": alto, "low": baixo, "close": close,
                         "volume": np.linspace(2e6, 1e6, N_TOTAL)}, index=idx)


def test_contexto_acha_a_cunha_que_comecou_antes_do_periodo():
    df = _cunha_que_comecou_antes()
    ctx = padroes.contexto(df, INICIO)
    assert ctx["disponivel"] and ctx["pivos_no_periodo"] <= padroes.CONTEXTO_PIVOS_NO_PERIODO
    cunhas = [f for f in ctx["figuras"] if f["tipo"] == "cunha_ascendente"]
    assert cunhas, [f["tipo"] for f in ctx["figuras"]]
    c = cunhas[0]
    assert c["comecou_antes"] and c["vies_classico"] == "baixa"
    assert pd.Timestamp(c["inicio"][-4:] + "-" + c["inicio"][3:5] + "-" + c["inicio"][:2]) < df.index[INICIO]
    assert c["status"]["estado"] == "rompido_baixo"
    assert "ANTES do período" in c["resumo"][0] and "barreira" not in c       # a barreira é da escala fina
    assert ctx["inicio_periodo"] == df.index[INICIO].strftime("%d/%m/%Y") and "retrospecto" in ctx["nota"]


def test_so_com_as_barras_do_periodo_a_cunha_fica_cortada():
    """O porquê do contexto: sem as barras de antes, sobram pontos de menos para reconhecer a cunha."""
    so_periodo = _cunha_que_comecou_antes().iloc[INICIO:]
    ctx = padroes.contexto(so_periodo, 0)
    assert not any(f["tipo"] == "cunha_ascendente" for f in ctx.get("figuras", []))
    assert not any(f["comecou_antes"] for f in ctx.get("figuras", []))


def test_reconhecimento_do_contexto_usa_so_o_passado():
    """Na escala do contexto também: as figuras que encaixam em T são as mesmas com a série cortada em T."""
    df = _cunha_que_comecou_antes()
    h, l, c = (df[k].to_numpy() for k in ("high", "low", "close"))
    a = padroes.atr(df)
    lim = 4.0
    ps = padroes.zigzag(h, l, a, lim)
    esc = padroes.Escala(fator=lim / padroes.LIMIAR_ZIGZAG, barras_min=50, barras_max=400, bandeiras=False)
    vistos = 0
    for p in ps:
        T = p.c
        val = [q for q in ps if q.c <= T]
        cheio = [d.tipo for d in padroes.candidatas(val, c, h, l, a, T, esc)]
        cortado = [d.tipo for d in padroes.candidatas(val, c[:T + 1], h[:T + 1], l[:T + 1], a[:T + 1], T, esc)]
        assert cheio == cortado
        vistos += bool(cheio)
    assert vistos            # o teste não passou "de graça"


def test_figura_que_e_detalhe_de_outra_maior_fica_de_fora():
    """Os mesmos pontos podem ser um topo duplo E o fim de uma cunha maior: no contexto, fica a maior."""
    ctx = padroes.contexto(_cunha_que_comecou_antes(), INICIO)
    conjuntos = [{p["tempo"] for p in f["pivos"]} for f in ctx["figuras"]]
    for i, a in enumerate(conjuntos):
        assert not any(i != j and a <= b for j, b in enumerate(conjuntos))


def test_escala_fina_nao_mudou():
    """`classificar` = a 1ª candidata, e a escala padrão é a de sempre (a leitura de agora e a calibração não mudam)."""
    assert padroes.ESCALA_FINA == padroes.Escala(1.0, 10, 150, True)
    df = _cunha_que_comecou_antes()
    h, l, c = (df[k].to_numpy() for k in ("high", "low", "close"))
    a = padroes.atr(df)
    ps = padroes.zigzag(h, l, a)
    for j in range(3, len(ps)):
        T = ps[j].c
        d = padroes.classificar(ps[:j + 1], c, h, l, a, T)
        primeira = next(padroes.candidatas(ps[:j + 1], c, h, l, a, T), None)
        assert (d is None and primeira is None) or (d.tipo == primeira.tipo and d.pivos == primeira.pivos)


def test_poucas_barras_nao_inventa_contexto():
    df = _cunha_que_comecou_antes().iloc[:50]
    assert padroes.contexto(df, 20)["disponivel"] is False


# ------------------------------------------------------------------ escala à mão e calibração (sessão 36)
def test_escala_escolhida_a_mao():
    df = _cunha_que_comecou_antes()
    auto = padroes.contexto(df, INICIO)
    mao = padroes.contexto(df, INICIO, limiar=3.0)
    assert auto["automatico"] and auto["limiar_atr"] == auto["limiar_auto"]
    assert not mao["automatico"] and mao["limiar_atr"] == 3.0 and mao["limiar_auto"] == auto["limiar_auto"]
    assert "escolhida à mão" in mao["nota"] and mao["limiares"] == list(padroes.CONTEXTO_LIMIARES)
    try:
        padroes.contexto(df, INICIO, limiar=4.2)
    except ValueError as e:
        assert "inválida" in str(e)
    else:
        raise AssertionError("escala fora da lista tem que ser recusada")


def test_regua_do_contexto():
    """Barreira e horizonte escalados juntos com o ATR da escala (a figura mostrada e a medida usam a mesma régua)."""
    pc = padroes.params_contexto(5.0, 252)
    assert abs(pc.barreira_atr - padroes.BARREIRA_ATR * 5 / 1.5) < 1e-9
    assert pc.horizonte == round(padroes.HORIZONTE * (5 / 1.5) ** 2) and pc.passo_base == pc.horizonte // 4
    assert pc.escala.barras_min == 250 // 4 and pc.escala.barras_max == 500 and not pc.escala.bandeiras
    assert padroes.barras_tipicas(251) == padroes.barras_tipicas(252) == 250


def _passeio(seed, n=1500):
    rng = np.random.default_rng(seed)
    close = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.016, n)))
    alto = close * (1 + np.abs(rng.normal(0, 0.007, n)))
    baixo = close * (1 - np.abs(rng.normal(0, 0.007, n)))
    return pd.DataFrame({"open": close, "high": alto, "low": baixo, "close": close, "volume": rng.lognormal(15, 0.3, n)},
                        index=pd.bdate_range("2018-01-02", periods=n))


def test_calibracao_do_contexto_compara_com_a_taxa_base():
    cal = padroes.calibrar_contexto({f"S{k}": _passeio(k) for k in range(6)}, 4.0, 252)
    assert 0 < cal["taxa_base_sobe"] < 1 and cal["n_base"] > 50 and cal["n_series"] == 6
    assert cal["metodo"]["barreira_atr"] > padroes.BARREIRA_ATR and cal["metodo"]["horizonte_barras"] > padroes.HORIZONTE
    for est in cal["figuras"].values():
        assert est["sobe"] + est["desce"] == est["n"] and "q_valor" in est
    assert sum(e["vantagem"] for e in cal["figuras"].values()) <= 1        # passeio aleatório: vantagem tem que ser rara


def test_texto_da_estatistica_usa_a_barreira_da_escala():
    est = {"n": 40, "sobe": 30, "desce": 10, "p_sobe": 0.75, "ic95_sobe": [0.6, 0.86], "p_valor": 0.001, "q_valor": 0.01,
           "estavel": True, "vantagem": True}
    txt = padroes.estatistica_texto("cunha_ascendente", est, 0.5, barreira_atr=2 * 5 / 1.5)["texto"]
    assert "6,7 ATR" in txt


# ------------------------------------------------------------------ API
def _horas(df: pd.DataFrame) -> pd.DataFrame:
    """A mesma forma em barras de 60 min (com fuso, como o intraday da fonte)."""
    idx = pd.date_range("2025-01-02 09:30", periods=len(df), freq="h", tz="America/New_York")
    return df.set_index(idx)


def test_rota_do_contexto(monkeypatch):
    df = _cunha_que_comecou_antes()
    monkeypatch.setattr(s, "ativo", lambda texto: s.classificar(texto.upper(), "EQUITY"))
    monkeypatch.setattr(s, "_barras", lambda t, periodo: (_horas(df) if periodo == "1m" else df).iloc[INICIO:])
    monkeypatch.setattr(s, "_historico", lambda t, intervalo: _horas(df) if intervalo == "60m" else df)
    monkeypatch.setattr(s, "calibracao_contexto", lambda universo, intervalo, limiar, barras: None)
    monkeypatch.setattr(s, "calibracao", lambda universo, escala: None)
    s.contexto.limpar()
    s.padroes.limpar()
    try:
        criar_conta("cliente", email="cliente@example.com")
        c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
        j = c.get("/api/ativos/TESTE/contexto", params={"periodo": "1a"}).json()
        assert j["disponivel"] and j["automatico"]
        cunha = next(f for f in j["figuras"] if f["tipo"] == "cunha_ascendente")
        assert cunha["comecou_antes"] and cunha["estatistica"]["disponivel"] is False    # sem calibração: não inventa
        assert j["metodo"]["barreira_atr"] > 2 and j["escala_calibracao"] == "diario"
        # a escala à mão; fora da lista ou fora de 2–8: 422
        j2 = c.get("/api/ativos/TESTE/contexto", params={"periodo": "1a", "limiar": 3}).json()
        assert j2["limiar_atr"] == 3 and not j2["automatico"]
        assert c.get("/api/ativos/TESTE/contexto", params={"periodo": "1a", "limiar": 4.2}).status_code == 422
        assert c.get("/api/ativos/TESTE/contexto", params={"periodo": "1a", "limiar": 9}).status_code == 422
        # no gráfico de 1 hora (período de 1 mês): barras de 60 min, com fuso
        j3 = c.get("/api/ativos/TESTE/contexto", params={"periodo": "1m"}).json()
        assert j3["disponivel"] and j3["escala_calibracao"] == "intraday"
        assert any(f["tipo"] == "cunha_ascendente" and f["comecou_antes"] for f in j3["figuras"])
        # 5 e 15 min: aviso (a fonte guarda pouco para trás)
        assert "15 min" in c.get("/api/ativos/TESTE/contexto", params={"periodo": "1s"}).json()["motivo"]
        # a análise de agora não carrega mais o contexto (rota própria: trocar a escala não refaz a análise)
        assert "contexto" not in c.get("/api/ativos/TESTE/padroes", params={"periodo": "1a"}).json()
        # fonte fora: aviso só no contexto
        monkeypatch.setattr(s, "_historico", lambda t, intervalo: (_ for _ in ()).throw(OSError("fora")))
        s.contexto.limpar()
        j4 = c.get("/api/ativos/TESTE/contexto", params={"periodo": "1a"}).json()
        assert j4["disponivel"] is False and "indisponível" in j4["motivo"]
        assert TestClient(criar_app(aquecer=False)).get("/api/ativos/TESTE/contexto").status_code == 401    # sem login
    finally:
        s.contexto.limpar()
        s.padroes.limpar()


def test_agenda_recebe_o_contexto(monkeypatch):
    df = _cunha_que_comecou_antes()
    monkeypatch.setattr(s, "ativo", lambda texto: s.classificar(texto.upper(), "EQUITY"))
    monkeypatch.setattr(s, "_barras", lambda t, periodo: df.iloc[INICIO:])
    monkeypatch.setattr(s, "_historico", lambda t, intervalo: df)
    monkeypatch.setattr(s, "calibracao_contexto", lambda universo, intervalo, limiar, barras: None)
    monkeypatch.setattr(s, "calibracao", lambda universo, escala: None)
    s.contexto.limpar()
    s.padroes.limpar()
    try:
        res = servicos_agenda._analisar_para_agenda("TESTE", "1a")
        assert res["contexto"]["disponivel"] and "contexto" not in s.padroes("TESTE", "1a")   # o cache não foi mexido
    finally:
        s.contexto.limpar()
        s.padroes.limpar()


def test_bilhete_da_agenda_traz_o_contexto():
    from datetime import datetime

    from analisegrafica.relatorio import bilhete_grafico
    df = _cunha_que_comecou_antes()
    res = padroes.analisar(df.iloc[INICIO:], intraday=False, calibracao=None)
    res["contexto"] = padroes.contexto(df, INICIO)
    md, _ass, _linha = bilhete_grafico.gerar("TESTE", "1a", res, None, datetime(2026, 12, 3, 9, 0), "teste")
    assert "## Contexto do período (escala maior)" in md and "Cunha ascendente" in md and "ANTES do período" in md
    assert "retrospecto" in md
