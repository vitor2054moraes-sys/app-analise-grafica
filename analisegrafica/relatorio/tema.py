"""Paleta e tokens visuais (skill `dataviz`, paleta de referência validada).

Validação feita na sessão 1 com scripts/validate_palette.py da skill:
  - azul/vermelho/aqua (3 cores, todos os pares): PASSA claro e escuro
    (CVD 6,5–6,9 na faixa de alerta -> usamos codificação secundária:
    forma do marcador + legenda + tabela).
  - 4 cores com violeta: FALHA -> não usamos violeta; o 4º estado vira cinza.
Regras seguidas: compra x venda = polaridade (azul x vermelho, nunca
verde/vermelho de status); nenhuma figura com dois eixos y; texto sempre na
tinta de texto, nunca na cor da série; tabela para todo gráfico.
"""

CLARO = {
    "surface": "#fcfcfb",
    "page": "#f9f9f7",
    "ink": "#0b0b0b",
    "ink2": "#52514e",
    "muted": "#898781",
    "grid": "#e1e0d9",
    "axis": "#c3c2b7",
    "compra": "#2a78d6",   # polo frio do divergente (azul)
    "venda": "#e34948",    # polo quente do divergente (vermelho)
    "s1": "#2a78d6",
    "s2": "#eb6834",
    "s3": "#1baf7a",
    "critical": "#d03b3b",
    "warning": "#fab219",
    "good": "#0ca30c",
}

ESCURO = {
    "surface": "#1a1a19",
    "page": "#0d0d0d",
    "ink": "#f0efec",
    "ink2": "#c3c2b7",
    "muted": "#898781",
    "grid": "#2c2c2a",
    "axis": "#383835",
    "compra": "#3987e5",
    "venda": "#e66767",
    "s1": "#3987e5",
    "s2": "#d95926",
    "s3": "#199e70",
    "critical": "#d03b3b",
    "warning": "#fab219",
    "good": "#0ca30c",
}

# mapa claro -> escuro aplicado ao JSON das figuras (uma passada só)
MAPA_ESCURO = {CLARO[k].lower(): ESCURO[k].lower() for k in CLARO if CLARO[k].lower() != ESCURO[k].lower()}

FONTE = 'system-ui, -apple-system, "Segoe UI", sans-serif'

# forma do marcador = tipo de operação (codificação secundária à cor)
SIMBOLO_TIPO = {
    "Agressão compradora": "triangle-up",
    "Agressão vendedora": "triangle-down",
    "Absorção compradora (demanda segurando queda)": "diamond",
    "Absorção vendedora (oferta segurando alta)": "diamond",
    "Absorção (lado indefinido)": "diamond",
    "Leilão de abertura": "square",
    "Leilão de fechamento": "square",
    "Bloco confirmado (negócio direto / cruzamento)": "star",
    "Bloco neutro / cruzamento": "circle",
}

SIMBOLO_SINAL = {
    "Divergência preço × fluxo": "diamond",
    "Absorção (esforço sem resultado)": "square",
    "Clímax de volume": "star",
    "Movimento sem fluxo": "x",
    "VPIN alto (fluxo informado)": "circle-open",
}
