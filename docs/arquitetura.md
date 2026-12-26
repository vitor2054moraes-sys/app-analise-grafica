# Arquitetura — Análise Gráfica (app)

Escrito para: quem for manter ou estender o código (inclusive o Claude nas próximas sessões).

## Visão em camadas

```mermaid
flowchart LR
  subgraph web["web/ — React + TypeScript (Vite)"]
    UI[funcionalidades/*<br/>capital · risco · medo · eventos · gráfico · radar · bilhetes]
    CLI[api/cliente.ts<br/>TanStack Query: 1 consulta por painel]
    UI --> CLI
  end
  subgraph api["analisegrafica/api — FastAPI"]
    R[rotas.py<br/>valida entrada, delega]
    S[servicos.py<br/>casos de uso, cache em memória<br/>com trava por chave, JSON seguro]
    R --> S
  end
  subgraph motor["analisegrafica — motor (Python puro)"]
    A[analise/*<br/>funções puras: fluxo, capital, risco,<br/>medo, padroes, exaustao, regimes...]
    D[dados/*<br/>adaptadores de I/O: Yahoo, SEC 13F,<br/>FINRA, Fed, BLS, Nasdaq, F&G, Deribit]
    C[(cache local<br/>%LOCALAPPDATA%/AnaliseGrafica/cache<br/>pickle com validade)]
    D --> C
  end
  CLI -- "HTTP /api/*" --> R
  S --> A
  S --> D
```

Regras de dependência (de fora para dentro, nunca o contrário):

| Camada | Pode importar | Não pode |
|---|---|---|
| `web/` | só a API HTTP | nada de Python |
| `api/rotas.py` | `servicos` | `dados`, `analise` direto |
| `api/servicos.py` | `dados`, `analise`, `ativos` | FastAPI/HTTP |
| `analise/*` | numpy/pandas/scipy, outros `analise` | rede, disco (exceto `cache` para calibrações) |
| `dados/*` | rede, `cache`, `dados/terceiros` | `analise`, `api` |

`dados/terceiros/` guarda código de terceiros copiado sem edição (trader-skill, MIT) — atualizar = copiar de novo.

## Princípios que a arquitetura protege

1. **Falha isolada por painel.** Cada painel tem sua rota e sua consulta; uma fonte fora do ar vira
   erro *naquele* painel (frontend `Estado`) ou aviso dentro da resposta — nunca derruba a tela.
   É o mesmo `_etapa` do pipeline original, aplicado ao app.
2. **Nada olha o futuro.** Padrões gráficos usam pivôs confirmados na barra em que ficaram
   conhecidos; percentis do medo são móveis no passado. Testes: `test_zigzag_nao_olha_o_futuro`,
   `test_deteccao_usa_so_o_passado`, `test_percentil_movel_nao_olha_o_futuro`.
3. **Probabilidade só contra a taxa-base.** A análise gráfica nunca mostra "x% sobe" sozinho:
   mostra ao lado da taxa-base e diz "sem vantagem estatística" quando não há.
4. **Unidades num lugar só.** Volume de cripto no Yahoo já é em US$ (`capital.financeiro_por_barra`).
5. **Segredos só no `.env`.** `SEC_USER_AGENT` é lido por `ambiente.py` e enviado só a `*.sec.gov`.

## Decisões (ADR curtos)

### ADR-01 — App web local: FastAPI + React, não Streamlit nem desktop (15/11/2026)
- **Contexto:** o motor já era Python; o usuário quer um "app" e escolheu web local.
- **Decisão:** API FastAPI fina sobre o pacote `analisegrafica` + SPA React/TypeScript servida pelo
  próprio FastAPI (`python -m analisegrafica app`).
- **Consequências:** o mesmo backend serve desktop (Tauri/Electron) ou celular depois, sem
  reescrever o motor. Custa um build de frontend (`npm run build`).

### ADR-02 — Gráfico com TradingView Lightweight Charts 5.2 (15/11/2026)
- **Contexto:** o usuário pediu o gráfico "do TradingView" numa aba separada e citou um repositório
  "rea" que não existe; escolheu Lightweight Charts.
- **Decisão:** `lightweight-charts@5.2.0` (5.3.0 tinha 5 dias de publicada). Licença Apache-2.0
  exige o selo do TradingView, que fica ligado (`attributionLogo: true`).
- **Consequências:** dá para desenhar a análise gráfica (linhas, pontos numerados, níveis) por
  cima das velas — o widget oficial em iframe não permitiria.

### ADR-03 — Probabilidade dos padrões por barreira tripla contra a taxa-base (15/11/2026)
- **Contexto:** o usuário quer "em uma cunha ascendente há x% de subir e y% de descer".
- **Decisão:** medir no histórico (25 ações × 10 anos, ou 12 criptos) se o preço andou primeiro
  +2 ATR ou −2 ATR em até 20 barras após a figura, comparar com a mesma medida em barras comuns,
  teste binomial + estabilidade nas duas metades. Números de livros não são usados.
- **Consequências:** na primeira medição (15/11/2026) a maioria das figuras **não** tem vantagem
  sobre a taxa-base — o app diz isso. Calibração fica em cache por 7 dias.

### ADR-04 — 13F de gestores ATIVOS, em instantâneos (15/11/2026)
- **Contexto:** "onde o capital institucional está indo em 10a/5a/1a/6m". Agregar *todos* os 13F
  exigiria ~3 GB de dados por 10 anos.
- **Decisão:** reaproveitar o leitor 13F do trader-skill e a lista de 23 gestores conhecidos;
  baixar só os trimestres atual, −6m, −1a, −5a, −10a, numa thread em segundo plano, com cache
  permanente. Ações ajustadas por desdobramento (Yahoo) só nos candidatos do ranking.
- **Consequências:** ~115 carteiras (minutos na primeira vez). Gigantes passivos (Vanguard,
  BlackRock) ficam de fora de propósito: refletem fluxo de índice, não decisão.

### ADR-05 — Cripto entra no escopo; capital institucional = ETFs à vista (15/11/2026)
- **Contexto:** a decisão de 12/11 era "só EUA"; o usuário agora quer cripto.
- **Decisão:** cripto via Yahoo (`BTC-USD`…); medo com Fear & Greed (alternative.me) e DVOL
  (Deribit); fluxo institucional pelos ETFs à vista (IBIT, FBTC… / ETHA, FETH…).
- **Consequências:** não existe 13F por moeda; ETFs só existem desde 2024, então 5a/10a aparecem
  como incompletos. B3 continua inativa.

### ADR-06 — Agenda da análise gráfica: relógio no app + tarefa opcional do Windows (15/11/2026)
- **Contexto:** o usuário quer agendar a análise gráfica diária, semanal ou mensal "conforme o desejo".
- **Decisão:** regras de calendário puras em `agenda.py` (testáveis), persistência em JSON com troca
  atômica, trava em arquivo (`agenda/.executando`) e execução única de recuperação. Dois disparadores
  chamam o MESMO `executar_pendentes`: a thread do app (a cada minuto) e, se o usuário ligar, uma
  única tarefa do Windows a cada 30 min (`pythonw`, sem janela, sem admin).
- **Consequências:** nada é agendado sem o usuário criar; a tarefa do Windows some com "Desligar".

### ADR-07 — Verificador de sites com as 8 ferramentas indicadas pelo usuário (15/11/2026)
- **Decisão:** um adaptador por ferramenta, rodando em paralelo e isolado; só automáticos que não são
  "informativo" entram no veredito. URLScan só em modo BUSCA (enviar varredura a tornaria pública).
  SSL Labs pela API v3 (a v4 exige e-mail). Security Headers calculado localmente (a API exige chave).
  VirusTotal/Safe Browsing com chave opcional no `.env`. Scamadviser/Trustpilot/Reclame Aqui = links.
- **Proteções:** recusa IP privado/loopback/link-local antes E depois do DNS (não vira sonda da rede).
- **O próprio app** passou a cumprir os critérios: CSP, nosniff, X-Frame-Options, Referrer-Policy,
  Permissions-Policy (nota A+ em http local), Host confiável (DNS rebinding) e anti-CSRF por cabeçalho
  `X-Analise-App` em toda rota que altera algo.

### ADR-08 — Privacidade no git (15/11/2026)
- **Decisão:** guarda `.githooks/privacidade.py` em `pre-commit` e `commit-msg`; ela descobre NA HORA
  os dados privados (e-mail do git global, valores do `.env`, `.git/info/termos-privados`) sem
  nunca escrevê-los no repositório. Identidade local `Dev <dev@analise-grafica.invalid>`.
- **Consequências:** `tests/test_privacidade.py` também varre tudo o que está versionado.
- **Reforço (16/11/2026):** o `pre-commit` confere também o e-mail de autor/committer, e o hook
  `pre-push` confere cada commit que seria enviado (autor, mensagem e arquivos).

### ADR-09 — Setups: catálogo de regras públicas + backtest honesto (16/11/2026)
- **Contexto:** o usuário pediu backtest de setups (setups, métricas, Laboratório, anatomia
  do ativo) para EUA + cripto, sem empresas da B3. As regras dos setups do manual do Stormer não são
  públicas: usamos as regras PUBLICADAS de cada autor (Larry Williams, Connors, Wilder, Donchian…).
- **Decisão:** linguagem de regras em texto com gramática fechada (`analise/regras.py`, sem `eval`),
  usada pelo catálogo (24 setups) E pelo Laboratório. Venda = compra no preço espelhado (indicadores
  simétricos, testado). Execução barra a barra com sinal no fechamento, stop/alvo com gap, pessimista
  quando stop e alvo cabem no mesmo candle; gap além do stop cancela a entrada; só candles fechados.
- **Honestidade:** cada operação contra a taxa-base (mesmo tempo, mesma direção); BH nos 48 testes;
  "vantagem" só com q < 0,10 + mesmo sinal nas duas metades + ganho por operação E acumulado após
  custos. Laboratório = teste único, sem correção, com aviso. Sem otimização de parâmetros (convite ao
  sobreajuste) — se vier, só com validação fora da amostra.
- **Consequências:** em NVDA e BTC (10 anos), nenhum dos 48 testes tem vantagem — e a tela diz isso.

### ADR-10 — Configuração local pelo app, nunca devolvida (16/11/2026)
- **Decisão:** `PUT /api/config` grava SEC_USER_AGENT e chaves opcionais no `.env` (troca atômica,
  preserva o resto). `GET` devolve só sim/não. O usuário digita; o Claude não escreve dados privados.

### ADR-11 — Execução local: atalho, sem janela, uma instância (16/11/2026)
- **Decisão:** atalho (Área de Trabalho + Menu Iniciar) chama `pythonw -m analisegrafica app`; sem console o log
  vai para `%LOCALAPPDATA%\AnaliseGrafica\logs\servidor.log` (rotação 1 MB × 3, desde 17/11/2026); com o app já no ar o comando só abre o navegador. Nada disso vai ao git
  (o atalho fica no Windows; o script `criar_atalho.ps1` não tem caminho pessoal).

### ADR-12 — Contas de administrador e cliente, negado por padrão (16/11/2026)
- **Contexto:** o usuário pediu separação de clientes e administrador conforme ISO 27001/27002 e LGPD,
  com os Bilhetes só para ele, e uma área de login segura.
- **Decisão:** autorização num ÚNICO middleware (`api/app.py`) lendo `acesso/politica.py`; rotas não
  repetem regra. Sessão no servidor (SQLite local), token aleatório só como hash, cookie HttpOnly +
  SameSite=Strict, CSRF por cabeçalho em toda escrita. scrypt (stdlib, sem dependência nova), TOTP
  próprio (RFC 6238, testado com os vetores da RFC). Primeiro admin por código local de uso único
  passado no fragmento da URL (não vai ao servidor nem a logs). Contas de cliente só pelo admin.
- **Consequências:** o app continua local (127.0.0.1); expor na rede exige HTTPS (o cookie já sai
  `Secure` sob https). Mapa completo: `docs/seguranca/controles-iso27001.md` e `lgpd.md`.

### ADR-13 — Segurança do código com gitleaks, Semgrep e Trivy (16/11/2026)
- **Decisão:** ferramentas fora do projeto, versões FIXAS com SHA-256 no código (`analisegrafica/varredura.py`),
  escolhendo releases com semanas de uso (cadeia de suprimentos). Semgrep com métricas desligadas.
- **Achados corrigidos na 1ª rodada:** Starlette 0.46.2 (3 CVEs altas — UNC no StaticFiles e Host
  header) → FastAPI 0.162/Starlette 1.8; DOMPurify 3.2.3 (23 CVEs) → 3.4.17. Na revisão manual, a rota
  do frontend também abria caminho UNC antes de validar (vazamento de hash NTLM) — corrigido e testado.

### ADR-14 — Valor de mercado por setor (16/11/2026)
- **Decisão:** lista/setor/valor do screener da Nasdaq (1 chamada) + fechamentos do Yahoo em lote;
  uma linha por empresa; valor no início ≈ valor de hoje ÷ (1 + variação) — aproximação dita na tela.
  Verde/vermelho a pedido do usuário, validados para daltonismo e sempre com ▲/▼ e sinal.

### ADR-15 — Correções de 17/11/2026 (revisão de falhas 1 a 9)
- **Dados fora da nuvem:** contas, `.env`, chave da auditoria, backups e logs em `%LOCALAPPDATA%\AnaliseGrafica` (`locais.py`);
  migração com cópia conferida no lançador, com o app parado.
- **Sem CDN:** Swagger/ReDoc desligados; `/openapi.json` só para o admin; nenhuma rota sem CSP.
- **Auditoria assinada:** HMAC-SHA256 com chave cifrada pelo DPAPI (`acesso/cofre.py`, ctypes, sem dependência).
  Limite: um programa rodando como o usuário pode pedir a chave; por isso a âncora aparece na tela.
- **Backup:** automático 24 h + botão + `contas restaurar`; 14 cópias.
- **Inatividade real:** consultas automáticas mandam `X-Analise-Fundo` e não renovam a sessão.
- **Duas camadas de autorização:** middleware por caminho + `papel(...)` em cada rota, comparados por teste.
- **2º fator cifrado (DPAPI)** e **limite de tentativas** por endereço+e-mail e por endereço, no banco.

### ADR-16 — Gráfico "nível TradingView", RSI, liquidez e pós-evento (18–19/11/2026)
- **Recursos pagos do TradingView feitos do nosso jeito, a partir da documentação pública** (nunca do
  código deles): replay de barras, perfil de volume da faixa visível, comparação + gráfico de spread,
  exportar CSV, Heikin Ashi; mais inverter, log/%/base 100 e desenhos. Primitivas próprias
  (`grafico/primitivas.ts`) em vez de pacotes de plugin: zero dependência nova.
- **Clique do gráfico lido do DOM**, não do `subscribeClick`: a biblioteca descarta o 2º clique dado em
  menos de 0,5 s a mais de 5 px do 1º — justamente o 2º ponto de uma linha (achado no teste com cliques reais).
- **Comparação pelos RETORNOS** (`analise/comparacao.py`): dois preços que sobem juntos no período podem não
  ter relação nenhuma. Alinhamento no relógio do gráfico (intraday: fechamento de 5 min que termina dentro
  da barra; nunca preço velho fora do pregão). Com comparação, a escala fica em % ou base 100 (um eixo só).
- **RSI idêntico ao `ta.rsi`** (confere com a planilha da StockCharts); divergências só com pivôs
  confirmados; estudo com o mesmo critério dos setups (taxa-base, BH, metades, custo).
- **Liquidez honesta:** spread de Abdi-Ranaldo com IC — abaixo do ruído vira "abaixo de X%" (em NVDA/BTC o
  spread real é menor do que dados diários medem). Mapa de liquidez = volume negociado por preço × tempo
  (todos os ativos) + livro de ofertas de cripto (Coinbase → Kraken → Binance, públicas). Nível 2 de ações
  dos EUA é pago: dito na tela, não simulado.
- **Pós-evento:** estudo de evento com mercado + setor ortogonal (as partes somam), parâmetros só do
  passado; FRED (CSV sem chave) para a meta do Fed e o CPI; calendários caem para a última lista boa
  quando a fonte recusa (BLS respondendo 403). Lateral só aparece se houve evento em 30 dias.

### ADR-17 — Navegação, carteira, gráfico completo, squeeze e SOPR (19/11/2026)
- **Navegação:** abas principais só de análise + Carteira; Valor de mercado, configurações, conta, bilhetes, agenda,
  administração, tema e sair num **menu lateral** (pedido do usuário). No topo, **tipos de ativo** (Ações, Criptos,
  REITs, ETFs, Renda fixa) em vez de atalhos fixos: mostram os maiores do tipo e **filtram a busca** (`dados/catalogo.py`;
  REIT pela indústria da Nasdaq; renda fixa = ETFs de títulos; B3 e bolsas estrangeiras fora).
- **Carteira** no banco de contas (`acesso/carteira.py`): dado pessoal mínimo (só o código do ativo), `ON DELETE CASCADE`,
  na exportação LGPD e no aviso de privacidade (nova versão → nova ciência).
- **Gráfico completo:** o tempo gráfico (1 min…mensal) é separado da janela visível; o servidor manda TODO o histórico
  daquele tempo gráfico (`precos.historico_grafico`) e o usuário rola até o começo. "Tudo" usa barras finas + agregação
  do Lightweight Charts 5.1. A comparação mostra a linha no histórico inteiro e calcula as estatísticas na janela.
- **Squeeze:** índice de CONDIÇÕES (0–100) com limiares fixos e componentes à mostra — não probabilidade, porque não há
  histórico público grátis de posição vendida diária, aluguel e liquidações para calibrar. Cripto pelos perpétuos da Binance.
- **SOPR:** "modelos já criados" = a série já calculada pela BGeometrics (calcular exigiria um nó completo do Bitcoin).
  Plano grátis (15 pedidos/dia, ~4 anos): cache de 12 h e histórico acumulado no cache.

### ADR-18 — Arquitetura de informação por área e várias carteiras (19/11/2026)
- **Problema:** com o menu da sessão 09, as abas principais misturavam análise de UM ativo (Gráfico, RSI…) com coisas
  do mercado inteiro (Radar, SOPR) e com a Carteira; e o Valor de mercado ficou num menu de configurações, onde não
  pertence (é análise, não ajuste). Resultado: o cabeçalho do ativo aparecia em telas que não são de ativo e o usuário
  não sabia onde o Valor de mercado "morava".
- **Decisão:** navegar pelo **objeto que se olha**. Barra lateral FIXA (gaveta abaixo de 1100 px) com três áreas de
  análise — **Ativo** (mostra o ticker aberto), **Mercado**, **Carteiras** (mostra quantas) —, o grupo **Administração**
  só para o admin (Agenda, Bilhetes, Administração) e, no pé, o que é da pessoa e do sistema: Configurações e segurança,
  tema, Conta e detalhes (avatar), Sair. As **abas horizontais são sempre as vistas da área escolhida**:
  Ativo = Visão geral · Gráfico · RSI · Liquidez · Setups; Mercado = **Valor de mercado** (aba inicial) · Radar de
  capital · Cripto on-chain (SOPR); Carteiras = uma aba por carteira + "+ Nova carteira".
- **Valor de mercado** vira a porta de entrada da área Mercado: é a visão "do alto" do mercado (quem ganhou/perdeu
  valor por setor), e o Radar e o SOPR são aprofundamentos do mesmo nível. O **SOPR** saiu da área Ativo porque mede a
  blockchain do Bitcoin (termômetro do cripto), não o ativo aberto.
- Cabeçalho do ativo e caixa de eventos só na área Ativo; nas outras, um título de área com uma frase do que ela é.
  A busca e os tipos de ativo ficam no topo de todas as telas: escolher um ativo leva à área Ativo **na última aba
  usada** (cada área lembra a sua). URL: `aba=` (página), `cart=` (carteira aberta); `aba=carteira` antigo ainda abre.
- **Várias carteiras:** tabelas `carteiras` (nome único por usuário, sem diferenciar maiúsculas) e `carteira_itens`
  (`ON DELETE CASCADE` nas duas). Limites: 20 carteiras × 60 ativos. A carteira única da sessão 09 é migrada uma vez,
  dentro de transação, para "Minha carteira" (`banco._migrar_carteira_unica`). Carteira de outro usuário responde
  404 (não revela que existe). O nome é texto livre → entra no aviso de privacidade (versão `2026-11-19.2`, nova
  ciência) e na exportação LGPD. A ☆ do cabeçalho virou um menu com uma caixa por carteira + "Nova carteira com X".

### ADR-19 — Valor de mercado por tipo de ativo (20/11/2026)
- **Decisão:** o Valor de mercado ganha cinco tipos — Ações (500 maiores, por setor, **sem REITs**), REITs (60 maiores,
  por **subtipo do Yahoo**: galpões, torres/data centers, saúde…), Criptos, ETFs e Renda fixa (20 maiores de cada, por
  **categoria** fixa em `catalogo.GRUPO_*`). O cálculo é o mesmo (`analise/valor_mercado.por_setor`): só muda a lista e
  o que é o "grupo". No topo, um cartão por tipo com a variação do período, que também escolhe o mapa.
- **Tamanho:** ações e REITs pelo valor de mercado da Nasdaq; criptos pelo valor de mercado do Yahoo (preço × moedas em
  circulação, sem stablecoins); ETFs e renda fixa pelo **patrimônio** (`precos.tamanho`, cache 24 h). Fundos guardam
  ações e títulos já contados nos outros tipos → a tela diz para comparar variações, nunca somar tipos.
- **Variação de preço, sem dividendos** (como já era nas ações: o que é pago sai do valor). Na renda fixa isso esconde
  quase todo o rendimento (o ETF distribui os juros e a cota cai) → aviso explícito na tela e na nota.
- **Lição do Yahoo:** cinco lotes baixados ao mesmo tempo → parte dos tickers volta com 401 e o lote incompleto ficava
  4 h no cache. Agora `dados/valor_mercado.fechamentos` baixa **um lote por vez**, tenta de novo quem veio vazio e só
  grava no cache o lote completo; tudo vazio vira erro (o cartão mostra "indisponível agora" e tenta depois).

### ADR-20 — "Outros" no Valor de mercado, relatório de condições da carteira e graphify (20–24/11/2026)
- **"Outros" em vez de excluir** (pedido do usuário): cada tipo tem um UNIVERSO completo (`catalogo.universo_valor`):
  todas as ações/REITs da Nasdaq; 250 maiores criptos do Yahoo (`all_cryptocurrencies_us`) sem stablecoins e
  "embrulhadas" (contariam o mesmo dinheiro duas vezes); ETFs dos EUA > US$ 100 mi pela busca NEUTRA do Yahoo
  (`ETFQuery` por patrimônio — o filtro "top ETFs" escolhe por nota de desempenho e enviesaria a variação), com renda
  fixa separada pelo nome (o filtro de categorias do Yahoo deixa o Tesouro de fora). Os maiores ficam no mapa; o resto
  vira o bloco "Outros", que entra INTEIRO no valor total. Variação dos Outros: Yahoo para os 500 seguintes e, em 1d/1a,
  o screener — **só quando é do mesmo pregão** do último fechamento (o screener é ao vivo e os fechamentos ficam 4 h em
  cache; a Nasdaq não informa a data, então ela é gravada no download). A cobertura (fração do valor com variação) vai
  na tela. Fonte fora → `FonteIndisponivel` → HTTP 503 com mensagem. Clicar num ativo abre a área Ativo.
- **Relatório de condições da carteira** (`analise/relatorio_carteira.py`, puro): condições prontas + até 3 na
  linguagem do Laboratório; o que mudou desde ontem/semana/mês; para o que vale hoje ou mudou, as ENTRADAS anteriores no
  próprio ativo (sem sobreposição, depois de 252 pregões de aquecimento) contra um dia qualquer — retorno (binomial
  contra a taxa-base, metades) e queda no caminho (binomial contra a mediana) em 20 e 60 pregões, BH sobre TODOS os
  testes do relatório; risco da carteira de pesos iguais com "apostas efetivas" (razão de participação dos autovalores
  da correlação). Calculado na hora, nada guardado; as condições escolhidas ficam no navegador. Nunca compre/venda.
- **Entrega pela Agenda** (só admin, só a carteira dele): agendamento `tipo: "carteira"`; o Markdown vai para
  `%LOCALAPPDATA%\AnaliseGrafica\relatorios_carteira` (dado pessoal: fora do OneDrive e do git), 12 últimos por carteira,
  lidos em Bilhetes → Carteiras. Apagar a carteira ou a conta leva o agendamento e os arquivos (`agenda.esquecer_carteira`).
- **graphify 0.9.103** (Apache-2.0, `Graphify-Labs/graphify`) num venv separado (`%USERPROFILE%\.venvs\graphify`),
  dependências de antes de 06/11 (`pip --uploaded-prior-to`, só wheels). Uso **só-código** (tree-sitter, sem IA, nada sai
  da máquina, `GRAPHIFY_BACKEND=none`); `graphify-out/` fora do git; sem os ganchos "sempre ligado" (interceptariam cada
  leitura). Consultar: `graphify query "…"`, `graphify explain "arquivo.py"`; atualizar: `graphify update .`.

### ADR-21 — Cripto ao vivo: o que era útil no pedido "Daytrade Todas Cryptos" (24/11/2026)
- **Escopo** (escolha do usuário: "o útil e recomendado"): Hyperliquid como fonte (livro, velas, contratos em aberto,
  financiamento), RSI em 4 tempos + RSI projetado, paredes firmes e RETIRADAS, vácuos, liquidações REAIS (OKX),
  frequência REAL de toque, modo Essencial/Completo e alertas. **Fora**, de propósito: nota 0–100 com "gatilho
  compra/venda" (princípios 2 e 5), mapa de liquidações ESTIMADAS (alavancagem real não é pública), "captura primeiro"
  e "cascata armada" (precisam de semanas de dados guardados para serem testadas). Pilha, tema e navegação do site
  mantidos: a função é a aba Mercado → "Cripto ao vivo".
- **Camadas:** `config_cripto.py` (todos os parâmetros) · `dados/hyperliquid.py`, `dados/liquidacoes_okx.py`,
  `dados/base_mercado.py` (SQLite em `%LOCALAPPDATA%\AnaliseGrafica\mercado` — fora do OneDrive, que trava SQLite que muda a
  cada 12 s; dado de mercado, não pessoal) · `analise/cripto_vivo.py` (puro) · `coletor_cripto.py` (thread) ·
  `api/servicos_cripto.py` · `/api/mercado/cripto-vivo[/{moeda}|/eventos]`.
- **Livro:** 20 níveis por lado na Hyperliquid → dois pedidos por foto (agrupamento fino ≤ faixa e um 10× mais largo);
  o largo desconta o que o fino já contou e se espalha pelas faixas ("agregado"). Fora do alcance lido = "sem leitura",
  nunca vácuo. Paredes só fora da faixa do preço (o livro sempre se concentra colado nele), com a fração do lado.
- **Retirada** sem fluxo de negócios (a API pública dá só os 10 últimos): parede que cai >70% entre duas fotos é
  RETIRADA se as velas de 1 min do intervalo mostram que o preço não chegou à faixa; senão, "sumiu" (negociada ou retirada).
- **RSI projetado:** no Wilder, trocar o último fechamento só muda o último valor → estado até a vela anterior uma vez,
  qualquer nível em O(1); teste garante igualdade com `analise/rsi.py`. Semana de segunda montada do diário.
- **Chance de toque:** principal = frequência REAL no próprio ativo, nas velas com volatilidade recente ±30% da de agora
  (volatilidade só do passado), com nº de casos independentes e "poucos casos" < 30; a fórmula de barreira de caminho
  aleatório só aparece para comparar (subestima movimentos grandes).
- **Coleta** só das moedas abertas nos últimos 30 min, uma foto a cada 12 s (≈ 300 de 1.200 de peso/min da API).

### ADR-22 — Velocidade: velho na hora, pré-aquecimento, base incremental, cache local, gzip; tempo de uso (24/11/2026)
- **Medido antes:** Valor de mercado das ações (frio) 63,1 s; Cripto ao vivo BTC (frio) 15,1 s; "Outros" das ações 836 KB.
- **1. Serve o velho e atualiza por trás** (`memo_ttl`): vencida a validade, devolve o último valor NA HORA e recalcula em
  segundo plano (uma vez por chave), até `velho_max` (1 h; 30 s no preço ao vivo, 1 min no livro, 10 min no intraday).
- **2. Pré-aquecimento** (`servicos.Aquecedor`): a cada 10 min, se houve uso nas últimas 3 h (sempre na 1ª volta), deixa
  prontos Valor de mercado (5 tipos), cotações das carteiras e dos tipos e históricos das criptos abertas.
- **3. Incremental:** base ÚNICA de fechamentos com a hora de cada ativo (antes a chave era o CONJUNTO de tickers e uma
  troca nas 500 maiores rebaixava o lote todo); vencido baixa só o pedaço novo, emendado e conferido nas velas fechadas
  em comum (desdobramento/dividendo → janela inteira só daquele ativo). **Limite medido:** no Yahoo o pedaço novo traz
  9 linhas em vez de 272, mas o tempo quase não cai (53,8 s × 55,2 s): o yfinance faz um pedido POR ATIVO; o custo é o
  número de pedidos. Velas da Hyperliquid: 5.000 na 1ª vez, depois 30 (BTC 6,3 s → 1,0 s).
- **4. Cache fora do OneDrive:** `%LOCALAPPDATA%\AnaliseGrafica\cache`; cópia única com as datas preservadas (995 arquivos,
  148 MB, 10,7 s); a pasta antiga `dados_cache/` pode ser apagada. Gravação atômica.
- **5. Conexões reaproveitadas** (`dados/http.py`, uma sessão por thread) e **gzip** (`GZipMiddleware`, ≥ 1 KB):
  "Outros" 836 KB → 187 KB; o JavaScript da tela também vai comprimido.
- **Medido depois:** Valor de mercado com a base em dia, sem memória: 0,4 s; vencido: na hora (o velho) enquanto atualiza.
- **Tempo de uso** (`acesso/uso.py`): opt-in; só minuto ATIVO (aba visível + uso real nos últimos 2 min); o pulso vai
  como consulta automática (não segura a sessão); por dia (Brasília) e área; limites por dia e por sessão contínua com
  aviso na tela; 90 dias; exportação LGPD; apagado com a conta; aviso de privacidade `2026-11-24`.
- **Correção junto:** as consultas de 12 s da Cripto ao vivo renovavam a sessão; agora só a 1ª leitura conta como ação.
- **Próximo passo de velocidade no Yahoo:** um pedido para muitos ativos (o screener da Nasdaq já dá o preço de todas as
  ações em UM pedido) para a barra do dia, ou fonte paga.

### ADR-23 — Barra do dia em lote, data do screener, retorno total, canal ao vivo da Hyperliquid; teste intermitente (25/11/2026)
- **Teste intermitente (causa achada):** a falha da sessão 13 em `test_desativar_redefinir_e_nunca_ficar_sem_admin` era
  `RuntimeError: Directory 'web/dist/assets' does not exist` — a suíte rodou junto com o build e o Vite esvazia `web/dist`
  enquanto compila. O defeito real: `criar_app()` não subia sem `web/dist/assets`. Agora `StaticFiles(check_dir=False)`.
  Regra: rode testes e build em SEQUÊNCIA.
- **Screener da Nasdaq é de FIM DE DIA** (medido: às 19h de NY do dia 24 ainda era o dia 23). A data vinha do relógio e
  rotulava o pregão anterior como o de hoje no "Outros" (1 dia). Agora vem do "as of" do próprio screener (pedido de 1
  linha antes e depois do download; se mudou no meio, sem data).
- **Barra do dia num punhado de pedidos:** o screener do YAHOO dá preço ao vivo + fechamento anterior de 250 ativos por
  pedido (ações das bolsas dos EUA: 4.870 em 20 pedidos, 9 s; ETFs: 2.797 em 12, 5 s), os mesmos números do download.
  `fechamentos(..., lote=)` põe a cotação como barra do dia SÓ se encadeia: última barra = pregão anterior (calendário da
  NYSE, `PREGAO`) e igual ao fechamento anterior (5e-4). Não encadeia (dia ex-dividendo — o Yahoo desconta o dividendo do
  fechamento anterior —, desdobramento, buraco, feriado fora da regra) → download a cada 4 h, como antes. Barras da cotação
  ficam em `provisorio`; o download as troca pelo fechamento oficial em até 7 dias sem contar como "passado mudou".
  Medido na base real: 2.211 ativos atualizados sem NENHUM download por ativo (antes ~2.200 pedidos); com a base em dia,
  0,5 s (500 maiores) e 0,8 s (500 seguintes). Testes nunca vão à rede (conftest troca `valor_mercado._pagina`).
- **Retorno total:** o MESMO download já traz o Adj Close; a base guarda o fator (Adj Close ÷ Close); dividendo novo
  reescala o passado (`_emendar_fator`); bases antigas ganham o fator 100 ativos por vez. Retorno total = (1 + variação) ×
  (fator fim ÷ fator início) − 1; grupo pesado pelo valor no início sobre os MESMOS ativos da variação (sem ajuste = só o
  preço, com cobertura). Cripto sem. **Lição:** o fator ia em `DataFrame.attrs` e o pandas copia attrs em profundidade a
  cada operação — 134 s de CPU para 1.000 ativos; agora `fechamentos_e_fatores()` devolve os dois explicitamente.
- **Canal ao vivo da Hyperliquid** (`dados/hyperliquid_ws.py`): WebSocket público, só conectado com moeda aberta; livro
  fino e largo na mesma conexão (separados pela grade dos preços), negócios com o lado agressor (carteiras NÃO guardadas),
  ping 50 s, reconexão com espera crescente. A foto usa o livro do canal (< 15 s) e cai para a consulta. Retirada pelo
  volume negociado CONTRA a parede dentro da faixa entre as fotos: ≤ 30% da queda = retirada (cancelada); ≥ 90% =
  "parede consumida" (evento novo, não é alerta); sem cobertura contínua, as velas de 1 min. Candidata a retirada só em
  faixa MEDIDA nas duas fotos (lida daquele lado e sem a estimativa do livro largo).
- **Paredes contra o acaso** (próximo passo): precisa de semanas de eventos; a coleta agora tem negócios e faixas medidas.

### ADR-24 — Alertas de média móvel da carteira (25/11/2026)
- **Pedido:** "crie alertas para ativos da carteira — quando chega a determinadas médias, como 200, 56, 21".
- **Regra** (`acesso/alertas.py`, tabelas `alertas_media` e `alertas_disparos`): de UMA carteira; um ativo ou todos ('*' =
  inclusive os que entrarem depois); média de 2 a 400 dias, simples ou exponencial; margem 0–5% ("ao tocar" ou "a até X%").
  Até 60 por pessoa. Dono conferido em toda operação. Regras do ativo saem quando ele sai da carteira; todas saem com a
  carteira; avisos ficam 90 dias; tudo sai com a conta. LGPD: exportação, aviso de privacidade `2026-11-25`.
- **Média do dia** (`analise/alertas_media.nivel`): dos fechamentos JÁ fechados (até o pregão anterior), sobre o MESMO
  histórico das médias do gráfico (`precos.diario`, 10 anos) — fica fixa durante o pregão, como a linha do gráfico; a
  MME usa os 10 anos (converge até a de 200). Conferido ao vivo: MM200 do alerta = MM200 do gráfico.
- **"Chegou"** (`avaliar`): a faixa do dia (mínima–máxima da cotação em lote) passou pela média (± margem), ou o preço
  cruzou a média desde o fechamento anterior (pega salto de abertura). Tipos: tocou de cima/de baixo, cruzou para
  cima/baixo, perto de cima/de baixo. Descreve condição; sem compra/venda (princípio 5).
- **Avaliador** (`api/servicos_alertas.Avaliador`): a cada 5 min com o app aberto; só busca dado se há regra ligada;
  cotações pelo lote certo do tipo do ativo (ações, ETFs e — novo — criptos, a lista pronta do Yahoo, dia em UTC);
  UM aviso por pessoa, ativo, média e dia (`UNIQUE`). Conferido ao vivo: TLT tocou a MM200 (82,59) vindo de baixo em 25/11.
- **Tela:** Carteiras → "Alertas de média" (200/56/21 pré-marcadas); barra lateral "Alertas" com o número de não vistos;
  aviso na tela e notificação do navegador (opt-in) com a aba em segundo plano; consulta automática como "fundo".
- **Limite honesto:** só avisa com o app aberto (é local); o que aconteceu com ele fechado não é recuperado depois.

### ADR-25 — Regiões de liquidez pelo volume negociado por preço (25/11/2026)
- **Pedido:** "o que falta para construir a região de liquidez" → recomendei, entre (1) volume por preço, (2) livro de ofertas
  no tempo (só cripto) e (3) stops/liquidações estimados (fora pelo ADR-21), começar pela 1 → "faça a 1 como recomendou".
- **Regiões** (`analise/regioes_liquidez.py`, puro): perfil da janela (3/6/12 meses = 63/126/252 pregões; cripto 91/182/365
  dias) com o dinheiro de cada pregão FECHADO espalhado entre mínima e máxima (`liquidez._distribuir`), 50 faixas, suavizado
  1-2-1. Região = pico com proeminência ≥ 10% do maior e acima da média, até a meia proeminência (fora do perfil = volume
  zero: senão região encostada na máxima/mínima do período nunca aparecia — erro achado no teste sintético). Vazio = entre
  duas regiões, faixas com < 50% do volume médio. Até 6 regiões.
- **Teste contra o acaso** (`estudo`): evento = o pregão encosta na borda vindo de fora (fechamento anterior do outro lado);
  desfecho = barreira dupla SIMÉTRICA de 1 ATR(14) em volta do nível tocado, pelos fechamentos, até 20 pregões ("reagiu" ×
  "atravessou"). Taxa-base = o mesmo cálculo em TODOS os níveis do perfil tocados nos mesmos dias e direção ("um nível
  qualquer") — barreiras iguais nos dois grupos, então a largura da região não entra na conta. Casos sem sobreposição (um a
  cada 20 pregões), binomial, BH para os 4 testes, metades, direção da leitura clássica (região reage MAIS; vazio, MENOS).
  As regiões de cada dia usam só os pregões anteriores. Medido em 25/11 (6 meses): NVDA "região, vindo de cima" 67% × 53%,
  q = 0,09, estável → vantagem; SPY, TLT e BTC sem vantagem em tudo; vazios com poucos casos (5–24).
- **Rotas:** `/api/ativos/{t}/regioes` (milissegundos) e `/regioes/estudo` (2–4 s; cache 6 h) — consultas separadas, falha isolada.
- **Tela:** Liquidez → painel "Regiões de liquidez" (perfil em SVG: volume na cor do mapa; região = faixa neutra; vazio =
  hachura; tabela das zonas; tabela do teste como a do RSI); gráfico → "▦ Regiões de liquidez" (`RegioesPrimitiva`, atrás
  das velas, do início da janela até a direita; `reg=1` na URL; janela = a escolhida na aba Liquidez, `analisegrafica-regioes-meses`).
- **Alerta de região** na carteira: `alertas_media.tipo = 'regiao'`, `periodo` = janela em meses (a tabela manteve o nome por
  compatibilidade); "chegou" = a faixa do dia entrou na região vindo de fora, ou o preço a atravessou (entrou_de_cima/
  _de_baixo, atravessou_para_cima/_baixo, perto_*); fechamento anterior DENTRO não é chegada; regiões dos pregões anteriores
  ao de hoje. Avisos guardam a faixa (`faixa_de`/`faixa_ate`, migração automática dos bancos da sessão 16). LGPD: aviso
  `2026-11-25.2`, exportação com `janela_meses` e `faixa`.
- **Achado no caminho:** `precos.diario` (cache 4 h) baixado com o pregão aberto mantinha a barra parcial como "fechada"
  depois das 16h10 de NY até vencer (NVDA 148,04 × 149,30). Agora o cache gravado antes do último fechamento vence na hora
  (`precos.validade_diario`) — vale para RSI, setups, liquidez e relatório também.
- **Limites ditos na tela:** volume diário espalhado na faixa do dia (aproximação, sem negócio a negócio); ações sem livro de
  ofertas grátis (a região é do que JÁ negociou); as regiões mudam com a janela; descreve, não recomenda.

### ADR-26 — Médias de 21 e 56 no relatório, topos e fundos iguais e livro no tempo (26/11/2026)
- **Pedido:** "Na parte do relatório e condições coloque abaixo da média móvel de 200 dias, 56 dias, 21 dias. Daquelas ações
  recomendadas, consegue fazer a 2 e a 3?" — a 2 e a 3 são as leituras de "região de liquidez" deixadas para depois no ADR-25.
- **Relatório de condições:** `abaixo_mm56` e `abaixo_mm21` (`mms`, como a de 200) entram no padrão; a de 50 fica disponível,
  fora do padrão (`PADRAO` sem ela). Escolhas já guardadas no navegador ganham as duas novas uma vez (versão 2 da escolha);
  agendamentos já feitos continuam com as condições que tinham.
- **(3) Topos e fundos iguais** (`analise/topos_fundos_iguais.py`, puro): pivô de 2 pregões de cada lado (conhecido 2 depois);
  um topo fica de pé até uma máxima alcançá-lo; topo novo ABAIXO de um de pé, a até 0,5 ATR(14) e a 5+ pregões → iguais
  (pivô colado, < 5 pregões, é o mesmo movimento e não conta). Sai no 1º toque ou depois da janela (3/6/12 meses) sem toque.
  Calibração num passeio aleatório de 10 anos: com 3 barras e 1/4 de ATR saíam 12–19 chegadas sem sobreposição (abaixo dos
  30 casos); com 2 barras e meio ATR, 30–39. Teste: mesmo desfecho das regiões (barreira de 1 ATR, 20 pregões), contra um
  nível qualquer da janela E contra um pivô isolado (separa o efeito de "igual"); BILATERAL, porque as leituras correntes vão
  em sentidos opostos ("varre e volta" × "rompe e segue"); BH nos 4 testes e metades. O teste acha efeito plantado (queda de
  7% depois de cada chegada → "reagiu MAIS"). Medido em 25–26/11 (6 meses): NVDA poucos casos (22–25); SPY, TLT e BTC sem
  vantagem. Rotas `/api/ativos/{t}/iguais` e `/iguais/estudo`; tela `liquidez/PainelIguais.tsx` + `IguaisPrimitiva` (de pé =
  linha cheia com rótulo até a borda; tocado = tracejado até o toque, aro vazio, sem rótulo para não embolar).
- **(2) Livro no tempo** (só cripto; `analise/livro_tempo.py`, puro): o coletor soma cada foto num bloco de 5 min (média de cada
  faixa LIDA; o que fica além do alcance é "sem leitura", não zero) e grava ao virar o bloco (`livro_tempo`,
  `livro_tempo_meio`; 30 dias). Região do livro = linhas da grade com "forte" (≥ 2× o típico) em ≥ 50% dos blocos lidos e lidas
  em ≥ 12 blocos. O típico é a mediana do mesmo lado a ±2 degraus de 0,3% de distância do preço em todo o período — os
  vizinhos importam: com o preço parado cada degrau tem um preço só, e uma parede que nunca sai virava o próprio típico (achado
  no teste sintético). Sem teste contra o acaso (pouco livro guardado; a nota diz). Rota `/api/mercado/cripto-vivo/{m}/livro-tempo`
  (inclui o bloco aberto); `PUT /api/admin/cripto-vivo/{m}/guardar` (admin, X-Analise-App, auditoria `config_alterada`) guarda a
  moeda com a tela fechada (tabela `livro_guardar`; só com o app aberto). Tela `cripto_vivo/PainelLivroTempo.tsx` (canvas).

### ADR-27 — Referências da análise gráfica: casos das figuras e movimentos parecidos em outros ativos (26/11/2026)
- **Pedido:** "quando for fazer análises de gráficos realize pesquisas com outros ativos que já tiveram o mesmo movimento,
  também traga esses ativos [e o] tempo gráfico do movimento, mas em um botão de referência, para ter uma resposta mais
  correta em relação à probabilidade".
- **Casos das figuras:** `padroes.calibrar` agora guarda, por figura, `casos` = (ativo, data, desfecho) do universo da
  calibração (antes jogava o ativo fora). `VERSAO = "v3"` invalida o cache semanal. Tela: 📚 Referências em cada figura.
- **Movimentos parecidos** (`analise/analogos.py`, puro): movimento = últimas 40 barras em ATRs do próprio ativo
  ((ln c[t−k] − ln c[t]) ÷ (ATR/c)); parecido = menor RMS em ATRs; busca em todo o histórico do universo na mesma escala
  (`servicos.base_analogos`: calibração + `EXTRA_ANALOGOS` = 10 ETFs; o próprio ativo entra se estiver fora), só com
  desfecho conhecido antes da data (`fim` = data da barra T+20 < data da consulta), 1 por ativo a cada 20 barras, 2 por
  semana (semana virando na segunda), sem janelas que se sobrepõem à consultada. Desfecho = `padroes.barreira` (2 ATR, 20).
- **Contra o acaso:** binomial contra a taxa-base do universo E validação fora da amostra (300 datas sorteadas depois dos 30%
  iniciais, cada uma só com o que já se sabia): vantagem só com AUC ≥ 0,55, AUC acima do acaso (Mann-Whitney unilateral,
  p < 0,05 — num passeio aleatório, 120 datas deram 0,55 por sorte) e binomial p < 0,05. Medido em 26/11: AUC 0,51–0,54
  (ações, diário), 0,51 (cripto, diário), 0,46 (ações, semanal) → **sem vantagem**; NVDA tinha 79% × 57% (p = 0,015) entre os
  parecidos, e a validação mostra que isso não se sustenta.
- **Achado no caminho:** o histórico do app vem em `datetime64[s]` (pandas 2): `index.asi8` devolve SEGUNDOS. A base converte
  com `as_unit("ns")` (teste próprio); sem isso "semana" juntava tudo e só 2 parecidos passavam.
- **Tela:** `PainelAnalise.tsx` — 📚 Referências com mini gráfico (parecido, o que veio depois, o movimento de agora em azul),
  ativo, datas, tempo gráfico, diferença em ATRs, desfecho e retorno em 20 barras; *abrir* leva ao ativo no mesmo tempo
  gráfico já no trecho (`foco=de-ate` na URL do gráfico, usado só na abertura). Rota `/api/ativos/{t}/analogos?periodo=`.

### ADR-28 — Relatórios agendados por e-mail (26/11/2026)
- **Pedido:** "os relatórios diários eu gostaria que fossem enviados por email".
- **Como** (`analisegrafica/email_envio.py`, só biblioteca padrão): SMTP pela conta do PRÓPRIO usuário; porta 465 = SSL, demais =
  STARTTLS obrigatório (`SMTPNotSupportedError` → não envia em texto aberto), certificado conferido
  (`ssl.create_default_context`). Corpo = os relatórios em texto + anexos `.md`; assunto sem quebra de linha (sem injeção
  de cabeçalho). Erros explicam sem senha nem endereço (senha errada → "use uma SENHA DE APP").
- **Onde ficam os dados:** `SMTP_SERVIDOR`, `SMTP_PORTA`, `SMTP_USUARIO`, `SMTP_SENHA`, `EMAIL_PARA` só no `.env` local
  (`ambiente.EDITAVEIS`; a guarda de privacidade bloqueia esses valores no git). A tela grava (`PUT /api/config`, admin,
  X-Analise-App, auditoria `config_alterada` só com os NOMES dos campos) e só vê `configurado`, servidor e porta.
- **Agenda:** campo `email` por agendamento; depois de rodar, `agenda._enviar_por_email` manda o que a execução gerou; falha
  vira `ultimo_resultado.email.erro` e auditoria `email_falhou` — a agenda nunca cai por causa do e-mail. Envio ok →
  `email_enviado` (sem endereço). `POST /api/config/email/teste` (admin) manda um e-mail curto.
- **LGPD:** aviso `2026-11-26` (nova finalidade e o provedor de e-mail escolhido pelo titular passa a guardar a mensagem);
  linha nova em `docs/seguranca/lgpd.md`. Só o admin agenda, e só sobre as carteiras DELE.
- **Limite:** como a agenda, só envia com o app aberto ou com a execução pelo Windows ligada (o usuário liga).

### ADR-29 — Gestão de risco da operação e ⊞ Grade; análise com o ECC pendente (26/11/2026)
- **Pedido:** "reformas … ferramentas de traders, para analisar mercado, livro, probabilidade, dicas de gerência de risco"
  e "criar um botão para ativar e desativar a grade que fica atrás do gráfico do ativo".
- **Gestão de risco** (`analise/gestao_risco.py`, puro; rota `/api/ativos/{t}/gestao-risco`; aba `gestao/AbaGestaoRisco.tsx`):
  o servidor mede só o histórico (entrada em TODO fechamento): toque do stop (k ATR contra em 1/5/20 pregões), alvo (R·k ATR)
  × stop (k ATR) em 20 pregões — empate no mesmo pregão conta o STOP —, média em R, gaps em ATR e dinheiro/dia. A calculadora
  (capital, risco %, tamanho, sequência de perdas por programação dinâmica, dicas) roda no navegador: o capital NÃO vai ao
  servidor (fica em localStorage). Chaves dos números como o JavaScript (`f"{x:g}"`: "1", "1.5"): com `str(1.0)` = "1.0" a
  tela não achava as linhas (achado na foto). Medido em NVDA (stop 1,5 ATR, alvo 2R): +0,29 R comprado × −0,25 R vendido
  numa entrada qualquer — é a tendência do período, e a tela diz isso.
- **⊞ Grade:** `grid.vertLines/horzLines.visible` num efeito próprio (as cores seguem o tema), lembrado em localStorage.
- **ECC:** baixado completo (v2.2.3, `%USERPROFILE%\repos\everything-claude-code`); a instalação como plugin foi bloqueada
  pelo classificador (mudar `~/.claude/settings.json` com ganchos de terceiros é ação do usuário). A revisão com 4 pares de
  agentes do ECC (architect+performance, security+fastapi, python+silent-failure, react+typescript+a11y) parou no limite de
  uso da conta (5 h) — fica para a próxima sessão.

### ADR-30 — Revisão com os agentes do ECC e correções (26/11/2026)
- **Pedido:** "faça a revisão do ecc quando o limite voltar". Quatro grupos de agentes do ECC v2.2.3 (architect+performance,
  security+fastapi, python+silent-failure, react+typescript+a11y), só leitura; 38 achados conferidos; relatório com o status
  de cada um em `docs/auditoria_ecc_2026-11.md`.
- **Corrigido:** agenda (leitura que falha não apaga; não repete; sai do OneDrive para `%LOCALAPPDATA%\AnaliseGrafica\agenda`;
  PowerShell absoluto); SSRF do verificador (`_conexao_publica` no IP conferido + saltos à mão); e-mail (senha de app exigida
  para mudar destino; DPAPI); limites (verificador 2 simultâneos/20 por hora; senha pedida com sessão aberta conta falhas e
  bloqueia); `testserver` só em teste; calibração/base parcial não guardada; risco da carteira alinhado antes do retorno;
  `validade_diario` no histórico do gráfico; sem barra = sem dado; gap na gestão de risco; `ativo()` sem perfil não guardado;
  `LimiteErro` por aba; `React.lazy` (386 kB no início); `/assets` com cache longo; `--apagado` claro #6b6a65; cotação viva.
- **Pendente (registrado):** cache em disco com trava/`.tmp` único, SWR só na borda, cotações da carteira em lote,
  `AbortSignal`, orçamento de threads, `servicos.py` em módulos, acessibilidade restante, ESLint (dependência nova).
- **Pedido no meio:** lista de ativos por setor no Valor de mercado (`PainelSetor`: mapa + Outros do mesmo setor).
- **Recusado:** clonar o site de terceiros (Cripto Control) com o REA — mesma decisão do TradingView; a proposta é
  construir versões próprias do que for público.

### ADR-31 — Rastreador, Tendência macro e as funções do Cripto Control em versão própria (27/11/2026)
- **Pedidos:** "faça o quadro de valor de mercado se expandir" (margens riscadas de azul); "adicione um rastreador de pine;
  rastreador de tendencia macro como do tranding view"; "do cripto control revise as funções dele e melhore elas no site".
  O usuário deu o OK para o que fosse preciso; nenhuma dependência nova foi necessária.
- **Tela larga:** Valor de mercado, Rastreador e Tendência macro sem o limite de 1.360 px (`.app-principal.largo`); o mapa
  cresce com a largura (até 1.000 px de altura) e ganhou "⤢ Tela cheia" (Esc fecha).
- **Rastreador = linguagem PRÓPRIA, não Pine.** Pine é a linguagem fechada de outra plataforma; implementá-la seria copiar o
  produto (mesma linha da ADR-18). A nossa (`analise/formula.py`) tem a cara das fórmulas de gráfico e aceita a grafia
  `ta.rsi(close, 14)` por conveniência. **Nada é executado:** o `ast` do Python só monta a árvore e cada nó passa por uma lista
  fechada (números, + − × ÷, comparações, e/ou/não, `x[k]` com k fixo, séries e FUNCOES); limites de 400 caracteres, 120 nós,
  janelas 1..1000. Avaliação vetorizada no PAINEL (barras × ativos) de cada calendário (cripto 24/7 separado de ações).
  Diferente de `analise/regras.py` (setups, gramática de regras de entrada/saída), esta é de condições sobre muitos ativos.
- **Dados em lote** (`dados/barras_lote.py`): OHLCV do Yahoo por `yf.download` em lote, pela `_TRAVA_LOTE`; 4 h de ações =
  pregão de NY (9:30–13:30, 13:30–16:00), de cripto = blocos UTC; a linha "ao vivo" do Yahoo no meio da semana junta na
  segunda; até 3 tentativas para quem veio vazio e **só lote completo (≤ 3% sem preço) vai para o disco**. Tamanhos: 500 ações
  no diário/semanal, 150 no intradiário (o Yahoo entrega 1 h ativo a ativo).
- **Estudo de cada fórmula (princípio 2):** começos da condição (falsa na barra anterior) × QUALQUER barra dos mesmos ativos e
  período, H barras à frente (24/30/20/13 para 1h/4h/1d/1sem), um caso por ativo por horizonte e no máximo 3 por
  dia/semana/mês no universo (um dia de pânico geral não vira centenas de casos), Mann-Whitney bilateral e o MESMO sinal nas
  duas metades do período; abaixo de 30 casos, "poucos casos". A tela avisa que testar muitas fórmulas até uma passar engana.
  Controle positivo nos testes (sinal plantado é achado; passeio aleatório dá "sem vantagem").
- **Rastreadores salvos** (`acesso/rastreadores.py`, tabelas `rastreadores` e `rastreador_avisos`): o avaliador dos alertas
  (5 min) roda cada um no ritmo do seu tempo gráfico e avisa UMA vez por ativo e barra em que a condição COMEÇOU. LGPD:
  exportação, 90 dias, sai com a conta (e com a carteira). Aviso de privacidade `2026-11-27`.
- **Tendência macro** (`analise/tendencia_macro.py`, `api/servicos_macro.py`): 22 peças (bolsa, juros e curvas, crédito, VIX,
  dólar, commodities, cobre/ouro, BTC/ETH e estoque de stablecoins). Alta = acima da média E média subindo (21/56/200 com
  inclinação contra 5/14/50 barras). A leitura do conjunto só CONTA os itens com lado definido; juros, ouro e petróleo ficam
  fora. Fontes novas: FRED (T10Y2Y, T10Y3M, BAMLH0A0HYM2, DFF) e DefiLlama (stablecoins, sem chave; domínio auditado).
- **Cripto Control → versões nossas** (do que é público: vídeo de apresentação e loja de aplicativos; nada clonado):
  radar de filtros → Rastreador com fórmula livre e estudo honesto; fundo semanal em cripto pequena com BTC em alta → fórmula
  pronta (com `btc` e `valor_mercado` na linguagem); volume de atenção → volume ÷ normal do PRÓPRIO ativo; perfis
  day/swing/position → tempos gráficos 1h/4h/1d(/1sem); alertas do radar → rastreadores salvos; fluxo de stablecoins →
  peça da Tendência macro; gestão de carteira → **Posições** (compras/vendas, preço médio, realizado) que ficam SÓ no
  navegador (o servidor continua guardando só os códigos — decisão de privacidade das carteiras); calendário já existia
  (eventos). Sentimento de redes sociais ficou fora (sem fonte pública confiável).
- **Lista de criptos:** `catalogo.representa_outra` passa a tirar dólar que rende (syrupUSDC), derivados de BTC/ETH/SOL com
  nome próprio (uniBTC, Aave Ethereum WETH, Treehouse ETH — nome com a moeda e preço a ±25% dela) e "United Stables".
  Muda (para melhor) o total de criptos do Valor de mercado.
- **Arquivos próprios** para os casos de uso novos (`servicos_rastreador.py`, `servicos_macro.py`), sem crescer `servicos.py`
  (achado 4.4 da revisão do ECC).

### ADR-32 — Pendentes da revisão do ECC: cache seguro, só na borda, acessibilidade e desempenho (27/11/2026)
- **Pedido:** "Quais os próximos passos, e continue". Seguiu a ordem do relatório (`docs/auditoria_ecc_2026-11.md`).
- **Cache em disco (4.1):** `.tmp` único por gravação; `memo` calcula uma vez por chave; `acumular_serie` (o que não dá para
  baixar de novo: intradiário de 1/5 min, opções, on-chain) sob trava por chave e `.lock` entre processos — leitura presa
  NÃO troca o histórico pelo pedaço novo; corrompido vai para `<chave>.corrompido-<data>.pkl`. Gravar é melhor-esforço.
- **"Serve o velho" só na borda (4.2):** dentro do cálculo de outro `memo_ttl`, valor vencido é recalculado ali (se a fonte
  cair, usa o velho dentro de `velho_max`); cada valor leva `dados_de` (o dado mais antigo usado) e a API devolve
  `X-Analise-Dados-De`. Orçamento comum de 3 recálculos de fundo (4.5) e `max_chaves` 256 por função (4.9).
- **Cotações por ativo (4.3)**, **`AbortSignal` em todas as consultas (4.8)**, **"Executar agora" em segundo plano (4.10)**.
- **Acessibilidade:** tokens de TEXTO (`--alta/baixa/compra/venda-texto`) ≥ 4,5:1 — os de preenchimento ficam; `teclasDeGrupo`
  (← → Home End) nas abas e na barra do gráfico; tabelas "Ver os números" nos gráficos de linha e no SOPR; ▲/▼ só para
  direção (zona do IFR = ▀/▄); `role="alert"` em todos os erros.
- **Login (1.4):** conta bloqueada e e-mail sem conta respondem igual, na mesma tentativa.
- **Ficou:** ESLint (pede Node ≥ 18.18 — decisão do usuário), separar `servicos.py`, respostas barra a barra (medir antes).

### ADR-33 — Alertas de suporte e resistência (27/11/2026)
- **Pedido:** "no alerta, pontos de suporte e resistência".
- **Níveis** (`analise/suporte_resistencia.py`, puro): pivôs de 5 pregões de cada lado (o critério dos topos e fundos iguais,
  com swing maior), conhecidos só 5 pregões depois; pivôs a até 0,5 × ATR(14) viram UM nível (preço médio, `toques`);
  no máximo 12 por janela (os de mais toques). Janela de 3, 6 ou 12 meses ANTES do pregão de agora.
- **Papel pela posição de agora:** abaixo do preço = suporte, acima = resistência — um topo rompido passa a ser suporte.
- **Chegada:** o suporte mais perto abaixo e a resistência mais perto acima do fechamento anterior, avaliados como nos
  alertas de média (`alertas_media.avaliar`: cruzou, tocou, perto com margem); os dois no mesmo pregão = vale o mais perto.
- **Alerta:** tipo `sr` na mesma tabela (`alertas_media`; `periodo` = meses, como na região); o aviso guarda o nível em
  `media`; o papel sai do `como` (veio de cima = suporte). Sem aviso de privacidade novo: a categoria de dado é a mesma.
- **Honestidade:** é aviso de CONDIÇÃO ("chegou ao suporte"), não previsão; o teste contra o acaso de nível tocado já
  existe nos topos/fundos iguais e nas regiões de liquidez.

### ADR-34 — Alertas por e-mail (01/12/2026)
- **Pedido:** "o que falta para o app enviar e-mails?" → "faça o que precisa para irem por e-mail" (os alertas da
  carteira — média, região de liquidez, suporte/resistência — e os avisos dos rastreadores salvos).
- **Quem recebe:** SÓ os alertas de quem é ADMINISTRADOR, SÓ com a opção `EMAIL_ALERTAS=1` (Configurações → E-mail,
  caixa "Enviar também os meus alertas"), pela mesma conta SMTP e para o mesmo destinatário dos relatórios. Alertas de
  CLIENTES nunca saem do app: o destinatário é do administrador (mandar seria expor a carteira de outra pessoa).
- **Como** (`analisegrafica/alertas_email.py`): UM e-mail por rodada com os avisos novos (últimas 24 h — ligar a opção não despeja
  90 dias); cada aviso UMA vez — coluna `email_em` em `alertas_disparos` e `rastreador_avisos` (NULL → `enviando:<instante>:
  <token>` reservado em BEGIN IMMEDIATE → data do envio). Falha → volta para a fila e espera 30 min (`meta`); reserva de
  processo que morreu vence em 15 min. As frases são as da tela. Atenção: o `ts` dos alertas é em MILISSEGUNDOS e o dos
  rastreadores em SEGUNDOS.
- **Quando:** depois de cada volta do avaliador do app (5 min) e, com o app fechado, na tarefa do Windows da Agenda
  (`python -m analisegrafica agenda executar`, a cada 30 min), que só confere os alertas se a opção estiver ligada.
- **Privacidade:** aviso `2026-12-01` (todos aceitam de novo no próximo login); auditoria só com "alertas: N".
- **Atualizado pelo ADR-35:** os clientes também podem receber os PRÓPRIOS alertas, se escolherem.

### ADR-35 — Cada pessoa escolhe receber os próprios alertas por e-mail; preço-alvo (01/12/2026)
- **Pedido:** "o cliente escolhe se quer ou não receber e o que receber, como exemplo valor de um ativo chegou x".
- **Preço-alvo** (`tipo='preco'` em `alertas_media`): `valor` = o alvo, `direcao` = `sobe`/`cai`, `periodo` = NÚMERO do
  alvo (1, 2, 3… por pessoa e ativo, olhando também os avisos — a tabela e o aviso exigem um número único; religar dá
  número novo). Só conta o que o preço fez DEPOIS de o alerta ser ligado (`analise/alertas_media.alvo_atingido`: 1ª
  conferência só o preço de agora; no mesmo pregão só máxima/mínima NOVA além da vista em `obs_*`; pregão seguinte, a
  faixa inteira). Avisa UMA vez: o aviso e o "desligar" na mesma transação (`acesso/alertas.disparar_preco`, que confere
  `ligado` e o número — quem desligou no meio não recebe). Sem histórico: o avaliador só busca a cotação.
- **Repetir** (pedido seguinte: "a opção de repetir quando o ativo chegar x mais que uma vez"): `repetir = 1` → o alerta
  continua ligado; depois de cada aviso fica DESARMADO (`armado = 0`, a faixa do pregão vira a referência) até o preço
  voltar ESTRITAMENTE para o outro lado do alvo (`alvo_rearmado`, com as mesmas regras de "só o que veio depois"); e no
  máximo UM aviso por pregão (`disparado_dia`; o número do alvo não muda, e o aviso é único por número e dia). Sem isso, o
  preço oscilando em cima do alvo daria um aviso a cada 5 minutos. Trocar de "toda vez" para "uma vez" com o alvo
  esperando voltar = já avisou → desliga.
- **Quem recebe o quê** (`acesso/preferencias_email.py` + `alertas_email.py`): cada pessoa é um destinatário com os SEUS
  avisos e os tipos que escolheu (preço-alvo, médias, regiões, suporte/resistência, rastreadores).
  - Administrador: como no ADR-34 (`EMAIL_ALERTAS`, destinatário `EMAIL_PARA`); só escolhe os tipos na tela.
  - Cliente: SÓ com `EMAIL_CLIENTES=1` (o administrador libera em Configurações → E-mail; o remetente é a conta dele e os
    clientes veem o endereço) E o cliente ligou (consentimento, art. 7º I; desligado por padrão) E CONFIRMOU o e-mail da
    conta com um código de 6 dígitos (o admin digitou o e-mail ao criar a conta; um erro de digitação mandaria a carteira a
    um estranho). Guardamos o hash do endereço confirmado: e-mail da conta mudou → confirmar de novo. Código: hash,
    30 min, 5 tentativas, 3 por hora; falha no envio apaga o código; erro do servidor vira mensagem genérica.
  - Só avisos de DEPOIS do consentimento (`desde`), 24 e-mails por pessoa por dia e 300 por dia somando os clientes
    (Gmail pessoal ~500/dia). Endereço recusado pelo servidor (`ErroDestinatario`) não para os outros; 3 recusas seguidas
    desligam o envio daquela pessoa e a tela mostra o motivo. Conta desativada não recebe.
- **Por que não um link "descadastrar" no e-mail:** o app roda no computador do administrador (o link não abriria para o
  cliente) e e-mail com link é o formato do golpe; a instrução é "Alertas → Receber por e-mail".
- **Privacidade:** aviso `2026-12-01.2`; exportação LGPD com a escolha (sem o endereço); a linha sai com a conta; eventos
  de auditoria `alertas_email_ligado/desligado/confirmado` sem endereço nem código.

### ADR-36 — B3 volta ao escopo: ações, FIIs, ETFs e BDRs (fase 1) (02/12/2026)
- **Pedido:** "coloque investimentos da B3 no app". Isso desfaz a decisão de 12/11/2026, que tirava a B3 do escopo.
- **Fonte:** a mesma do app (Yahoo, tickers `.SA`), sem dependência nova. O screener de cotações em lote (ADR-23) é só dos
  EUA. Para a B3, `dados/valor_mercado.cotacoes_b3` faz UM download diário dos últimos dias para o lote inteiro: a barra
  de hoje dá o preço e a faixa do dia, a de antes dá o fechamento anterior. O resultado fica guardado por ativo por
  `COTACOES_TTL_S`, e o lote `b3` é tratado em `servicos_alertas._cotacoes`.
  - O preço é o NEGOCIADO (`auto_adjust=False`), como o do screener: o preço-alvo compara com o que a pessoa vê no home
    broker.
- **O ativo sabe a bolsa** (`ativos.Ativo`):
  - `eh_b3`, `fuso` (`America/Sao_Paulo`), `fechamento` (18h10) e `moeda` (`R$`);
  - `benchmark` = `^BVSP` (Ibovespa);
  - `tem_opcoes_listadas` = falso, porque o Yahoo não tem as opções da B3.
  - O fechamento de 18h10 tem folga: o pregão vai até 17h quando os EUA estão no horário de verão e até 18h fora dele, e a
    folga cobre os dois casos.
  - Consequências:
    - `precos.ultimo_fechamento` e `servicos._periodo_aberto` passam a usar o relógio da bolsa do ativo;
    - o gráfico intraday vem com o fuso de São Paulo;
    - data-ex e balanço ficam no dia de São Paulo. A meia-noite de São Paulo, vista de Nova York, cai no dia anterior, e
      o teste confere isso.
- **O que é só dos EUA não roda na B3** e vira um aviso, sem números falsos:
  - 13F (SEC);
  - FINRA e posição vendida;
  - VIX no índice de medo;
  - ETF de setor no pós-evento;
  - feriados da NYSE, vencimentos de opções e IPOs nos eventos.
  - FOMC e CPI continuam, porque mexem com todos os mercados.
- **Rastreador:** a B3 é um terceiro calendário (`barras_lote.calendario`). Ela não se mistura com Nova York num lote
  (feriados diferentes), e as velas de 4 h seguem o pregão de São Paulo (10h–14h e 14h até o fechamento).
- **Moeda na tela:** `moedaDe(ticker)` e `precoEm` em `util/formato.ts`, e o terceiro argumento de `dinheiro()`. Os
  e-mails dos alertas usam `config.moeda`.
  - **Posições** da carteira: os totais saem POR MOEDA (`posicoes_conta.porMoeda`), porque real e dólar não se somam sem
    câmbio. O peso de cada ativo é calculado dentro da mesma moeda.
  - **Gestão de risco:** o capital em R$ (`capital_brl`) fica separado do capital em US$.
- **Catálogo:**
  - tipo `b3` "Brasil (B3)" na barra do topo, com uma lista fixa revisada (`catalogo.B3`, `REVISADO_B3`): ações mais
    negociadas, ETFs e FIIs;
  - na busca do Yahoo, entra só a bolsa `SAO` com sufixo `.SA`;
  - `subtipo_b3` mostra ação, FII, ETF ou BDR. Só serve para exibir: nenhum cálculo depende dele.
- **Fica para a fase 2:**
  - Valor de mercado da B3 (a rota continua `TipoAtivo` sem `b3`, e a tela usa `TIPOS_VALOR`);
  - universo B3 no Rastreador;
  - dividendos de FII como renda;
  - Tesouro Direto;
  - opções da B3;
  - CVM/insiders na tela.
- **Limite conhecido:** a calibração estatística (análise gráfica, movimentos parecidos) continua usando o universo de
  ações dos EUA. Um ativo da B3 é comparado com aquela base.

### ADR-37 — Moedas (câmbio) (02/12/2026)
- **Pedido:** "Adicione as moedas também", logo depois da B3. Foi lido como CÂMBIO: um tipo "Moedas" no topo, como a B3.
  Converter a carteira inteira para uma moeda só é outro pedido: não foi feito e fica oferecido.
- **Fonte:** os pares do Yahoo ("USDBRL=X"; a forma curta "BRL=X" quer dizer USD/BRL), sem dependência nova.
  - Lista revisada (`catalogo.MOEDAS`, `REVISADO_MOEDAS`):
    - o real contra dólar, euro, libra, franco suíço, dólar canadense, iene e peso argentino;
    - os pares mais negociados do mundo;
    - o índice do dólar (DXY, `DX-Y.NYB`).
  - O CNY/BRL ficou fora porque o Yahoo tem buracos nele: 1 barra em 7 dias.
- **O par sabe o que é** (`ativos`):
  - `classe = "cambio"` (quoteType CURRENCY ou o sufixo "=X");
  - `moeda_cotacao`: o preço está na SEGUNDA moeda (USD/BRL em R$, EUR/USD em US$, USD/JPY em ¥). Índice = "" (pontos);
  - `casas_preco`: 4 casas; 3 se cotado em iene; 6 se a moeda-base vale centavos, como iene/real e peso/real;
  - dia em UTC, como a cripto, porque o Yahoo conta o dia do câmbio por Londres e UTC: `_periodo_aberto` e
    `ultimo_fechamento`;
  - 260 dias por ano (todos os dias úteis);
  - referência = índice do dólar;
  - custo padrão de 0,03% por lado (spread);
  - `normalizar("usdbrl")` vira "USDBRL=X".
  - A tela repete as mesmas regras em `util/formato.ts` (`moedaDe`, `casasCambio`, `precoEm`, `precoDe`, `rotuloTicker`
    "USD/BRL").
- **Sem volume na fonte:** o Yahoo manda volume 0 em toda barra de câmbio e do DXY.
  - `precos._padronizar` mantém essas barras (antes, todas eram descartadas e o par "não existia").
  - O que depende de volume responde 422 com um aviso único (`servicos._exigir_volume`): fluxo de capital, liquidez,
    mapa, regiões e o estudo delas. O squeeze também (não há posição vendida informada).
  - Nunca aparece um número feito de zeros.
  - O índice de medo fica com os componentes de preço (sem VIX nem fluxo).
  - Eventos: só FOMC e CPI. Câmbio não tem balanço nem dividendo, e NYSE, opções e IPOs são da bolsa.
- **Alertas:** cotação pelo download diário (o mesmo da B3, agora `valor_mercado.cotacoes_diarias`, lote `moedas`). O
  e-mail usa a moeda de cotação e as casas do par, e mostra "pts" para o DXY.
- **Rastreador:** o câmbio é o quarto calendário (`barras_lote.calendario` = "cambio"): 24 h nos dias úteis, 4 h em
  blocos UTC.
- **Posições:** os totais saem por moeda de cotação, ordenados US$, R$ e depois as outras.
- **Gestão de risco:** um capital para cada moeda (`outras`, além de US$ e R$).
- **Fora:** Valor de mercado (câmbio não tem), cotação PTAX do Banco Central, conversão da carteira para uma moeda,
  câmbio turismo.

### ADR-38 — Contexto do período na análise gráfica (03/12/2026)
- **Pedido:** "coloque a função de analisar o período do ano como um contexto; digamos 3/12/25 a 3/12/26 na NVIDIA se
  formou uma cunha ascendente que virou para baixo, mas ela já estava se formando desde antes".
- **O porquê:**
  - a leitura de agora olha só os ÚLTIMOS topos e fundos (8 pivôs), na escala fina (1,5 ATR);
  - ela só recebe as barras do período;
  - a cunha do ano (topos 211/236/243, fundos 164/189, 1º ponto em 29/10/25, uns 240 pregões) não cabia em nenhuma dessas
    três coisas.
- **Decisão:** uma segunda leitura, o CONTEXTO, ao lado da de agora (`padroes.contexto`, `servicos.contexto_do_periodo`):
  - **o mesmo molde, noutra escala:**
    - `Escala` multiplica o ATR de todas as tolerâncias (um "zoom out");
    - figuras de 1/4 a 2× o período;
    - sem bandeiras (figura curta por definição);
    - a escala fina é a de sempre (`ESCALA_FINA`; `classificar` = 1ª de `candidatas`), então a leitura de agora e a
      calibração não mudam;
  - **a escala sai do próprio período:**
    - é o menor limiar da grade (2 a 8 ATR) em que sobram até 4 topos e fundos dentro do período, porque aí a figura de
      4–5 pontos tem o tamanho dele e pega o que veio antes;
    - um número fixo ajustado à NVIDIA seria sobreajuste;
    - conferido em NVDA, SPY, AAPL, MSFT, BTC e PETR4 (1 ano) e no semanal de 5 anos;
  - **as barras de antes:**
    - um período a mais, das MESMAS barras do gráfico completo (`_historico`), para os pontos caírem em barras que o gráfico
      mostra;
    - 6m/1a no diário, 5a/10a no semanal;
    - o intraday fica fora, porque a fonte guarda pouco para trás;
  - **todas as candidatas:**
    - em cada pivô confirmado, todas as figuras que encaixam, e não só a 1ª. Os mesmos pontos podem ser um topo duplo E o
      fim de uma cunha maior;
    - cada conjunto de pontos vale da 1ª barra em que foi reconhecível;
    - a figura feita só de pontos de outra maior é detalhe e fica de fora.
- **Princípio 1 (nada de olhar o futuro):**
  - o reconhecimento só usa pivôs confirmados até a barra (o teste corta a série);
  - o rompimento conta do ÚLTIMO ponto da figura: é uma leitura em RETROSPECTO, e a tela diz isso;
  - "reconhecível em" mostra quando o último ponto se confirmou. Numa escala grande, isso pode ser depois do rompimento,
    e a tela escreve "em retrospecto, não como sinal na hora".
- **Princípio 2 (sessão 36 — corrigido):**
  - a proporção histórica é medida NESTA escala (`calibrar_contexto`), com a mesma conta da fina;
  - a régua é a mesma da figura (`ParamsContexto`): barreira de 2 ATR × fator e horizonte de 20 × fator² barras (no
    passeio aleatório, o tempo para andar d cresce com d²), a partir do reconhecimento;
  - eu tinha dito que os casos seriam poucos, mas o universo de 25 ações em 10 anos dá n de 15 a 110 por figura;
  - **nenhuma figura tem vantagem depois da correção.** Na cunha ascendente a 5 ATR, o preço subiu primeiro em 64% das
    vezes, contra 69% na taxa-base (n=84, q=0,90). A leitura clássica "de baixa" não se confirma.
- **Escala à mão (sessão 36):** o seletor oferece Automática ou 2–8 ATR. O tamanho do período vai de 25 em 25 barras,
  igual na leitura e na medida.
- **Rota própria (sessão 36):** `GET /api/ativos/{t}/contexto?periodo=&limiar=`. Trocar a escala não refaz a análise de
  agora, e a Agenda junta o contexto no bilhete.
- **1 hora (sessão 36):** o período de 1 mês usa as barras de 60 min (a fonte guarda ~2 anos). Em 5 e 15 min, aviso.
- **Tela:**
  - bloco "Contexto do período" acima de "Agora";
  - a figura escolhida aparece tracejada (traço longo), com pontos C1, C2… na tinta secundária e a marca "início do
    período"; o gráfico abre do 1º ponto até hoje;
  - o bilhete da Agenda ganhou a mesma seção.
- **Junto:**
  - cada reta nasce no seu 1º toque;
  - o ápice só aparece em figura que converge;
  - nível de rompimento negativo (megafone aberto) não é mostrado.

### ADR-39 — Medo × ganância por ativo na carteira e o alerta dos extremos (04/12/2026)
- **Pedido:** "adicione uma escala medo ganância por ativo na carteira do app. adicione um alerta para essa escala no
  medo extremo ou ganância extrema".
- **Qual índice:**
  - o DIÁRIO de cada fechamento só com os componentes que têm série (momentum, distância da máxima, volatilidade,
    fluxo, VIX ou Fear & Greed de cripto): `medo.serie_diaria`, a mesma linha do tempo da página do ativo;
  - o índice do topo daquela página soma a foto do dia das opções e do FINRA. Esse fica só lá:
    - baixaria a cadeia de opções de cada ativo a cada rodada do avaliador;
    - mudaria durante o pregão;
    - não tem série para dizer "entrou hoje";
  - o painel do ativo mostra os dois ("No fechamento de dd/mm: X") para não confundir.
- **Pregão aberto não entra** (`so_fechados`): o valor do dia só existe no fechamento, e o alerta não pisca para dentro
  e para fora do extremo.
- **Carteira:**
  - rota própria (`GET /api/carteiras/{cid}/medo`; princípio 6), e a tabela não espera por ela;
  - coluna com o número, a faixa por escrito (◆ no extremo), a variação de 5 pregões e a barra divergente compacta
    (mesmas faixas do painel; identidade pelo texto).
- **O número é truncado:** 24,6 aparece 24. Arredondado viraria "25" ao lado de "Medo extremo" (a borda é < 25), e o
  truncamento nunca faz o número atravessar uma borda.
- **Alerta (tipo 'medo'):**
  - avisa na ENTRADA no extremo (o dia anterior não estava nele). Avisar todo dia de extremo seria uma enxurrada: o
    extremo dura semanas;
  - sair e voltar = outro aviso;
  - lados: ambos (padrão), só medo extremo ou só ganância extrema;
  - um por ativo, ou '*', por carteira;
  - o aviso leva a data do dia em que entrou: com o app fechado nesse dia, ele sai na próxima conferência (até 7 dias);
  - só contam entradas depois de criar o alerta;
  - o aviso guarda o lado em `periodo` (25/76: a unicidade por dia separa os lados), o índice em `media` e o fechamento
    em `preco`.
- **E-mail:** categoria "Medo × ganância extremos". Quem já tinha escolhido os tipos não a ganha sozinho (consentimento
  por tipo, LGPD), nem o administrador; quem nunca escolheu recebe tudo.
- **Princípio 5:** o aviso descreve o humor ("entrou em medo extremo"); não diz para onde o preço vai.

### ADR-40 — Idioma da tela: português e inglês, por etapas (08/12/2026)
- **Pedido:** "adicione um botão próximo do tema do app trade para alterar a língua para inglês também". Escopo
  escolhido por ele: **por etapas**.
- **Desenho (sem dependência nova):**
  - `util/idioma.tsx`: provedor e `t(texto, vars)`;
  - a CHAVE é o próprio texto em português, então o código continua legível e o que ainda não tem tradução sai em
    português, sem quebrar;
  - `tt()` marca textos de listas de dados (como o `N_` do gettext), e a tela traduz com `t()` ao mostrar;
  - a escolha fica no navegador (`analisegrafica-idioma`) e muda o `<html lang>`;
  - os botões PT/EN ficam logo abaixo do Tema.
- **Garantia:** `testes/idioma.test.mjs` (no `npm run teste`) confere que todo `t()`/`tt()` tem inglês, que nenhuma
  tradução está vazia e que as variáveis `{x}` são as mesmas nos dois idiomas.
- **Etapa 1 (sessão 37):** a moldura do app (barra lateral, topo e busca, tipos de ativo, títulos das áreas e abas,
  aviso do 2º fator, carteiras com abas e vistas, bilhetes e rodapé).
- **Fora, por ora:**
  - o conteúdo dos painéis de cada área (etapas seguintes, área por área);
  - os textos que o SERVIDOR escreve (notas, explicações das análises);
  - o conteúdo dos bilhetes, que são documentos em português.
- **Alternativas que ficaram de fora:** chaves abstratas (`nav.ativo`), que tornam o código ilegível e exigem trocar
  tudo de uma vez, e bibliotecas de i18n, que seriam dependência nova.
- **Etapa 2 (sessão 38):**
  - a Visão geral do ativo: cabeçalho, Capital, Medo, Risco e o painel novo do estudo dos extremos (ADR-41);
  - as peças comuns a todos os painéis: "Carregando…", erro de consulta, "Ver tabela", gráficos (rótulos, resumo para
    leitor de tela, tabela dos números) e a tela de erro (`LimiteErro`, com um componente de função para usar o gancho);
  - os rótulos dos períodos (`ROTULO`) marcados com `tt()` no contrato;
  - `Traduzir` (o tipo do `t`) para funções que montam texto fora de componente (`linhas(t, …)` do Capital);
  - uma nota do servidor pode ser chave do dicionário quando a tela a mostra inteira (`NOTA_ESTUDO_MEDO`): um teste em
    Python confere que o texto de lá continua IGUAL à chave daqui.
  - Continuam em português: os textos do servidor (leituras, métodos, nomes dos componentes do medo) e os números,
    que seguem o formato pt-BR.

### ADR-41 — O que aconteceu depois das entradas em medo ou ganância extremos (08/12/2026)
- **Pedido:** oferecido na sessão 36 e feito na 38 ("realize as pendências que não necessitam exclusivamente de mim").
- **Medida (princípio 2):** `medo.estudo_extremos` (puro):
  - caso = o FECHAMENTO do dia em que o índice diário entrou no extremo (`entradas_em_extremo`); o índice desse dia só
    usa dados até esse fechamento, então entrar nele não olha o futuro;
  - retorno = o fechamento 5, 20 e 60 pregões depois; base = o mesmo retorno a partir de QUALQUER dia com índice;
  - no mesmo ativo, janelas sem sobrepor (uma entrada a cada horizonte); com vários ativos, no máximo 3 casos por semana
    (sorteio fixo), para um pânico geral não virar casos "independentes";
  - Mann-Whitney bilateral contra a base, q de Benjamini-Hochberg entre as 6 células e a diferença de "subiu" com o mesmo
    sinal nas duas metades do período; menos de 20 casos: a célula só descreve.
- **Onde:** painel próprio na Visão geral (o ativo) e, no formulário do alerta de medo, os ativos da carteira JUNTOS
  (só calcula quando a pessoa abre). Rotas `/api/ativos/{t}/medo/estudo` e `/api/carteiras/{id}/medo/estudo`.
- **Resultado com dados reais (08/12/2026):** NVDA, MSFT e BTC sozinhos e os três juntos — NENHUMA célula com vantagem
  (q ≥ 0,33). A tela diz "sem vantagem" e mostra os números e os casos.

### ADR-42 — Códigos de recuperação e segundo fator obrigatório para o admin (16/12/2026)
- **Pedido:** "Ponho códigos de recuperação no app, e o segundo fator obrigatório para o admin de lá? … sim para as duas"
  (16/12/2026). Até a sessão 39 o 2º fator era opcional para todos e sem códigos: quem perdia o celular dependia de outro
  admin (ou de mexer no banco).
- **Códigos (`acesso/recuperacao.py`):** 10 por conta, 120 bits cada (base32 minúscula, 6 grupos de 4), gerados ao ativar
  o aplicativo. No banco (tabela `codigos_recuperacao`) só o HMAC-SHA256 de `id:código` com chave própria cifrada pelo DPAPI
  (`chave-recuperacao.dpapi`, junto com o banco e nas cópias de segurança). Uso único pelo `UPDATE … WHERE usado_em IS
  NULL` (só um pedido concorrente passa — o teste dispara 8 ao mesmo tempo). A tela mostra os códigos UMA vez.
- **Login:** o campo do código aceita o do aplicativo OU um de recuperação (`parece_codigo`); erro conta no mesmo limite
  de tentativas; auditoria `codigo_recuperacao_usado` com quantos restam, e a tela avisa quantos restam.
- **Obrigatório para o admin:** admin sem 2º fator vira PENDÊNCIA (como a senha provisória): a sessão só alcança
  `PENDENCIA_LIBERA` (inclui `totp/iniciar`, `totp/confirmar`, `segundo-fator`); o resto responde 403 `pendencia_2fa`.
  O admin não desativa (só troca de celular, que pede a senha). Cliente continua opcional.
- **Saídas:** gerar códigos novos (senha + código; os antigos deixam de valer); o admin zera o 2º fator de OUTRA conta
  (`POST /api/admin/usuarios/{id}/segundo-fator/zerar`, derruba as sessões); o único admin sem celular nem códigos usa a
  linha de comando no próprio computador: `python -m analisegrafica zerar-segundo-fator EMAIL` (entra só com a senha e cai no
  cadastro de novo).
- **Guia por conta (mesmo pedido):** a marca "já viu o guia" saiu do navegador e foi para a conta (`usuarios.guia_visto_em`,
  `POST /api/conta/guia`).

### ADR-43 — Apresentação antes da entrada (20/12/2026)
- **Pedido:** "uma atualização de design, onde tem uma apresentação com um site, com motion, … no início deles", em formato
  de mini-site e "toda vez que o app abrir"; "como um designer faz, … com todo o motion" e o texto sem ficar simplista.
- **Onde:** `web/src/funcionalidades/apresentacao/` (`Apresentacao.tsx` + `apresentacao.css`, tudo com o prefixo `.ap-`).
  `App` começa com `apresentacao = true` e só depois cai na entrada; a consulta da sessão já corre por trás. A sessão que
  cai depois volta para a ENTRADA, não para a apresentação. Entrar troca de tela com View Transition (`trocarComTransicao`,
  `flushSync`); sem suporte ou com "reduzir movimento", troca direto.
- **Conteúdo:** só fatos publicados (README, `defesa_tecnica.md`, `funcionalidades.md`, bilhetes 03 e 05): 2 de 75 figuras,
  as 6 aparentes sem correção, IFR 2 p 0,036 → q 0,90, AUC 0,51. Toda ilustração com número diz "dados de demonstração"
  (saldos fictícios nas 7 janelas, o 62 do medo). Nenhuma captura de tela (as de `docs/imagens/` são da cópia pública).
- **Movimento sem dependência:** CSS + Web Animations. As correntes são `translateX` em SVG (compositor), paradas fora da
  tela e com a aba escondida; o mergulho do peixe pequeno é um WAAPI com uma curva por trecho; o cardume e os números são estados
  por rolagem (IntersectionObserver). `prefers-reduced-motion` desliga laços, mergulho e transições (tudo já pousado).
- **Fonte:** Archivo variável (SIL OFL 1.1, `fontes/OFL.txt`), recorte latino de 90 kB servido pelo próprio app (a CSP só
  aceita `font-src 'self'`) e pré-carregado no `index.html` (sem isso o título trocava de largura no meio da abertura).
  O eixo de largura acompanha o prazo: 1 dia estreito (62%) a 10 anos largo (125%). O resto do app segue na fonte do sistema.
- **Marca:** `MARCA` no topo do componente (e o rodapé) é o que a cópia pública troca.
- *Movimento e fonte substituídos pelo ADR-44 (sessão 45).*

### ADR-44 — O mar da apresentação em WebGL, fontes de texto e movimento mais fluido (20/12/2026)
- **Pedido:** "Deixe mais fluido, coloque fontes mais profissionais, o mar que vc quis representar no analisegrafica ficou muito
  simples deixe o mais realista para o design."
- **O mar (`mar.ts`):** um shader de tela cheia em WebGL 1, sem biblioteca. A cor da água vem da absorção por canal
  (`exp(-k·z)`, o vermelho some primeiro), com a superfície vista de baixo, raios de luz, partículas em quatro distâncias,
  cáusticas e vinheta. O tubarão e o peixe pequeno são uma textura desenhada pelo `Path2D` (`formas.ts`: o canal R é o tubarão,
  o G a app, o B a sombra e o A a cobertura) e iluminada no shader: o dorso pega a luz, a barriga clara fica na sombra, o
  rabo balança por distorção da textura e a distância vira neblina. As partículas de cada profundidade correm na direção do
  saldo de DEMONSTRAÇÃO da janela da régua (direita = comprador). A legenda diz isso e diz "dados de demonstração".
- **Custo e falhas:** `mar.ts` e a própria apresentação são pedaços carregados sob demanda (`import()` e `React.lazy`), e o
  pacote principal ficou abaixo do aviso de 500 kB. `trocarComTransicao` mudou para `transicao.ts`, porque o `App` só precisa
  dela. A tela usa no máximo 1,5 de densidade e 1,9 milhão de pixels. O laço `requestAnimationFrame` para fora da tela e com
  a aba escondida. Sem WebGL, ou se o contexto cair, a tela mostra a versão parada (gradiente em CSS + o tubarão em SVG).
  `destruir()` não chama `loseContext`, porque o StrictMode monta duas vezes. Com "reduzir movimento", o mar desenha um
  quadro parado e nenhuma animação roda.
- **Fluidez:** a profundidade da rolagem e o ponteiro chegam por interpolação. As barras e as entradas usam uma mola
  amortecida em `linear()` (ζ 0,78). As seções surgem por animação ligada à rolagem (`animation-timeline: view()`, dentro de
  `@supports`), e o título entra por palavra (WAAPI). A barra do topo tem três estados: transparente no topo, vidro escuro
  quando há água por baixo dela (o herói, a correção e o fecho) e papel sobre as seções claras. Um IntersectionObserver
  cuida disso, observando a faixa da própria barra.
- **Fontes:** Source Serif 4 nos títulos (variável, opsz 8–60, peso 200–900, 122 kB) e Libre Franklin no texto (peso 100–900,
  29 kB; a gótica das páginas de jornal e de finanças). As duas são SIL OFL 1.1, em recorte latino do Google Fonts sem
  modificação, com as licenças em `fontes/OFL-*.txt`. A IBM Plex Sans entrou e saiu na mesma sessão: a skill impeccable a
  lista entre as fontes-padrão de interface gerada, que não dizem nada sobre o produto.
  São servidas pelo próprio app (a CSP só aceita `font-src 'self'`) e pré-carregadas no `index.html`. A Archivo saiu, e o
  resto do app segue na fonte do sistema.
- **Índice dos instrumentos sem número:** os "01"…"06" saíram, porque a ordem não diz nada (regra de acabamento da
  impeccable).
- **Texto:** palavras de 1–2 letras ficam presas à seguinte por espaço sem quebra (`amarrar`), para nenhuma linha terminar
  em "o" ou "e". Os nomes do quadro de mercados usam `overflow: clip`, porque `hidden` tirava a nota da linha de base.

### ADR-45 — Mundo e inflação, mapa de relações e carteira simulada (23/12/2026)

**Contexto.** O usuário pediu, em 20 e 23/12, as funções de um terminal de código aberto que ele achou, inclusive as de
fora do escopo, com o aviso de que são ferramenta e não indicação de investimento. A licença de lá (AGPL) não permite
copiar para um projeto MIT.

**Decisão.** Só as IDEIAS entram, com código próprio, dados com a própria licença e nenhuma dependência nova.
- **Risco geopolítico:** índice GPR diário (`dados/gpr.py`, formato Stata porque o pandas já lê), média de 30 dias contra
  os 10 anos anteriores (`analise/geopolitica.py`). Não vira sinal: a fonte revisa dias passados.
- **Inflação e juro real:** IPCA e IGP-M (SGS), CPI (FRED), juro real contra a inflação que já passou
  (`analise/inflacao.py`). Mês sem dado fica vazio.
- **Mapa de relações** da carteira: correlação dos retornos, agrupamento e árvore de ligações
  (`analise/mapa_relacoes.py`). O "fechamento" diário dos pares "=X" do Yahoo é o do começo do dia; o mapa corrige.
- **Carteira simulada:** dinheiro fictício, preço de agora, data de hoje, sem alavancagem; só no navegador, como as
  posições (`carteira/simulada_conta.ts`).
- **Macro:** Brent, gás, prata, soja, milho, café, açúcar e frete marítimo. **Rastreador:** quatro regras públicas.

**Ficou fora.** Mercados de previsão (Polymarket, Kalshi): bloqueados no Brasil por ordem do governo desde abril de 2026,
e o app não contorna bloqueio. Corretora ao vivo: regra do projeto. Mineração de fatores por aprendizado de máquina: contraria o
princípio 2. Explicação por IA: pede chave paga e dependência nova, e espera a decisão do usuário.

### ADR-46 — Importar as operações da B3 no navegador (25/12/2026)

**Contexto.** As Posições só aceitavam uma operação por vez. Quem tem anos de bolsa não digita centenas de linhas, e a sincronização com a B3 é o que
os concorrentes brasileiros mais anunciam. A ligação automática com a B3 é para empresa contratada e mandaria os dados do cliente pelo nosso servidor.

**Decisão.** O cliente baixa o arquivo *Negociação* (Excel) na Área do Investidor e o app o lê **no navegador**, sem biblioteca: `importar_b3.ts` abre o zip
com o `DecompressionStream` do navegador e lê só a tabela de textos e a primeira planilha. Quantidade e preço pago continuam fora do servidor (sessão 23).

- **Reimportar não duplica:** o código de cada operação é feito dos dados dela e da ordem entre as iguais do mesmo dia. Duas compras iguais são duas.
- **O que não entra aparece na tela com o motivo:** opção, termo, futuro, recibo e linha ilegível. Nunca some em silêncio.
- **No mesmo dia, a compra vai antes da venda:** o arquivo não traz a hora, e a ordem contrária faria a venda parecer maior do que a posição.
- **Limites de tamanho** no arquivo, no que ele vira ao abrir e nas linhas: um zip pequeno pode crescer até travar a aba.
- **Vendas por mês sem imposto:** isenção, alíquota e compensação dependem do tipo do ativo e da regra do ano. O app mostra os fatos e diz isso.

**Consequências.** Desdobramento, grupamento, bonificação e taxas não vêm nesse arquivo; a tela avisa. As colunas foram conferidas em dois projetos abertos
(`guilhermecgs/ir` e `matheusmongarde/carteirada`), sem copiar código, e **ainda não num arquivo de verdade**.

### ADR-47 — O fechamento diário do câmbio no dia certo (26/12/2026)

**Contexto.** Nos pares do Yahoo ("USDBRL=X"), o "Close" das barras diárias passadas é o preço do começo do dia, e não o do fim. Desde a sessão 49 só o mapa de
relações corrigia isso. O resto do app lia o câmbio um dia atrasado: a comparação de ativos, o beta, as médias, os setups, a variação do dia na carteira e o
fechamento de ontem nos alertas.

**Decisão.** A correção fica na origem, em `dados/cambio.py`, e vale para todo mundo que lê o diário:

- **O fechamento de um dia é a abertura do seguinte.** Contra as velas de 1 hora, em dois meses, o erro mediano caiu de 45,9 para 3,3 pontos-base no USD/BRL, de 26,6
  para 3,0 no EUR/USD e de 16,7 para 1,8 no USD/JPY.
- **A última barra usa o preço mais recente das velas de 1 hora.** Se ele não vier, a barra sai. O "Close" dela não serve de reserva: não dá para saber se é o preço
  de agora ou o do começo do dia.
- **A semana e o mês são refeitos do diário corrigido,** sem pedir outra coisa ao Yahoo.
- **O índice do dólar (DX-Y.NYB) não muda:** ele vem certo da fonte.
- **O que estava guardado com o fechamento errado não é usado:** as chaves do cache dos pares mudaram de nome.

**Consequências.** A relação do USD/BRL com ITUB4 no último ano passou de 0,03 para −0,68, e a do EUR/USD com o FXE, de −0,04 para 0,89. O segundo é a prova: o FXE é
um fundo que guarda euros. Cada leitura do câmbio faz um pedido a mais ao Yahoo, guardado por 2 minutos. Setups e médias do câmbio dão números diferentes dos de antes.

## Onde mexer para…

| Quero… | Arquivo |
|---|---|
| uma nova figura gráfica | `analisegrafica/analise/padroes.py` → `classificar()` + `NOMES`/`VIES_CLASSICO` (a calibração pega sozinha) |
| um novo componente do medo | `analisegrafica/analise/medo.py` → `componentes()` (+ `series_historicas` se tiver histórico) |
| uma nova fonte de eventos | `analisegrafica/dados/eventos.py` → função nova + entrada em `proximos()` |
| mudar os gestores 13F | `analisegrafica/dados/terceiros/filers_13f.json` |
| um novo painel | rota em `api/rotas.py` → caso de uso em `api/servicos.py` → tipo em `web/src/api/tipos.ts` → hook em `cliente.ts` → componente em `web/src/funcionalidades/` |
| uma rota nova | declare `dependencies=[papel("usuario"|"admin"|"publico")]` (api/papeis.py) e, se for de admin, o prefixo em `acesso/politica.py` |
| uma rota que ALTERA algo | `dependencies=[Depends(exigir_app)]` na rota + `enviar()` no `cliente.ts` (manda `X-Analise-App`) |
| uma nova ferramenta de segurança | `analisegrafica/dados/seguranca.py` → função que devolve `_r(...)` + entrada em `AUTOMATICAS`/`NOMES` |
| uma nova frequência de agenda | `analisegrafica/agenda.py` → `proxima_execucao` + `validar` + `descrever` (e um teste de calendário) |
| um novo setup | `analisegrafica/analise/setups.py` → entrada em `CATALOGO` (regra em texto; `test_backtest_nao_olha_o_futuro` cobre sozinho) |
| um novo indicador/operando | `analisegrafica/analise/indicadores.py` (simétrico ao espelho!) + `OPERANDOS` e `Precos.base` em `regras.py` + caso em `test_espelho_da_venda` |
| um novo padrão de candle | `analisegrafica/analise/regras.py` → `PADROES` + `_padrao()` |
| uma ferramenta nova no gráfico | `web/src/funcionalidades/grafico/BarraFerramentas.tsx` (botão) + `AbaGrafico.tsx` (estado/efeito); desenho no canvas em `primitivas.ts` |
| uma predefinição de RSI | `analisegrafica/analise/rsi.py` → `PRESETS` (e `test_presets_validos` cobre) |
| uma medida de liquidez | `analisegrafica/analise/liquidez.py` → `medidas()` + coluna em `AbaLiquidez.tsx` |
| regras das regiões de liquidez | `analisegrafica/analise/regioes_liquidez.py` → constantes no topo (`N_FAIXAS`, `PROEMINENCIA_MIN`, `VAZIO_FRACAO`, `K_ATR`, `HORIZONTE`); janelas também em `acesso/alertas.JANELAS_REGIAO` (o teste confere) |
| regras dos topos e fundos iguais | `analisegrafica/analise/topos_fundos_iguais.py` → `PIVO_K`, `TOL_ATR`, `MIN_SEP` (o desfecho e a correção vêm de `regioes_liquidez`) |
| regras do livro no tempo | `analisegrafica/config_cripto.py` → `LIVRO_TEMPO_S`, `RETER_LIVRO_DIAS`, `FORTE_MULT`, `PERSISTE_MIN`, `MEDIDO_MIN`, `DIST_VIZINHOS` |
| regras da gestão de risco | `analisegrafica/analise/gestao_risco.py` (`STOPS_ATR`, `ALVOS_R`, `HORIZONTE`); calculadora e dicas em `web/src/funcionalidades/gestao/AbaGestaoRisco.tsx` |
| envio por e-mail (servidor, TLS, texto do e-mail) | `analisegrafica/email_envio.py`; o gatilho é `agenda._enviar_por_email` |
| alertas por e-mail (quem recebe, texto, fila, espera após falha) | `analisegrafica/alertas_email.py`; gatilhos: `api/servicos_alertas.Avaliador._laco` e `__main__._alertas_com_o_app_fechado` |
| a escolha de cada pessoa (ligar, tipos, código, limites) | `analisegrafica/acesso/preferencias_email.py`; rotas `/api/conta/alertas-email*`; tela `alertas/EmailAlertas.tsx` |
| alerta de preço-alvo (quando conta, uma vez, religar) | `analise/alertas_media.alvo_atingido`, `acesso/alertas.criar_preco/disparar_preco`, `api/servicos_alertas._avaliar_preco`; tela `FormPreco` em `alertas/AlertasMedia.tsx` |
| um texto em inglês (ou traduzir uma tela) | marque com `t("texto")` (ou `tt()` em listas) e ponha a tradução em `web/src/util/idioma_en.ts`; o `npm run teste` acusa o que faltar |
| medo × ganância da carteira e do alerta (bordas, dias de tolerância) | `analisegrafica/analise/medo.py` → `MEDO_EXTREMO`, `GANANCIA_EXTREMA`, `serie_diaria`, `entradas_em_extremo`; `api/servicos_alertas.DIAS_ATRAS_MEDO` |
| regras do contexto do período (escala, quantos pontos, tamanho) | `analisegrafica/analise/padroes.py` → `CONTEXTO_LIMIARES`, `CONTEXTO_PIVOS_NO_PERIODO`, `CONTEXTO_MAX_FIGURAS` e a `Escala` em `contexto()`; períodos com contexto em `servicos.INTERVALO_CONTEXTO` |
| regras dos movimentos parecidos | `analisegrafica/analise/analogos.py` → `JANELA`, `K`, `MAX_POR_SEMANA`, `N_VALIDACAO`, `AUC_MIN` (mude `VERSAO` para refazer a validação); ativos extras em `servicos.EXTRA_ANALOGOS` |
| uma condição pronta do relatório | `analisegrafica/analise/relatorio_carteira.CONDICOES` (+ `PADRAO`) e `PRONTAS` em `RelatorioCarteira.tsx` |
| um novo tipo de alerta da carteira | `acesso/alertas.py` (`TIPOS`, `COMO`, `validar`) + `api/servicos_alertas._medir` + textos em `AlertasMedia.tsx` (`FRASE`, `CURTO`) |
| uma corretora de livro de ofertas | `analisegrafica/dados/livro.py` → função + entrada em `FONTES` (e o host em `dados/seguranca.FONTES`) |
| uma função ou série na linguagem do Rastreador | `analisegrafica/analise/formula.py` → `FUNCOES` (tipos dos argumentos + aquecimento) ou `SERIES`/`SINONIMOS`; `ALIAS_FUNCOES` para a grafia em inglês; `test_nada_olha_o_futuro` cobre |
| uma fórmula pronta do Rastreador | `analisegrafica/analise/rastreador.PRONTOS` (o teste da rota compila todas) |
| tamanho dos universos do Rastreador | `api/servicos_rastreador.TAMANHO`; períodos e validade das barras em `dados/barras_lote.INTERVALOS` |
| uma peça da Tendência macro | `analisegrafica/analise/tendencia_macro.CATALOGO` (grupo, fonte yahoo/fred/defillama/razao, unidade, lado no risco) |
| risco geopolítico, inflação e juro real | `dados/gpr.py`, `analise/geopolitica.py` (`JANELA`, `FAIXAS`) e `analise/inflacao.py`; rotas em `api/servicos_mundo.py`; tela `mundo/AbaMundo.tsx` |
| mapa de relações da carteira | `analise/mapa_relacoes.py` (`CORTE_GRUPO`, `PERIODOS`); tela `carteira/MapaRelacoes.tsx` |
| carteira simulada | `carteira/simulada_conta.ts` (+ `web/testes/simulada.test.mjs`) e `Simulada.tsx`; nada vai ao servidor |
| recálculo de fundo / teto de memória do cache em memória | `api/servicos.py` → `FUNDO_SIMULTANEOS`, `MAX_CHAVES_PADRAO`, `memo_ttl(..., max_chaves=)` |
| cor de TEXTO de alta/baixa/compra/venda | `web/src/estilo/tokens.css` → `--*-texto` (os sem sufixo são de preenchimento); confira 4,5:1 nos dois temas |
| teclado num grupo de abas ou ferramentas | `teclasDeGrupo(seletor, ativar)` em `componentes/base.tsx` no `onKeyDown` do contêiner (+ `tabIndex` móvel nas abas) |
| níveis de suporte e resistência (swing, tolerância, quantos) | `analise/suporte_resistencia.py` → `PIVO_K`, `TOL_ATR`, `MAX_NIVEIS` |
| a conta das posições da carteira | `web/src/funcionalidades/carteira/posicoes_conta.ts` (+ `web/testes/posicoes.test.mjs`, `npm run teste`) |
| um tipo de evento no pós-evento | `analisegrafica/dados/eventos.py` → `passados()` + texto em `analise/pos_evento._o_que_foi()` + letra em `LateralEventos.SIGLA` |
| a lista "Brasil (B3)" do topo | `analisegrafica/dados/catalogo.B3` (+ `REVISADO_B3`); subtipo em `catalogo.subtipo_b3` |
| o fechamento diário do câmbio | `analisegrafica/dados/cambio.py` (`corrigir`, `ultimos`); quem lê o diário de um par passa por ele |
| a lista "Moedas" do topo | `analisegrafica/dados/catalogo.MOEDAS` (+ `REVISADO_MOEDAS`); símbolos e casas em `ativos.SIMBOLOS`/`casas_preco` e, na tela, `util/formato.ts` (os dois iguais) |
| o que muda quando o ativo é da B3 (fuso, fechamento, referência, moeda) | `analisegrafica/ativos.Ativo` (`eh_b3`, `fuso`, `fechamento`, `moeda`, `benchmark`); na tela, `moedaDe`/`precoEm` em `web/src/util/formato.ts` |
| o segundo fator e os códigos de recuperação (quantos, formato, quem é obrigado) | `analisegrafica/acesso/recuperacao.py` (`QUANTOS`, `novo_codigo`) e `contas.precisa_2fa`; tela `web/src/funcionalidades/acesso/SegundoFator.tsx` |
| a apresentação (textos, números de demonstração, movimento) | `web/src/funcionalidades/apresentacao/Apresentacao.tsx` → `CAMADAS`, `PASSOS`, `INSTRUMENTOS`, `MERCADOS`, `REGRAS`, `MARCA`; estilo e movimento em `apresentacao.css` (prefixo `.ap-`); textos novos com a tradução em `idioma_en.ts` |
| o mar da apresentação (água, luz, tubarão, onde ele fica) | `apresentacao/mar.ts` (o shader e a textura); as formas em `formas.ts`; posição e tamanho do tubarão em `animarMar` (`Apresentacao.tsx`) e, sem WebGL, `.ap-mar-parado` no CSS |
