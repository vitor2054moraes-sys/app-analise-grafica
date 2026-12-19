"""Sessão 41 — auditoria ECC, achado 4.7 ("respostas pesadas montadas barra a barra").

Medido antes de mexer (dados sintéticos, sem rede): o gráfico completo levava ~0,9 s com 9 mil barras diárias e ~1,5 s
com 10 mil intradiárias. Quase todo o tempo ia na cadeia de `isinstance` do `limpo` e no `_tempo` de cada barra. Depois:
~0,2 s nos dois. Estes testes garantem que a resposta é IGUAL à do código de antes, copiado aqui como referência."""
import math
import types
from datetime import date

import numpy as np
import pandas as pd
import pytest

from analisegrafica.api import servicos as sv


# ------------------------------------------------------------------ o código de antes (referência)
def limpo_antes(x):
    if isinstance(x, dict):
        return {str(k): limpo_antes(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [limpo_antes(v) for v in x]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x) if np.isfinite(x) else None
    if isinstance(x, (pd.Timestamp, date)):
        return x.isoformat()
    if isinstance(x, pd.DataFrame):
        return limpo_antes(x.to_dict("records"))
    if isinstance(x, pd.Series):
        return limpo_antes(x.to_dict())
    return x


def velas_antes(df, tempos):
    velas = [{"time": t, "open": float(o), "high": float(h), "low": float(lo), "close": float(c)}
             for t, o, h, lo, c in zip(tempos, df["open"], df["high"], df["low"], df["close"])]
    sobe = (df["close"] >= df["open"]).to_numpy()
    volume = [{"time": t, "value": float(v), "sobe": bool(s)} for t, v, s in zip(tempos, df["volume"], sobe)]
    return velas, volume


def linhas_antes(medias, tempos):
    return {nome: [{"time": t, "value": float(v)} for t, v in zip(tempos, s) if pd.notna(v)] for nome, s in medias.items()}


# ------------------------------------------------------------------ dados sintéticos
def _df(indice):
    n = len(indice)
    rng = np.random.default_rng(7)
    c = 100 + rng.standard_normal(n).cumsum()
    df = pd.DataFrame({"open": c + rng.standard_normal(n) * .1, "high": c + 1, "low": c - 1, "close": c,
                       "volume": rng.integers(0, 1_000_000, n).astype(float)}, index=indice)
    df.iloc[3, df.columns.get_loc("close")] = np.nan          # uma barra com buraco
    df.iloc[5, df.columns.get_loc("volume")] = np.inf
    return df


INDICES = {
    "diario_desde_1965": pd.date_range("1965-01-04", periods=400, freq="B"),          # datas antes de 1970
    "intraday_ny": pd.date_range("2026-03-06 09:30", periods=900, freq="1min", tz="America/New_York"),  # horário de verão
    "intraday_sp": pd.date_range("2026-01-05 10:00", periods=300, freq="5min", tz="America/Sao_Paulo"),
    "utc_em_us": pd.DatetimeIndex(pd.date_range("2020-01-01", periods=50, freq="D", tz="UTC").as_unit("us")),
}


@pytest.mark.parametrize("nome", INDICES)
@pytest.mark.parametrize("intraday", [True, False])
def test_tempos_de_uma_vez_iguais_aos_de_cada_barra(nome, intraday):
    indice = INDICES[nome]
    assert sv._tempos(indice, intraday) == [sv._tempo(i, intraday) for i in indice]
    assert sv._tempos(list(indice), intraday) == [sv._tempo(i, intraday) for i in indice]   # fora de DatetimeIndex


@pytest.mark.parametrize("nome", INDICES)
def test_velas_volume_e_linhas_iguais_as_de_antes(nome):
    df = _df(INDICES[nome])
    tempos = sv._tempos(df.index, True)
    medias = {"MM20": df["close"].rolling(20, min_periods=20).mean(), "VWAP": df["close"] * 0 + np.inf}
    assert sv.limpo(sv._velas_volume(df, tempos)) == limpo_antes(velas_antes(df, tempos))
    assert sv.limpo(sv._linhas(medias, tempos)) == limpo_antes(linhas_antes(medias, tempos))


def test_limpo_igual_ao_de_antes_em_tipos_misturados():
    x = {"f": 1.5, "nan": float("nan"), "inf": -math.inf, "i": 3, "b": True, "s": "x", "n": None,
         "np": [np.float64(2.5), np.float32("nan"), np.int64(7), np.bool_(False)], 1: (1, 2.0), "set": {4},
         "ts": pd.Timestamp("2026-12-19 10:00", tz="UTC"), "d": date(2026, 12, 19),
         "df": pd.DataFrame({"a": [1.0, np.nan]}), "serie": pd.Series({"k": np.float64(1)}),
         "aninhado": [{"v": [float("inf"), {"w": np.nan}]}]}
    assert sv.limpo(x) == limpo_antes(x)
    assert type(sv.limpo(np.float64(1.0))) is float and sv.limpo(True) is True


@pytest.mark.parametrize("intervalo, indice", [
    ("1d", pd.date_range("1990-01-01", periods=600, freq="B")),
    ("1wk", pd.date_range("2000-01-03", periods=300, freq="W-MON")),
    ("1mo", pd.date_range("1985-01-01", periods=200, freq="MS")),
    ("5m", pd.date_range("2026-03-06 09:30", periods=500, freq="5min", tz="America/New_York")),
])
def test_grafico_completo_igual_ao_de_antes(monkeypatch, intervalo, indice):
    df = _df(indice)
    monkeypatch.setattr(sv, "ativo", lambda t: types.SimpleNamespace(ticker="SINT", fuso="America/New_York"))
    monkeypatch.setattr(sv, "_historico", lambda t, i: df)
    novo = sv.grafico_completo("SINT", intervalo)
    intraday = intervalo in sv.INTRADAY
    tempos = [sv._tempo(i, intraday) for i in df.index]
    velas, volume = velas_antes(df, tempos)
    assert novo["velas"] == limpo_antes(velas) and novo["volume"] == limpo_antes(volume)
    c = df["close"]
    if intraday:
        tp = (df["high"] + df["low"] + c) / 3
        dia = pd.Series(df.index.date, index=df.index)
        medias = {"VWAP do dia": (tp * df["volume"]).groupby(dia).cumsum() / df["volume"].groupby(dia).cumsum().replace(0, np.nan)}
    elif intervalo == "1d":
        medias = {f"MM{n}": c.rolling(n, min_periods=n).mean() for n in (20, 50, 200)}
    elif intervalo == "1wk":
        medias = {f"MM{n} semanas": c.rolling(n, min_periods=n).mean() for n in (10, 40)}
    else:
        medias = {"MM12 meses": c.rolling(12, min_periods=12).mean()}
    assert novo["medias"] == limpo_antes(linhas_antes(medias, tempos))
