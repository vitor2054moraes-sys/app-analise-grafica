"""Sessão 43 — leitor do SGS do Banco Central do Brasil (macro Brasil). Offline: sem rede."""
import pandas as pd
import pytest

from analisegrafica.dados import bcb


def test_ler_sgs_datas_e_valores():
    dados = [{"data": "01/12/2026", "valor": "13.75"},
             {"data": "02/12/2026", "valor": "13.75"},
             {"data": "ruim", "valor": "1"},        # data inválida → a linha sai
             {"data": "03/12/2026", "valor": ""}]   # valor vazio → NaN, mas a data entra
    s = bcb._ler(dados)
    assert len(s) == 3                               # a linha com data inválida foi descartada
    assert list(s.index[:2]) == [pd.Timestamp("2026-12-01"), pd.Timestamp("2026-12-02")]
    assert s.iloc[0] == 13.75
    assert s.index.is_monotonic_increasing
    assert pd.isna(s.loc["2026-12-03"])              # valor vazio vira NaN


def test_codigo_invalido_nao_vai_a_rede():
    with pytest.raises(ValueError):
        bcb.serie("abc")
    with pytest.raises(ValueError):
        bcb.serie("432; DROP")
