# Análise Gráfica

**App web local de análise de mercado: fluxo de capital, risco e análise gráfica com estatística honesta.**
Ações e ETFs dos EUA, B3, cripto e câmbio. Python (FastAPI) + React/TypeScript.

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white)
![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)
![Testes](https://img.shields.io/badge/testes-444%20sem%20internet-2E7D32)

> **English summary.** A local-first web app for market analysis covering US stocks and ETFs, Brazil's B3, crypto and
> FX. It estimates where large capital is flowing, measures risk/return and market fear per asset, detects chart
> patterns and backtests 24 classic trading setups. Every probability is shown next to its base rate, validated
> out-of-sample and corrected for multiple comparisons. When there is no statistical edge, the UI says so instead of
> inventing a number.
>
> Stack: Python 3.12, FastAPI, pandas, scikit-learn, hmmlearn, React 18, TypeScript, Vite, TanStack Query and
> TradingView Lightweight Charts. Size: ~24k lines of Python, ~12k of TypeScript, 444 offline tests and 37 architecture
> decision records. Security: deny-by-default roles, TOTP 2FA, an HMAC-chained audit log and LGPD (Brazil's GDPR) rights.

---

![Gráfico com a análise gráfica ativa: topo duplo reconhecido, níveis de rompimento, alvo clássico e a proporção histórica ao lado da taxa-base](docs/imagens/grafico.png)

## O que ele faz

- **Para onde vai o capital:** mostra o saldo comprador − vendedor em 7 janelas, de 1 dia a 10 anos. Usa a estimativa
  BVC, o 13F dos gestores ativos e os ETFs de cripto à vista. Também marca os grandes negócios do intraday, com
  horário, duração e tipo de operação.
- **Risco × retorno e medo do mercado:** traz Sharpe, Sortino, queda máxima, VaR/CVaR e beta. O índice de medo de 0 a
  100 deixa cada componente à mostra.
- **Gráfico completo:** velas de 1 minuto a mensal, com todo o histórico. Inclui comparação entre ativos, perfil de
  volume, replay, desenhos e escalas log/%. A análise gráfica reconhece 15 figuras e mostra os casos históricos de
  onde veio cada número.
- **Setups e laboratório:** backtest de 24 setups clássicos nos dois lados, com custo. Cada um é testado contra o
  acaso, com correção para os 48 testes.
  - O laboratório aceita regras em linguagem própria, como `ifr(2) < 10` ou `mme(9) cruza_acima mme(21)`.
  - Essa linguagem é validada pelo `ast` numa lista fechada: nada do texto é executado.
- **Rastreador:** acha quem passa numa condição agora, nas 500 maiores ações, em cripto ou numa carteira, e diz o que
  aconteceu depois das vezes em que a condição começou.
- **Liquidez:** regiões onde o preço mais negociou, topos e fundos iguais e a possibilidade de short squeeze. Em cripto,
  o livro de ofertas ao vivo pela Hyperliquid, num canal WebSocket.
- **Carteiras, alertas e relatórios:** alertas de média, de região e de preço-alvo, também por e-mail. O relatório de
  condições é agendado. As posições ficam só no navegador.

O detalhe de cada tela, dos métodos e dos achados está em [docs/funcionalidades.md](docs/funcionalidades.md).

| Para onde o capital está indo e medo do mercado | Valor de mercado por setor |
|---|---|
| ![Visão geral](docs/imagens/visao-geral.png) | ![Valor de mercado](docs/imagens/valor-de-mercado.png) |
| **Setups: 0 de 48 batem o acaso em BTC (10 anos)** | **Liquidez por período (tema escuro)** |
| ![Setups](docs/imagens/setups.png) | ![Liquidez](docs/imagens/liquidez.png) |

*Capturas de uma instância de teste com conta fictícia e cotações reais de 02/12/2026.*

## Destaques técnicos

### Estatística que não engana
- **Nada olha o futuro.** Cada sinal é datado no dia em que seria conhecido: pivôs confirmados, `shift(1)` e
  percentis móveis. Testes próprios garantem isso, como `test_zigzag_nao_olha_o_futuro`.
- **Nenhuma probabilidade aparece sozinha.** Ela vem ao lado da taxa-base e passa por:
  - validação walk-forward fora da amostra, com purga;
  - barreira tripla;
  - correção de Benjamini-Hochberg;
  - estabilidade nas duas metades do histórico.
- **Os resultados negativos estão publicados:**
  - os sinais clássicos de exaustão ficaram em AUC 0,51 (a moeda dá 0,50);
  - das 75 combinações de figuras gráficas, só 2 sobreviveram à correção;
  - nenhum dos 48 testes de setups em NVDA e BTC bateu o acaso.

  Nesses casos, a interface diz "sem vantagem estatística".
- **Dado ruim é tratado, não escondido.** As barras de 1 minuto do Yahoo chegam a somar 11× o volume oficial do dia.
  Elas são reconciliadas com esse volume, que funciona como juiz.

### Arquitetura
- **Camadas com regra de dependência explícita:**

  | Camada | Papel |
  |---|---|
  | `api/rotas.py` | HTTP fino |
  | `api/servicos.py` | casos de uso |
  | `analise/` | funções puras |
  | `dados/` | toda a entrada e saída |

- **Falha isolada:** cada painel tem rota e consulta próprias. Fonte fora do ar vira aviso naquele painel e não derruba
  a tela.
- **Cache em disco:**
  - trava por chave e séries incrementais que nunca perdem histórico;
  - "serve o velho e atualiza por trás" só na borda, com orçamento de recálculos em segundo plano;
  - pré-aquecimento e gzip.
- **Decisões registradas:** 37 ADRs curtos em [docs/arquitetura.md](docs/arquitetura.md), com contexto, decisão e
  consequência.

### Segurança e privacidade (ISO 27001/27002 e LGPD)
- **Acesso:**
  - negado por padrão: cada rota declara o papel exigido, e um teste percorre todas as rotas comparando com a tabela de
    política;
  - senhas com scrypt nos parâmetros da OWASP, bloqueio por tentativas e sessão HttpOnly/SameSite=Strict.
- **Proteções da API:** cabeçalho anti-CSRF, CSP, `TrustedHost` contra DNS rebinding e proteção contra caminhos UNC.
- **Segundo fator TOTP:** o QR code sai de uma implementação própria da ISO/IEC 18004, com Reed-Solomon, as 8 máscaras
  com penalidade e o BCH. Ela foi conferida módulo a módulo contra uma biblioteca de referência em 560 combinações.
- **Auditoria:** registro encadeado por HMAC, com a chave protegida pelo DPAPI do Windows. Os dados locais ficam fora de
  pastas sincronizadas.
- **LGPD:** ver, exportar, corrigir e excluir os próprios dados.
- **Código:** varredura com gitleaks, Semgrep e Trivy; dependências fixadas e só em versões com 2+ semanas de
  publicação; guarda de privacidade em todo commit e push ([.githooks/](.githooks/)).
- Mais detalhes em [docs/seguranca/](docs/seguranca/) e em
  [docs/verificacao_ataques_comuns.md](docs/verificacao_ataques_comuns.md).

### Dados
- Yahoo Finance, SEC (13F e Form 4), FINRA, FRED, Nasdaq, Deribit, Hyperliquid (WebSocket), OKX, DefiLlama e
  BGeometrics.
- A B3, a cripto e o câmbio entram pelo mesmo modelo de domínio (`ativos.Ativo`). Ele define fuso, fechamento, moeda e
  referência; o que só existe nos EUA (13F, FINRA, opções) vira aviso nos outros mercados.

### Frontend
- React 18 com TypeScript estrito e TanStack Query: uma consulta por painel, com `AbortSignal`. As abas são carregadas
  sob demanda (`React.lazy`), cada uma com sua `ErrorBoundary`.
- Os gráficos seguem regras de dataviz:
  - sem eixo duplo;
  - paleta validada para daltonismo;
  - tema claro e escuro com tokens próprios;
  - tabela acessível para todo gráfico;
  - contraste de texto de pelo menos 4,5:1.

## Como rodar

Requisitos: **Windows 10/11** (o cofre de chaves usa o DPAPI), Python 3.12 e Node.js 18+.

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1   # venv, dependências fixadas e build do frontend
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1    # abre http://127.0.0.1:8765
```

- **Primeiro acesso:** o app cria um código de uso único em `%LOCALAPPDATA%\AnaliseGrafica\primeiro-acesso.txt`, só
  legível neste computador. Com ele você cria a conta de administrador.
- **Dados da SEC (13F):** são opcionais e exigem identificação. Grave o valor em *Configurações e segurança*: ele fica
  só no `.env` local.

```powershell
$py = "$env:USERPROFILE\.venvs\analise-grafica\Scripts\python.exe"
& $py -m pytest -q                      # 444 testes, sem internet
cd web; npm run typecheck; npm run teste
& $py -m analisegrafica varredura       # gitleaks + Semgrep + Trivy (se instalados)
```

## Estrutura

```
analisegrafica/
├── api/          FastAPI: app (montagem e proteções), rotas (HTTP fino), servicos* (casos de uso)
├── analise/      funções puras: fluxo, capital, risco, medo, padroes, backtest, rastreador, regioes_liquidez...
├── dados/        adaptadores de E/S: Yahoo, SEC, FINRA, FRED, Hyperliquid, OKX... (terceiros/ = código MIT, sem edição)
├── acesso/       contas, sessões, TOTP, QR code, política de acesso, auditoria, cofre (DPAPI), LGPD
└── relatorio/    relatório HTML e tema dos gráficos
web/src/          React + TypeScript: api/ (contrato e cliente), componentes/, funcionalidades/, estilo/
tests/            444 testes sem internet (inclui "nada olha o futuro" e ataques comuns)
docs/             arquitetura e ADRs, funcionalidades, segurança (ISO 27001 e LGPD)
```

## Sobre o projeto

Projeto pessoal, construído em sessões curtas com apoio de IA (Claude Code) como par de programação. Os requisitos, as
decisões e o que foi aprendido em cada etapa estão nos ADRs.

**Não é recomendação de investimento.** O app descreve dados e condições e nunca diz "compre" ou "venda". O lado
comprador/vendedor é estimado a partir de barras de preço e volume.

Bibliotecas de código aberto usadas: [docs/funcionalidades.md](docs/funcionalidades.md#repositórios-de-código-aberto-usados).
