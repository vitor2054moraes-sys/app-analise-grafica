# Análise Gráfica

**App web de análise de mercado: fluxo de capital, risco e análise gráfica com estatística honesta.**
Ações e ETFs dos EUA, B3, cripto e câmbio. Python (FastAPI) + React/TypeScript.

[![CI](https://github.com/vitor2054moraes-sys/app-analise-grafica/actions/workflows/ci.yml/badge.svg)](https://github.com/vitor2054moraes-sys/app-analise-grafica/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white)
![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)
![Testes](https://img.shields.io/badge/testes-mais%20de%20500%20sem%20internet-2E7D32)

🇺🇸 [Read in English](README.en.md)

![Gráfico com a análise gráfica ativa: topo duplo reconhecido, níveis de rompimento, alvo clássico e a proporção histórica ao lado da taxa-base](docs/imagens/grafico.png)

## A ideia
Ver para onde vai o dinheiro grande e o que costuma acontecer depois, **sem fingir que sabe mais do que os dados
mostram**. Toda probabilidade aparece ao lado da taxa-base, validada fora da amostra e corrigida para muitos testes.
Quando não há vantagem estatística, a tela diz isso.

## O que ele faz
- **Para onde vai o capital:**
  - o saldo comprador − vendedor estimado em 7 janelas, de 1 dia a 10 anos;
  - o 13F dos gestores ativos e os ETFs de cripto à vista;
  - os grandes negócios do intraday.

  Os limites desses dados (estimativa, atraso do 13F) aparecem no topo do painel.
- **Risco × retorno e medo do mercado:** Sharpe, Sortino, queda máxima, VaR/CVaR e beta, e um índice de medo com cada
  componente à mostra.
- **Gráfico completo:** de 1 minuto a mensal, com todo o histórico. A análise gráfica reconhece 15 figuras e mostra de
  onde veio cada número.
- **Setups:** backtest de 24 setups clássicos nos dois lados, com custo, cada um testado contra o acaso.
- **Mundo e inflação:** risco geopolítico no noticiário (índice GPR), IPCA, IGP-M, CPI e juro real do Brasil e dos EUA.
- **Importar da B3:** o Excel de Negociação da Área do Investidor entra de uma vez na carteira, com as vendas e o resultado
  de cada mês. O arquivo é lido no navegador e não vai para o servidor. O aplicativo não calcula imposto.
- **Mapa de relações e carteira simulada:** quais ativos da carteira andam juntos, e treino com dinheiro fictício (só no
  navegador, sem corretora).
- **Rastreador:** fórmulas numa linguagem própria (`ifr(14) < 30 e fechamento > mm(fechamento, 200)`) sobre as 500
  maiores ações, cripto ou uma carteira.
- **Liquidez, carteiras e alertas:** regiões de liquidez, livro de ofertas de cripto ao vivo, alertas de média, de
  região e de preço-alvo, também por e-mail.

O detalhe de cada tela, dos métodos e dos achados está em [docs/funcionalidades.md](docs/funcionalidades.md).

| Para onde o capital está indo e medo do mercado | Valor de mercado por setor |
|---|---|
| ![Visão geral](docs/imagens/visao-geral.png) | ![Valor de mercado](docs/imagens/valor-de-mercado.png) |
| **Setups: 0 de 48 batem o acaso em BTC (10 anos)** | **Liquidez por período (tema escuro)** |
| ![Setups](docs/imagens/setups.png) | ![Liquidez](docs/imagens/liquidez.png) |

*Capturas de uma instância de teste com conta fictícia e cotações reais de 02/12/2026.*

## Três partes defendidas a fundo
O app é grande; estas são as partes que mostram o raciocínio de ponta a ponta. O problema, a solução, o que dá errado
sem ela e o teste de cada uma estão em [docs/defesa_tecnica.md](docs/defesa_tecnica.md).

1. **Validação fora da amostra:**
   - nada olha o futuro;
   - barreira tripla contra a taxa-base;
   - walk-forward por data com purga;
   - Benjamini-Hochberg e estabilidade nas duas metades.

   Os resultados negativos estão publicados: sinais de exaustão com AUC 0,51; 2 de 75 figuras sobrevivem à correção;
   0 de 48 setups batem o acaso.
2. **Cache incremental:**
   - o Yahoo só guarda 7 dias de barras de 1 minuto, então o app acumula o histórico sem NUNCA trocá-lo pelo pedaço novo
     quando uma leitura falha;
   - trava por chave e entre processos, gravação atômica, cálculo único por chave;
   - "serve o velho e atualiza por trás" só na borda, com a idade do dado no cabeçalho.
3. **Uma linguagem de fórmulas sem `eval`:**
   - o `ast` do Python só monta a árvore, e cada nó passa por uma lista fechada;
   - os tipos são conferidos antes de avaliar, com limites de tamanho;
   - a avaliação é vetorizada e nada olha o futuro.

## Engenharia
- **Camadas com regra de dependência:**

  | Camada | Papel |
  |---|---|
  | `api/rotas.py` | HTTP fino |
  | `api/servicos.py` | casos de uso |
  | `analise/` | funções puras |
  | `dados/` | toda a entrada e saída |

  Cada painel falha sozinho: uma fonte fora do ar vira aviso naquele painel.
- **Decisões registradas:** 37 ADRs em [docs/arquitetura.md](docs/arquitetura.md).
- **Segurança:** o app tem contas de clientes e dados pessoais, então há:
  - acesso negado por padrão, com cada rota declarando o papel e um teste percorrendo todas;
  - segundo fator TOTP;
  - auditoria encadeada por HMAC;
  - direitos da LGPD;
  - gitleaks, Semgrep e Trivy.

  O detalhe está em [docs/seguranca/](docs/seguranca/).
- **Windows e Linux:**
  - o cofre de segredos é trocável (DPAPI no Windows, AES-256-GCM com chave mestra do gerenciador de segredos fora
    dele);
  - a pasta de dados é configurável;
  - a integração contínua roda os testes e o build do frontend nos dois sistemas.
- **Frontend:**
  - React 18 com TypeScript estrito e TanStack Query (uma consulta por painel);
  - abas carregadas sob demanda;
  - gráficos com paleta validada para daltonismo, tema claro e escuro e tabela acessível.

## Como rodar

**Windows:**
```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1   # venv, dependências fixadas e build do frontend
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1    # abre http://127.0.0.1:8765
```

**Linux:**
```bash
python3.12 -m pip install -r requirements.txt -r requirements-linux.txt -c requirements-travado.txt
(cd web && npm ci && npm run build)
export ANALISE_CHAVE_MESTRA="$(python -m analisegrafica chave-mestra | tail -n 1)"   # na nuvem: do gerenciador de segredos
python -m analisegrafica app
```

- **Primeiro acesso:** um código de uso único fica num arquivo da pasta de dados local, e com ele se cria a conta de
  administrador.
- **Testes:** `python -m pytest -q` roda mais de 500 testes sem internet. No `web/`, `npm run typecheck` e `npm run teste`.

## Dados e limites
- **Fontes:** Yahoo Finance (pelo `yfinance`), SEC (13F e Form 4), FINRA, FRED, Nasdaq, Deribit, Hyperliquid, OKX,
  DefiLlama e BGeometrics.
- **Uso pessoal e não comercial.** O Yahoo Finance não tem API oficial; o app faz poucos pedidos, com cache em disco. Para
  uso comercial, o caminho é um provedor licenciado atrás da mesma interface (`analisegrafica/dados/`).
- **Estimativas:** o lado comprador × vendedor é estimado pelo preço e volume das barras (BVC), e não é o livro de
  ofertas. O 13F é trimestral e sai até 45 dias depois.
- **Não é recomendação de investimento.** O app descreve dados e condições e nunca diz "compre" ou "venda".

## Sobre o projeto
Projeto pessoal, construído em sessões curtas com apoio de IA (Claude Code) como par de programação. Os requisitos e as
decisões são do autor, registrados nos ADRs. O código passou por agentes de revisão, e os achados viraram testes
([docs/auditoria_ecc_2026-11.md](docs/auditoria_ecc_2026-11.md)). O QR code do segundo fator é uma implementação
própria, conferida contra uma biblioteca de referência; o porquê e o trade-off estão em
[docs/defesa_tecnica.md](docs/defesa_tecnica.md).

## Licença
[MIT](LICENSE). O código de terceiros em `analisegrafica/dados/terceiros/` mantém a licença dele (também MIT,
`LICENSE-trader-skill`). As fontes da apresentação, Source Serif 4 e Libre Franklin, são SIL Open Font License 1.1
(`web/src/funcionalidades/apresentacao/fontes/OFL-SourceSerif4.txt` e `OFL-LibreFranklin.txt`). Os dados de mercado continuam com os termos de cada fonte (ver acima).
