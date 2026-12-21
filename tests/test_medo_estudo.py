"""Sessão 38: o que aconteceu DEPOIS das entradas em medo extremo ou ganância extrema (oferecido na sessão 36).

Caso = o fechamento do dia da entrada; retorno = h pregões depois; base = o mesmo retorno de um dia qualquer. Teste de
Mann-Whitney, Benjamini-Hochberg entre as células e as duas metades do período. Sem internet: o índice é trocado.
"""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from conftest import APP, criar_conta, logar
from analisegrafica.analise import medo
from analisegrafica.api import servicos as s
from analisegrafica.api import servicos_medo as smd
from analisegrafica.api.app import criar_app


def _sintetico(n=2000, espaco=70, empurrao=0.005, dias_empurrao=20, semente=1):
    """Índice neutro (50) com uma entrada em medo extremo a cada `espaco` pregões; o preço sobe `empurrao` por dia nos
    `dias_empurrao` pregões depois de cada entrada (o efeito que o estudo precisa achar) e é ruído no resto."""
    idx = pd.bdate_range("2015-01-01", periods=n)
    ind = np.full(n, 50.0)
    ret = np.random.default_rng(semente).normal(0, 0.01, n)
    entradas = list(range(30, n - 70, espaco))
    for i in entradas:
        ind[i:i + 3] = 20.0                       # 3 dias em medo extremo = UMA entrada
        ret[i + 1:i + 1 + dias_empurrao] += empurrao
    preco = 100 * np.exp(np.cumsum(ret))
    return pd.Series(ind, index=idx), pd.Series(preco, index=idx), entradas


def _cel(r, lado, h):
    return next(c for c in r["celulas"] if c["lado"] == lado and c["horizonte"] == h)


def test_acha_o_efeito_quando_ele_existe():
    ind, fech, entradas = _sintetico()
    r = medo.estudo_extremos({"X": (ind, fech)})
    assert r["n_entradas"] == len(entradas) and r["horizontes"] == [5, 20, 60]
    for h in (5, 20):
        c = _cel(r, "medo", h)
        assert c["n"] == len(entradas) and c["veredito"] == "diferenca" and c["sentido"] == "mais"
        assert c["q"] < 0.05 and c["estavel"] and c["casos"]["subiu"] > c["base"]["subiu"]
    # sem nenhuma entrada em ganância extrema: a célula só descreve, não testa
    g = _cel(r, "ganancia", 5)
    assert g["n"] == 0 and g["veredito"] == "poucos_casos" and g["p"] is None and g["q"] is None


def test_retorno_comeca_no_fechamento_da_entrada():
    """Sem olhar o futuro: o índice do dia só usa dados até aquele fechamento; o retorno sai DESSE fechamento."""
    ind, fech, entradas = _sintetico()
    r = medo.estudo_extremos({"X": (ind, fech)})
    i = entradas[-1]
    caso = r["casos"][0]                                   # o mais recente primeiro
    assert caso["data"] == ind.index[i].strftime("%Y-%m-%d") and caso["lado"] == "medo" and caso["valor"] == 20.0
    assert caso["r5"] == pytest.approx(round((fech.iloc[i + 5] / fech.iloc[i] - 1) * 100, 2))
    assert caso["r60"] == pytest.approx(round((fech.iloc[i + 60] / fech.iloc[i] - 1) * 100, 2))


def test_entrada_perto_do_fim_nao_tem_retorno_e_fica_fora_da_celula():
    ind, fech, _ = _sintetico(n=400)
    ind.iloc[-10:-7] = 20.0                                # entrada a 10 pregões do fim: há r5, não há r20 nem r60
    r = medo.estudo_extremos({"X": (ind, fech)})
    caso = r["casos"][0]
    assert caso["r5"] is not None and caso["r20"] is None and caso["r60"] is None
    assert _cel(r, "medo", 5)["n"] == _cel(r, "medo", 20)["n"] + 1


def test_janelas_nao_se_sobrepoem_no_mesmo_ativo():
    """Duas entradas a 10 pregões uma da outra: contam as duas no horizonte de 5, só a 1ª nos de 20 e 60."""
    idx = pd.bdate_range("2020-01-01", periods=200)
    ind = pd.Series(50.0, index=idx)
    ind.iloc[[50, 60]] = 20.0
    fech = pd.Series(np.linspace(100, 120, 200), index=idx)
    r = medo.estudo_extremos({"X": (ind, fech)})
    assert [_cel(r, "medo", h)["n"] for h in (5, 20, 60)] == [2, 1, 1]


def test_sem_efeito_nao_inventa_vantagem():
    """Índice ao acaso e preço ao acaso: nenhuma célula pode sair com 'diferenca'."""
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2012-01-01", periods=2500)
    ind = pd.Series(np.clip(rng.normal(50, 22, 2500), 0, 100), index=idx)
    fech = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.015, 2500))), index=idx)
    r = medo.estudo_extremos({"X": (ind, fech)})
    testadas = [c for c in r["celulas"] if c["p"] is not None]
    assert testadas, "o sorteio precisa ter casos suficientes para testar"
    assert all(c["veredito"] == "sem_vantagem" for c in testadas)


def test_carteira_no_maximo_3_casos_por_semana():
    """Cinco ativos com a MESMA entrada no mesmo dia: um pânico geral não vira cinco casos independentes."""
    ind, fech, entradas = _sintetico(n=600)
    r = medo.estudo_extremos({t: (ind, fech) for t in ("A", "B", "C", "D", "E")})
    c = _cel(r, "medo", 5)
    assert c["n_antes_do_limite"] == 5 * c["n"] // 3 and c["n"] == 3 * len(entradas)
    assert r["max_por_semana"] == 3 and r["n_ativos"] == 5
    # um ativo só: sem limite por semana
    assert medo.estudo_extremos({"A": (ind, fech)})["max_por_semana"] is None


def test_serie_vazia_nao_quebra():
    r = medo.estudo_extremos({"X": (pd.Series(dtype=float), pd.Series(dtype=float))})
    assert r["n_entradas"] == 0 and all(c["veredito"] == "poucos_casos" for c in r["celulas"])
    assert r["de"] is None and r["casos"] == []


# ------------------------------------------------------------------ pela API
@pytest.fixture
def cli(monkeypatch):
    criar_conta("cliente", email="cliente@example.com")
    criar_conta("cliente", email="outro@example.com", nome="Outra Pessoa")
    c = logar(TestClient(criar_app(aquecer=False)), "cliente@example.com")
    cid = c.post("/api/carteiras", json={"nome": "Humor"}, headers=APP).json()["id"]
    for t in ("NVDA", "MSFT"):
        c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": t}, headers=APP)
    ind, fech, _ = _sintetico()

    def falso(t):
        if t == "MSFT":
            raise ValueError("sem histórico")
        return {"ticker": t, "serie": ind, "fechamento": fech, "leitura": medo.leitura(ind)}

    monkeypatch.setattr(smd, "medo_diario", falso)
    monkeypatch.setattr(s, "_tipo_do_perfil", lambda t: None)
    smd.medo_estudo.limpar()
    smd._medo_estudo_ativos.limpar()
    yield c, cid
    smd.medo_estudo.limpar()
    smd._medo_estudo_ativos.limpar()


def test_rotas_do_ativo_e_da_carteira(cli):
    c, cid = cli
    j = c.get("/api/ativos/NVDA/medo/estudo").json()
    assert j["ticker"] == "NVDA" and len(j["celulas"]) == 6 and "Mann-Whitney" in j["nota"]
    assert c.get("/api/ativos/MSFT/medo/estudo").status_code in (400, 422)      # sem histórico: erro claro
    k = c.get(f"/api/carteiras/{cid}/medo/estudo").json()
    assert k["fora"] == ["MSFT"] and k["n_ativos"] == 1                          # um ativo sem histórico não derruba
    outro = logar(TestClient(criar_app(aquecer=False)), "outro@example.com")
    assert outro.get(f"/api/carteiras/{cid}/medo/estudo").status_code == 404   # a carteira de outra pessoa


def test_nota_do_servidor_tem_a_traducao_na_tela():
    """A tela traduz a nota pelo dicionário (chave = o texto em português): mudar o texto aqui sem mudar lá deixa o
    inglês para trás sem ninguém ver."""
    from pathlib import Path
    dic = (Path(__file__).parents[1] / "web" / "src" / "util" / "idioma_en.ts").read_text(encoding="utf-8")
    assert f'"{smd.NOTA_ESTUDO_MEDO}":' in dic
