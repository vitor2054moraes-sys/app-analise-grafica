"""Liquidações REAIS de perpétuos na OKX — público, sem chave (testado em 24/11/2026).

`GET /api/v5/public/liquidation-orders?instType=SWAP&instFamily=BTC-USDT&state=filled` devolve as últimas 100
(páginas mais antigas com `after`). No BTC, 100 liquidações cobrem só uns 20 minutos: o app lê a cada minuto e
ACUMULA na base local. `sz` vem em CONTRATOS — o tamanho do contrato (`ctVal`) vem de `/public/instruments`.
`posSide` = lado da posição liquidada (long = comprado; liquidar um long é uma VENDA forçada).
É uma corretora só: o total do mercado é maior.
"""
from __future__ import annotations


from .. import cache
from . import http

URL = "https://www.okx.com/api/v5/public"
UA = {"User-Agent": "analise-grafica/0.9 (dados publicos)"}


def _get(caminho: str, params: dict) -> list:
    r = http.get(f"{URL}/{caminho}", params=params, headers=UA, timeout=15)
    r.raise_for_status()
    d = r.json()
    if str(d.get("code")) != "0":
        raise RuntimeError(f"OKX: {d.get('msg') or d.get('code')}")
    return d.get("data") or []


def tamanho_contrato(moeda: str) -> float | None:
    """Moedas por contrato do perpétuo MOEDA-USDT (cache de 24 h); None se a OKX não lista a moeda."""
    def baixar():
        dados = _get("instruments", {"instType": "SWAP", "instFamily": f"{moeda}-USDT"})
        return {"ct": float(dados[0]["ctVal"])} if dados else {"ct": None}
    return cache.memo(f"okx_ctval_{moeda}", 24, baixar)["ct"]


def recentes(moeda: str, paginas: int = 1, antes_ms: int | None = None) -> list[dict]:
    """Liquidações executadas, da mais nova para a mais velha: {ts (ms), lado ('long'|'short'), preco, moedas, usd}."""
    ct = tamanho_contrato(moeda)
    if not ct:
        return []
    out, after = [], antes_ms
    for _ in range(max(1, paginas)):
        params = {"instType": "SWAP", "instFamily": f"{moeda}-USDT", "state": "filled", "limit": "100"}
        if after:
            params["after"] = str(after)
        dados = _get("liquidation-orders", params)
        det = (dados[0].get("details") if dados else None) or []
        for x in det:
            try:
                preco, moedas = float(x["bkPx"]), float(x["sz"]) * ct
                out.append({"ts": int(x["ts"]), "lado": x.get("posSide") or ("long" if x.get("side") == "sell" else "short"),
                            "preco": preco, "moedas": moedas, "usd": preco * moedas})
            except (KeyError, TypeError, ValueError):
                continue
        if len(det) < 100:
            break
        after = int(det[-1]["ts"])
    return out
