"""Parâmetros da área "Cripto ao vivo" (sessão 13) — TUDO o que dá para ajustar fica aqui.

Princípio do produto: MEDE E CONTA, NÃO PREVÊ DIREÇÃO. Nada aqui é sinal de compra ou venda.
"""
from __future__ import annotations

# moedas acompanhadas (perpétuos da Hyperliquid; as liquidações reais vêm da OKX quando ela lista a moeda)
MOEDAS = ("BTC", "ETH", "SOL", "XRP", "HYPE", "NEAR", "ONDO", "AAVE", "UNI", "ZEC")

# leitura do livro
LEITURA_S = 12                 # uma foto do livro a cada 12 s (por moeda aberta)
VIGIA_MIN = 30                 # a coleta continua por 30 min depois da última vez que a moeda foi aberta
FAIXA_ALVO = 0.003             # tamanho da faixa ≈ 0,3% do preço, arredondado para um número "bonito" (1, 2, 2,5, 5 × 10^k)
ALCANCE = 0.06                 # o histograma mostra ±6% do preço (o livro da Hyperliquid cobre ~±3%: o resto é "sem leitura")

# paredes
N_PAREDES = 3                  # maiores faixas de cada lado
FIRME_JANELA_S = 300           # "firme" = presente em ≥ FIRME_FRACAO das fotos dos últimos 5 min
FIRME_FRACAO = 0.80
FIRME_MINIMO = 0.50            # "presente" = pelo menos 50% do tamanho de agora
RETIRADA_QUEDA = 0.70          # parede que cai mais de 70% entre duas fotos…
RETIRADA_MIN_USD = 250_000     # …e tinha pelo menos isto (evita alarme com faixa pequena)
# sessão 15 — com os NEGÓCIOS do canal ao vivo (WebSocket) entre as duas fotos:
NEGOCIADO_RETIRADA_MAX = 0.30  # negociado contra a parede explica ≤ 30% da queda → o resto foi cancelado: "retirada"
NEGOCIADO_CONSUMIDA_MIN = 0.90 # explica ≥ 90% → "consumida" (gasta por negócios); no meio, as duas coisas

# vácuos
VACUO_FRACAO = 0.20            # faixa com menos de 20% da mediana de liquidez do mesmo lado
VACUO_MIN_FAIXAS = 2           # pelo menos 2 faixas seguidas

# RSI de Wilder em quatro tempos
RSI_N = 14
RSI_TEMPOS = ("1w", "1d", "4h", "15m")
RSI_ZONAS = {"15m": (35, 67)}  # limiar do 15 min pedido; nos outros, 30/70
RSI_ZONA_PADRAO = (30, 70)

# frequência REAL de toque (medida no próprio ativo) — a fórmula de caminho aleatório só aparece como comparação
TOQUE_HORIZONTES_H = (1, 4, 24, 168)
TOQUE_VOL_JANELA = 24          # volatilidade recente = desvio dos retornos das últimas 24 velas de 1 h
TOQUE_VOL_FAIXA = 1.30         # "volatilidade parecida" = entre agora ÷ 1,3 e agora × 1,3
TOQUE_MIN_EFETIVO = 30         # menos que isto de casos independentes → "poucos casos"

# liquidações reais (OKX, público)
LIQ_LEITURA_S = 60
LIQ_PAGINAS_INICIAIS = 5       # na primeira leitura, até 5 páginas de 100 para trás
LIQ_JANELA_H = 24

# retenção na base local de mercado (%LOCALAPPDATA%\AnaliseGrafica\mercado\cripto_vivo.db; não é dado pessoal)
RETER_FOTOS_H = 6
RETER_EVENTOS_DIAS = 30

# sessão 18 — LIVRO NO TEMPO: o livro inteiro lido (não só as maiores faixas) guardado em médias de 5 min, por mais
# tempo, para achar faixas onde as ordens paradas PERSISTEM ("regiões do livro"). Mede onde havia ordens; não prevê.
LIVRO_TEMPO_S = 300            # um bloco = média das fotos de 5 min
RETER_LIVRO_DIAS = 30
LIVRO_PERIODOS_H = {"6h": 6, "24h": 24, "7d": 168, "30d": 720}
LIVRO_COLUNAS_MAX = 180        # colunas do mapa (tempo): blocos vizinhos se juntam quando o período é longo
LIVRO_LINHAS_MAX = 100         # linhas do mapa (preço)
DIST_PASSO = 0.003             # "típico" = mediana do dinheiro por faixa a cada 0,3% de distância do preço, por lado
DIST_VIZINHOS = 2              # …juntando os degraus vizinhos (±0,6%): uma parede que nunca sai não vira o próprio típico
FORTE_MULT = 2.0               # faixa "forte" num bloco = pelo menos 2× o típico àquela distância do preço
PERSISTE_MIN = 0.5             # região do livro = forte em pelo menos metade dos blocos em que foi lida…
MEDIDO_MIN = 12                # …e lida em pelo menos 12 blocos (1 hora)
MAX_REGIOES_LIVRO = 8
