"""Brasil: negociações de administradores e controladores (CVM, art. 11 da Res. 44).

Fonte oficial e gratuita: Portal de Dados Abertos da CVM
  - VLMO  (valores mobiliários negociados e detidos): quem negociou, cargo,
    tipo de movimentação (compra à vista, venda à vista, termo, empréstimo,
    plano de remuneração...), quantidade, preço e data.
  - FCA   (formulário cadastral): liga o código de negociação (PETR4) ao CNPJ.

Atenção: o dado é MENSAL e entregue até ~10 dias após o fim do mês, então é
um sinal lento — serve para confirmar quem está do lado comprador/vendedor
no médio prazo, não para timing intradiário.
"""
from __future__ import annotations

import io
import re
import zipfile

import numpy as np
import pandas as pd
import requests

from .. import cache

URL_VLMO = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/VLMO/DADOS/vlmo_cia_aberta_{ano}.zip"
URL_FCA = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/FCA/DADOS/fca_cia_aberta_{ano}.zip"

# Categoria e sinal de cada tipo de movimentação
_MERCADO_COMPRA = {"Compra à vista", "Compra à termo", "Compra"}
_MERCADO_VENDA = {"Venda à vista", "Venda à termo", "Venda"}
_EMPRESTIMO = re.compile(r"empr[eé]stimo", re.I)
_REMUNERACAO = re.compile(r"plano de remunera|op[cç][aã]o de compra|exerc[ií]cio", re.I)
_CORPORATIVO = re.compile(r"desdobramento|bonifica|grupamento|subscri|incorpora|cis[aã]o", re.I)


def _baixar_zip(url: str, validade_h: float) -> dict[str, bytes] | None:
    def baixar():
        r = requests.get(url, timeout=60)
        if r.status_code != 200:
            return None
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            return {n: z.read(n) for n in z.namelist()}

    return cache.memo("cvm_" + url.rsplit("/", 1)[-1], validade_h, baixar)


def _csv(conteudo: bytes) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(conteudo), sep=";", encoding="latin1", dtype=str)


def mapa_tickers(ano: int) -> pd.DataFrame:
    for a in (ano, ano - 1):
        arquivos = _baixar_zip(URL_FCA.format(ano=a), 24 * 7)
        if not arquivos:
            continue
        nome = next((n for n in arquivos if "valor_mobiliario" in n), None)
        if nome:
            df = _csv(arquivos[nome])
            return df[["CNPJ_Companhia", "Nome_Empresarial", "Codigo_Negociacao", "Valor_Mobiliario"]].dropna(
                subset=["Codigo_Negociacao"]
            )
    return pd.DataFrame(columns=["CNPJ_Companhia", "Nome_Empresarial", "Codigo_Negociacao", "Valor_Mobiliario"])


def _classe(ticker_base: str) -> str | None:
    m = re.search(r"(\d+)$", ticker_base)
    return {"3": "ON", "4": "PN", "5": "PNA", "6": "PNB", "11": "UNIT"}.get(m.group(1)) if m else None


def _categoria(tipo: str) -> tuple[str, int]:
    if tipo in _MERCADO_COMPRA:
        return "Mercado", 1
    if tipo in _MERCADO_VENDA:
        return "Mercado", -1
    if _EMPRESTIMO.search(tipo):
        return "Empréstimo (aluguel)", 0
    if _REMUNERACAO.search(tipo):
        return "Remuneração", 0
    if _CORPORATIVO.search(tipo):
        return "Evento societário", 0
    return "Outros", 0


def movimentacoes(ticker: str, hoje: pd.Timestamp | None = None, anos: int = 2) -> pd.DataFrame:
    hoje = hoje or pd.Timestamp.today()
    base = ticker.upper().replace(".SA", "")
    mapa = mapa_tickers(hoje.year)
    linha = mapa[mapa["Codigo_Negociacao"].str.upper() == base]
    if linha.empty:
        return pd.DataFrame()
    cnpj = linha["CNPJ_Companhia"].iloc[0]

    partes = []
    for ano in range(hoje.year - anos + 1, hoje.year + 1):
        validade = 24 if ano >= hoje.year - 1 else 24 * 365
        arquivos = _baixar_zip(URL_VLMO.format(ano=ano), validade)
        if not arquivos:
            continue
        nome = next((n for n in arquivos if "_con_" in n), None)
        if not nome:
            continue
        df = _csv(arquivos[nome])
        partes.append(df[df["CNPJ_Companhia"] == cnpj])
    if not partes:
        return pd.DataFrame()
    df = pd.concat(partes, ignore_index=True)
    # a CVM mantém TODAS as versões (reapresentações) do mesmo mês: fica só a última,
    # senão cada negócio de um mês reapresentado é contado duas vezes
    df["_versao"] = pd.to_numeric(df["Versao"], errors="coerce")
    ultima = df.groupby("Data_Referencia")["_versao"].transform("max")
    df = df[df["_versao"] == ultima].drop(columns="_versao")
    df = df[(df["Tipo_Empresa"] == "Companhia") & (df["Tipo_Movimentacao"] != "Saldo Inicial")]
    df = df[df["Tipo_Ativo"].isin(["Ações", "Units"])]
    classe = _classe(base)
    if classe and (df["Caracteristica_Valor_Mobiliario"] == classe).any():
        df = df[df["Caracteristica_Valor_Mobiliario"] == classe]
    if df.empty:
        return pd.DataFrame()

    saida = pd.DataFrame(
        {
            "data": pd.to_datetime(df["Data_Movimentacao"].fillna(df["Data_Referencia"]), errors="coerce"),
            "mes_ref": pd.to_datetime(df["Data_Referencia"], errors="coerce"),
            "cargo": df["Tipo_Cargo"].str.replace(" ou Vinculado", "", regex=False),
            "tipo": df["Tipo_Movimentacao"],
            "operacao": df["Tipo_Operacao"],
            "classe": df["Caracteristica_Valor_Mobiliario"],
            "intermediario": df["Intermediario"].fillna(""),
            "quantidade": pd.to_numeric(df["Quantidade"], errors="coerce"),
            "preco": pd.to_numeric(df["Preco_Unitario"], errors="coerce"),
            "volume": pd.to_numeric(df["Volume"], errors="coerce"),
        }
    )
    cat = saida["tipo"].map(_categoria)
    saida["categoria"] = [c[0] for c in cat]
    saida["sinal"] = [c[1] for c in cat]
    saida["volume"] = saida["volume"].where(saida["volume"] > 0, saida["quantidade"] * saida["preco"])
    saida["valor_assinado"] = saida["volume"].fillna(0) * saida["sinal"]
    saida["qtd_assinada"] = saida["quantidade"].fillna(0) * np.where(saida["operacao"] == "Débito", -1, 1)
    saida.attrs["empresa"] = linha["Nome_Empresarial"].iloc[0]
    saida.attrs["cnpj"] = cnpj
    return saida.sort_values("data", ascending=False).reset_index(drop=True)


def resumo(df: pd.DataFrame, dias: int = 120, hoje: pd.Timestamp | None = None) -> dict:
    if df is None or df.empty:
        return {"disponivel": False}
    hoje = hoje or pd.Timestamp.today().normalize()
    rec = df[df["data"] >= hoje - pd.Timedelta(days=dias)]
    mercado = rec[rec["categoria"] == "Mercado"]
    por_cargo = mercado.groupby("cargo")["valor_assinado"].sum().sort_values()
    return {
        "disponivel": True,
        "janela_dias": dias,
        "n_compras": int((mercado["sinal"] > 0).sum()),
        "n_vendas": int((mercado["sinal"] < 0).sum()),
        "valor_compras": float(mercado.loc[mercado["sinal"] > 0, "volume"].sum()),
        "valor_vendas": float(mercado.loc[mercado["sinal"] < 0, "volume"].sum()),
        "saldo": float(mercado["valor_assinado"].sum()),
        "saldo_por_cargo": {k: float(v) for k, v in por_cargo.items()},
        "ultimo_mes_entregue": str(df["mes_ref"].max().date()) if df["mes_ref"].notna().any() else "",
    }
