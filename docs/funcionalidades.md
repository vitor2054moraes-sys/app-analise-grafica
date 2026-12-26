# Análise Gráfica — funcionalidades em detalhe

Visão geral, destaques técnicos e como rodar: [README](../README.md). Aqui está o detalhe de cada tela, dos métodos e dos achados.

Ferramenta para **rastrear entradas e saídas de grande capital** em ações dos EUA e cripto,
identificar **que tipo de operação** foi feita e **quando** (horário, duração, momento
do pregão), medir **onde a força da tendência começa a se esgotar** e dizer, com
estatística honesta, **qual a chance de reversão** — incluindo se as **notícias
interferiram ou não** no preço.

**Não é recomendação de investimento.** É um instrumento de leitura de fluxo e de
estatística. O lado comprador/vendedor é *estimado* a partir de barras de preço/volume,
não do livro de ofertas.

Escopo: **ações/ETFs dos EUA, cripto, a B3 e moedas (câmbio)**.
- A cripto entrou em 15/11/2026.
- A B3 voltou em 02/12/2026, a pedido ("coloque investimentos da B3 no app"). Ações, FIIs, ETFs e BDRs aparecem no tipo
  **"Brasil (B3)"** do topo, na busca, na área Ativo (fuso de São Paulo e Ibovespa como referência), nas carteiras e nos
  alertas. Os preços ficam em **R$**, e as posições da carteira somam cada moeda à parte.
- O Valor de mercado da B3, os dividendos de FII e o Tesouro Direto ficam para a fase 2 (ver ADR-36).
- As moedas entraram em 02/12/2026 ("Adicione as moedas também"). O tipo **"Moedas"** traz 15 pares de câmbio e o índice do
  dólar.
  - Cada par tem preço na moeda de cotação (USD/BRL em R$, EUR/USD em US$) e 4 casas.
  - Funcionam gráfico, RSI, setups, análise gráfica, gestão de risco, carteiras e alertas.
  - A fonte não tem volume de câmbio, então o fluxo de capital e a liquidez mostram um aviso (ver ADR-37).

---

## O app (desde 15/11/2026)

**Atalho "Análise Gráfica"** na Área de Trabalho e no Menu Iniciar (abre sem janela de
terminal; clicar de novo com o app aberto só reabre o navegador; log com rotação em `%LOCALAPPDATA%\AnaliseGrafica\logs`). Para
recriar ou remover o atalho: `.\criar_atalho.ps1` / `.\criar_atalho.ps1 -Remover`. Com o log no terminal:

```powershell
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1     # abre http://127.0.0.1:8765
```

| Aba / caixa | O que mostra |
|---|---|
| **Navegação** (desde 19/11/2026, sessão 10) | Desde 08/12/2026, **PT/EN** logo abaixo do Tema: a moldura do app (barra lateral, topo, áreas, abas, carteiras, bilhetes) em inglês; o resto chega por etapas. **Barra lateral fixa** (vira gaveta pelo ☰ em tela estreita) organizada pelo que você está olhando: **Ativo** (mostra o ticker aberto) → abas *Visão geral · Gráfico · RSI · Liquidez · Setups*; **Mercado** → abas *Valor de mercado* (a aba inicial; usa a largura inteira da janela e tem “Tela cheia”) *· Rastreador · Tendência macro · Radar de capital · Cripto on-chain (SOPR) · Cripto ao vivo*; **Carteiras** → uma aba por carteira. Para o administrador, o grupo **Administração** (Agenda, Bilhetes, Administração). No pé da barra: Configurações e segurança, Tema, **Conta e detalhes** e Sair. Cada área lembra a última aba usada |
| **Topo** (desde 19/11/2026) | Busca com sugestões e os **tipos de ativo — Ações, Criptos, REITs, ETFs e Renda fixa**: clicar num tipo mostra os **maiores** daquele tipo (com preço, variação e minigráfico) e, com o tipo marcado, **a busca só mostra ativos daquele tipo**. Escolher um ativo leva à área Ativo |
| **Carteiras** (várias desde 19/11/2026) | Quantas carteiras quiser (até 20, com até 60 ativos cada), **cada uma com o nome que você der**. Criar, renomear, apagar, pôr e tirar ativos pela busca ou pela **☆ do cabeçalho do ativo**. Por ativo: preço, **dia, semana, 1 mês, 1 ano**, minigráfico e, desde 04/12/2026, o **medo × ganância** (o índice de cada fechamento, de 0 = medo extremo a 100 = ganância extrema, com a faixa, a variação de 5 pregões e uma barra compacta); filtro por tipo. Nos alertas da carteira, desde 04/12/2026, **medo × ganância extremos**: avisa quando o índice do ativo ENTRA em medo extremo (abaixo de 25) ou ganância extrema (76 ou mais) — os dois, ou só um. Cada usuário vê só as suas. **Relatório de condições** (desde 20/11/2026): para cada ativo, o que vale hoje (abaixo da média de 200, de 56 ou de 21 — desde 25/11/2026 — ou, se escolher, de 50; RSI abaixo de 30 ou acima de 70, 20%+ abaixo da máxima de 1 ano, ou condições suas na linguagem do Laboratório), **o que mudou** desde ontem / a semana / o mês passado e **o que aconteceu depois** dessas condições no passado do próprio ativo (20 e 60 pregões: quantas vezes subiu e a queda no caminho, contra um dia qualquer, com correção para todos os testes); risco da carteira (retorno, volatilidade, queda máxima, **apostas independentes**); eventos dos próximos 7 dias; baixar em .md. O administrador **agenda** o relatório (diário, semanal, mensal): chega em Bilhetes → Carteiras e fica só neste computador. Nunca diz compre/venda |
| **Mercado → Cripto on-chain (SOPR)** (desde 19/11/2026) | Lucro ou prejuízo de quem moveu bitcoins (**SOPR, STH-SOPR e LTH-SOPR** — modelo pronto da BGeometrics), com o preço do BTC em cima, a leitura de hoje e o que aconteceu depois de cada cruzamento do 1, contra o acaso |
| **Caixa de eventos** (topo) | Aparece quando há evento em até **30 dias**, com **contagem regressiva**: balanço (data, horário, LPA esperado), data-ex e pagamento de dividendo, fim de lockup pós-IPO, IPOs previstos (Nasdaq), FOMC, CPI, feriados NYSE, vencimento de opções; em cripto, vencimentos CME/Deribit e halving |
| **Visão geral → Para onde o capital está indo** | Saldo comprador − vendedor nos períodos **10a, 5a, 1a, 6m, 1m, 1s, 1d** (BVC), capital institucional declarado (**13F** de 23 gestores ativos: ações detidas, quem entrou/saiu) ou, em cripto, fluxo dos **ETFs à vista**; grandes negócios intraday |
| **Visão geral → Medo do mercado sobre o ativo** | Índice 0–100 (medo extremo → ganância extrema) com cada componente à mostra: momentum, distância da máxima, volatilidade, fluxo, vol. implícita ÷ realizada, put/call, venda a descoberto, VIX e sua estrutura; em cripto, Fear & Greed e DVOL. Histórico de 1 ano |
| **Visão geral → Risco × retorno** | Retorno, CAGR, volatilidade, Sharpe, Sortino, queda máxima, Calmar, VaR/CVaR, beta e correlação nos 7 períodos; dispersão contra S&P 500, Nasdaq, ouro, Tesouro e BTC; gráfico de drawdown |
| **Gráfico** | Velas do **TradingView Lightweight Charts** com volume e médias. Barra inferior **"Análise gráfica"**: reconhece cunhas, triângulos, OCO, topo/fundo duplo, canais, retângulo, alargamento e bandeiras, desenha como a figura está sendo construída (pontos 1, 2, 3…, linhas, níveis de rompimento, alvo clássico) e mostra a **proporção histórica de subida × descida** contra a taxa-base. Desde 03/12/2026, **Contexto do período** (desde 04/12/2026 com a proporção histórica medida nessa escala, a escala escolhida à mão e também no gráfico de 1 hora): as figuras GRANDES que atravessam o período (o ano, no diário), inclusive as que começaram ANTES dele — o cálculo usa também um período de barras anterior; escolher uma desenha a figura tracejada (pontos C1, C2…) e abre o gráfico do 1º ponto até hoje; é leitura em retrospecto (diz quando a figura ficou reconhecível), sem proporção medida nessa escala. Desde 26/11/2026, **📚 Referências**: cada figura lista de qual ativo e de quando veio cada caso (tempo gráfico, o que aconteceu depois, *abrir* no trecho), e **Movimentos parecidos em outros ativos** procura as últimas 40 barras (em ATRs) em todo o histórico do universo (ações da calibração + 10 ETFs; criptos) e no passado do próprio ativo, com mini gráfico de cada parecido e o que veio depois — contra a taxa-base e com **validação fora da amostra** (300 datas: AUC 0,51 em ações e cripto no diário, 0,46 no semanal → sem vantagem). Com a análise ativa, a barra mostra **"Sair da análise gráfica"**. Desde 18/11/2026, recursos do TradingView (inclusive os pagos): **comparar** com outro ativo (linha sobreposta em % e painel que mede se os **retornos** andam juntos: correlação, beta, mesma direção × acaso, correlação móvel, força relativa), **inverter de ponta-cabeça** (Alt+I), escalas **log / % / base 100**, **Heikin Ashi**, barras, linha e área, **perfil de volume** da parte visível (POC e área de valor), **replay de barras**, desenhos (**horizontal, tendência, Fibonacci**), **exportar CSV** e, desde 26/11/2026, **⊞ Grade** para ligar/desligar as linhas de fundo. Desde 19/11/2026 o gráfico é **completo**: escolha o **tempo gráfico** (1 min, 5 min, 15 min, 1 h, diário, semanal, mensal) e role para ver **todo o passado** naquele tempo gráfico (diário e semanal desde o 1º pregão); a janela (1d…10a, Tudo) é só o zoom. À direita, a lateral **"Depois do evento"** (só quando houve evento em 30 dias): o que aconteceu e o que interfere — mercado, setor, parte própria do ativo, reação típica nos eventos anteriores e manchetes |
| **RSI** (desde 18/11/2026) | RSI de Wilder (igual ao do TradingView) com **5 predefinições** (Wilder 14 70/30, curto, longo, voláteis 80/20, RSI(2) de Connors) ou três números; preço + RSI com zonas, entradas marcadas e **divergências** (pivôs confirmados); "agora"; e **o que aconteceu depois** de cada sinal em 5/10/20 barras contra um dia qualquer (BH, metades, custo) |
| **Liquidez** (desde 18/11/2026) | Os **7 períodos já selecionados**: dinheiro negociado por dia, variação contra o período anterior, percentil na história do ativo, **impacto de Amihud**, **spread estimado** (com o limite do que dá para medir), capacidade a 10% do volume e giro; histórico móvel; **mapa de liquidez** (dinheiro negociado por faixa de preço ao longo do tempo, com POC e área de valor); em cripto, o **livro de ofertas agora** (profundidade, desequilíbrio, maiores paredes) e o **mapa do livro** que cresce enquanto o app está aberto. Desde 19/11/2026, a **possibilidade de short squeeze e de long squeeze**: as condições de hoje (0–100) com cada componente à mostra — em ações, posição vendida, dias para zerar, vendas a descoberto diárias, preço esticado; em cripto, financiamento dos futuros, contas compradas × vendidas e contratos em aberto (não é probabilidade calibrada) |
| **Regiões de liquidez** (desde 25/11/2026; Liquidez → *Regiões de liquidez* e botão *▦ Regiões de liquidez* no gráfico) | Onde o preço **mais negociou** (regiões = picos do volume negociado por faixa de preço, no perfil de 3, 6 ou 12 meses de pregões fechados) e onde **quase não negociou** (vazios entre duas regiões); para ações, ETFs e cripto. Mostra a faixa, o preço mais negociado, a parte do dinheiro e onde está o preço. **Teste de 10 anos contra o acaso:** depois de chegar a uma região (ou vazio), o preço reagiu mais que num nível qualquer do perfil? (barreira de 1 ATR, Benjamini-Hochberg, metades). Para ações não há livro de ofertas grátis: a região vem do que JÁ negociou, não de ordens paradas |
| **Topos e fundos iguais** (desde 26/11/2026; Liquidez → *Topos e fundos iguais* e botão *≡ Topos e fundos iguais* no gráfico) | Regiões **candidatas de stops**: onde o preço voltou ao mesmo lugar e não passou (topo novo ABAIXO de um topo ainda não alcançado, a até 0,5 ATR e 5+ pregões; pivô de 2 pregões de cada lado, conhecido 2 pregões depois). Mostra os **de pé** (ainda não tocados) e os **tocados** na janela com o que aconteceu depois. Teste de 10 anos **nos dois sentidos** (varre e volta × rompe e segue) contra um nível qualquer e contra um topo/fundo isolado, com correção e metades. Onde as ordens estão de fato não é público |
| **Gestão de risco** (desde 26/11/2026; aba do Ativo) | Calculadora da operação que roda **no navegador** (o capital e o risco por operação não vão para o servidor): tamanho da posição pelo risco ÷ distância do stop em ATR, alvo em R, perda no stop e ganho no alvo. Do histórico do próprio ativo, numa **entrada qualquer**: alvo × stop × nenhum e a média em R (a taxa-base que um setup precisa bater; mostra o lado oposto para separar a tendência do período), quantas vezes o preço andou o stop contra em 1/5/20 pregões, gaps que pulam o stop, liquidez. **Sequência de perdas** (chance exata de 3/5/8/10 perdas seguidas em 20/50/100 operações e quanto a conta cai), tabela de recuperação e **dicas automáticas** (risco alto, stop dentro do ruído, concentração, liquidez, evento próximo) |
| **Rastreador** (desde 27/11/2026; Mercado → Rastreador) | Escreva uma condição sobre os preços — `ifr(14) < 30 e fechamento > mm(fechamento, 200)` (aceita também `ta.rsi(close, 14) < 30`) — e veja **quem passa nela agora** em ações (500 maiores), criptos, ETFs, renda fixa ou numa carteira sua, nos perfis **Day trade (1 h), Swing (4 h), Position (diário) e Longo prazo (semanal)**. 12 fórmulas prontas (médias 21/56/200, cruzamentos, IFR, fundo semanal de cripto pequena com BTC em alta, volume fora do normal, máxima de 52 semanas, aperto de Bollinger…). Cada fórmula traz **o que aconteceu depois** das vezes em que ela começou, contra uma barra qualquer (teste + metades do período: diz “sem vantagem” quando não há). **Salve com “avisar”** e o sino avisa quando um ativo começar a passar nela. A linguagem é nossa e nada do texto é executado |
| **Tendência macro** (desde 27/11/2026; Mercado → Tendência macro) | Bolsa (S&P, Nasdaq, Russell, peso igual, desenvolvidos, emergentes), juros (Fed Funds, 3 meses, 10 e 30 anos), curvas 10−2 e 10−3m, spread de crédito high yield, VIX, dólar, ouro, petróleo, cobre, cobre/ouro, bitcoin, ethereum e **estoque de stablecoins**: em que tendência cada um está nas médias de 21, 56 e 200 (alta = acima e média subindo), desde quando, mini gráfico do ano e a **leitura do conjunto** (quantos do lado de apetite e de aversão a risco). Descreve; não prevê |
| **Posições da carteira** (desde 27/11/2026; Carteiras → Posições) | Registre compras e vendas: preço médio, investido, valor agora, resultado não realizado e realizado, peso e quanto andou hoje. **Ficam só no navegador** (o servidor guarda só os códigos dos ativos); baixe uma cópia em arquivo |
| **Importar da B3 e vendas por mês** (desde 25/12/2026; Carteiras → Posições) | O arquivo *Negociação* da Área do Investidor da B3 (Extratos → Negociação → baixar em Excel) vira operações de uma vez. **É lido no navegador e não vai para o servidor.** Baixar um período que se cruza com outro não duplica; o fracionário (PETR4F) entra no papel (PETR4); opção, termo e recibo ficam de fora, com o motivo na tela. A tabela por mês mostra o vendido e o resultado pelo preço médio, **sem calcular imposto** |
| **Lista de ativos por setor** (desde 26/11/2026; Mercado → Valor de mercado) | Clique no nome do setor no mapa, na barra do setor ou em *ver todos ▸* na tabela: todos os ativos daquele setor (os do mapa e os que estão nos *Outros*), com busca, ordem e link para a análise de cada um |
| **Setups** (desde 16/11/2026) | Backtest de **24 setups clássicos** (9.1/9.2/9.3 de Larry Williams, IFR 2 e Duplo 7 de Connors, 123, PFR, inside bar, ponto contínuo, rompimentos de Donchian/Tartarugas, HiLo, MACD, Bollinger, estocástico, Williams %R…) nos **dois lados** (a venda é a regra espelhada), em **diário ou semanal**, **2, 5 ou 10 anos**, com **custo por lado**. Mostra acerto (com IC), payoff, resultado por operação, retorno, CAGR e queda máxima contra o **buy & hold**, a **curva de capital** e as **entradas/saídas no gráfico**, o que está **armado para o próximo candle** e o que está **em operação**. Cada setup é testado **contra o acaso** (taxa-base, correção pelos 48 testes, duas metades, lucro após custos). **Laboratório**: monte o seu modelo em texto simples (`ifr(2) < 10`, `mme(9) cruza_acima mme(21)`, `padrao pfr`…). **Anatomia do ativo**: sazonalidade por mês e dia da semana, também contra o acaso. Ações dos EUA, cripto e B3 |
| **Mercado → Valor de mercado** (desde 16/11/2026; por tipo desde 20/11/2026) | Um cartão por **tipo de ativo** — **Ações**, **REITs**, **Criptos**, **ETFs** e **Renda fixa** — com a variação do período; clicar abre o mapa do tipo: os maiores no mapa (500 ações, 60 REITs, 20 de cada um dos outros) e **todo o resto no bloco “Outros”**, que entra no valor total e **se amplia** (mapa dos 300 maiores do bloco + lista inteira com busca). Universos: todas as ações e REITs da Nasdaq; as 250 maiores criptos do Yahoo, sem stablecoins e moedas “embrulhadas”; os ETFs dos EUA acima de US$ 100 milhões (renda fixa separada pelo nome). **Clicar em qualquer ativo abre a análise dele** (gráfico, RSI, setups…). Verde ganhou / vermelho perdeu, em % e US$, em 1d…10a; a cor é a variação do **preço** (é ela que muda o valor de mercado) e, ao lado, o **retorno total** com dividendos e juros (desde 25/11/2026 — na renda fixa e nos REITs a diferença é grande: em 1 ano, “Caixa (até 1 ano)” −0,14% no preço e +3,67% no total). A barra do dia vem das **cotações em lote** do Yahoo (250 ativos por pedido), conferidas com o fechamento anterior |
| **Mercado → Radar de capital** | Mercado inteiro: para onde vai o fluxo entre setores e classes (XLK…XLC, SPY, QQQ, IWM, TLT, GLD, BTC, ETH) nos 7 períodos, e onde os gestores 13F puseram/tiraram dinheiro |
| **Mercado → Cripto ao vivo** (desde 24/11/2026) | *Mede e conta, não prevê direção.* Grade de BTC, ETH, SOL, XRP, HYPE, NEAR, ONDO, AAVE, UNI e ZEC (perpétuos da **Hyperliquid**, lidos a cada 12 s) e o painel da moeda: **RSI em 4 tempos** (1 sem, 1 dia, 4 h, 15 min) com o **RSI projetado** se o preço for a um nível; **livro em faixas** (compra azul, venda vermelha) com **paredes** — *firme* se ficou em 80% das fotos de 5 min, ⚠ **retirada** se sumiu sem ser negociada (desde 25/11/2026, medido pelos **negócios ao vivo** do canal WebSocket: ≤ 30% da queda negociada contra a parede = retirada; ≥ 90% = ● *consumida*; sem o canal, pelas velas de 1 min) — e **vácuos**; **liquidações reais** (OKX) por faixa; **chance real de toque** em 1 h / 4 h / 24 h / 1 sem, medida na própria moeda com volatilidade parecida (o modelo de caminho aleatório só compara); modo Essencial/Completo; sino de alertas; tabela. **Livro no tempo** (desde 26/11/2026): o livro inteiro lido guardado em médias de 5 min por 30 dias, **mapa preço × tempo** e **regiões do livro** (faixas com 2× o dinheiro típico àquela distância do preço em pelo menos metade das leituras); o admin liga **📌 Guardar com a tela fechada** por moeda (só com o app aberto). Mede onde havia ordens; sem teste contra o acaso ainda (pouco livro guardado). Parâmetros em `analisegrafica/config_cripto.py` |
| **Tempo de uso** (desde 24/11/2026; barra lateral) | *Só se você ligar.* Minutos **ativos** no app (aba aberta e uso real nos últimos 2 min) por dia e por área (Ativo, Mercado, Carteiras, Sistema): gráfico de 30 dias com a linha do seu limite, onde o tempo foi nos últimos 7 dias, tabela; **alertas na tela** ao passar do limite por dia ou por sessão contínua (uma pausa de 15 min recomeça a sessão), com "lembrar em 15 min". Só você vê; apagado em 90 dias, quando você pedir ou com a conta |
| **Alertas de média e de região** (desde 25/11/2026; Carteiras → *Alertas* e item *Alertas* na barra lateral) | Avisa quando um ativo da carteira **chega a uma média móvel** — por padrão 200, 56 e 21 dias, ou outras de 2 a 400; simples (a mesma MM do gráfico) ou exponencial; para um ativo ou para todos da carteira; “ao tocar” ou “a até X%”. Mostra onde cada ativo está frente a cada média (▲/▼ e distância). Também avisa quando o preço **chega a uma região de liquidez** (perfil de 3, 6 ou 12 meses; entrou por cima, por baixo ou atravessou). Conferido a cada 5 min com o app aberto; **um aviso por ativo, média (ou janela da região) e dia**, na tela e, se você permitir, pelo Windows. Descreve a condição, não recomenda compra ou venda |
| **Agenda** (e botão **⏰ Agendar** na barra do gráfico) | Agenda a análise gráfica **diária** (todo dia ou só dias úteis), **semanal** (dia da semana) ou **mensal** (dia do mês ou último dia), no horário de Brasília, para vários ativos e períodos. Cada execução grava um bilhete *Situação / O que mudou / O que observar*. Roda com o app aberto; opcionalmente também com ele fechado (Agendador do Windows, ligado/desligado num botão). Desde 26/11/2026, **✉ Enviar por e-mail** em cada agendamento (e no ⏰ Agendar do relatório da carteira): o relatório chega pela SUA conta de e-mail (Gmail com **senha de app**), sempre com TLS; conta, senha e destinatário ficam só no `.env` deste computador (Configurações → *E-mail dos relatórios*, com e-mail de teste) |
| **Segurança** | Verificador de sites com **VirusTotal, Google Safe Browsing, URLScan.io, Whois/ICANN, SSL Labs, Security Headers, Scamadviser, Trustpilot e Reclame Aqui** — para checar uma corretora/exchange antes de usar — e a auditoria dos 12 sites que o próprio app consulta |
| **Bilhetes** *(administrador)* | Os bilhetes de sessão (Situação / Decisões / Próximos passos), de pregão e das análises agendadas |
| **Administração** *(administrador)* | Contas de clientes (criar com senha provisória, desativar, redefinir, encerrar sessões), **registro de auditoria** encadeado e a **varredura de segurança do código** (gitleaks, Semgrep, Trivy) |
| **Minha conta** (todos) | Nome, senha, segundo fator (código no celular) e os **direitos da LGPD**: ver, baixar, corrigir e excluir os próprios dados |

**Contas (desde 16/11/2026):** o app pede login. Há dois papéis — **administrador** (você: tudo, inclusive
Bilhetes, Agenda, configuração, contas e auditoria) e **cliente** (as análises e a própria conta). No
**primeiro acesso**, o atalho abre o navegador com um código de uso único que só existe neste computador
(`%LOCALAPPDATA%\AnaliseGrafica\primeiro-acesso.txt`) e você cria a conta de administrador. Clientes são criados pelo
administrador (senha provisória, troca obrigatória). Controles ISO 27001/27002 em
[`docs/seguranca/controles-iso27001.md`](seguranca/controles-iso27001.md) e LGPD em
[`docs/seguranca/lgpd.md`](seguranca/lgpd.md). As contas, o `.env`, as cópias de segurança (automáticas, a cada 24 h) e os logs ficam em `%LOCALAPPDATA%\AnaliseGrafica` — fora do git **e fora do OneDrive** (a pasta do projeto é sincronizada). Restaurar uma cópia, com o app fechado: `python -m analisegrafica contas restaurar NOME_DA_COPIA`.

**Segurança do código:** `python -m analisegrafica varredura` roda **gitleaks** (segredos), **Semgrep** (análise
estática) e **Trivy** (dependências vulneráveis), instalados fora do projeto em versões fixas com SHA-256
conferido, e grava `saida/varredura_codigo_AAAA-MM-DD.md`. O mesmo botão está em Administração.

Arquitetura, camadas e decisões: [`docs/arquitetura.md`](arquitetura.md).
Especificação da API em `http://127.0.0.1:8765/openapi.json` (só administrador). O Swagger (`/docs`) foi desligado: carregava scripts de uma CDN externa.

**13F da SEC:** a SEC exige identificação em todo pedido. Informe nome e e-mail na aba
**Segurança → Configuração deste computador**: o app grava só no `.env` local (fora do git, bloqueado
pela guarda) e nunca mostra o valor de volta; ele só vai para `*.sec.gov`. As chaves opcionais do
VirusTotal e do Google Safe Browsing entram no mesmo lugar. Sem isso, o app funciona e o bloco 13F
explica como liberar.

**Git e privacidade:** o repositório tem uma guarda (`.githooks/privacidade.py`) que roda em todo
commit e antes de todo push, e bloqueia dados privados (e-mail — inclusive como autor do commit —,
valores do `.env`, usuário do Windows em caminhos, arquivos de segredo). Ative num clone novo com `git config core.hooksPath .githooks`
(o `instalar.ps1` já faz isso).

## Instalação

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

Instala o Python (venv) e o frontend (precisa do **Node.js 18+**; faz `npm install` e
`npm run build` em `web/`). O ambiente virtual fica em `C:\Users\<você>\.venvs\analise-grafica`
(caminho curto de propósito: em pastas muito fundas o Windows estoura o limite de 260
caracteres e a biblioteca `ruptures` não carrega).

Desenvolvimento do frontend com recarga automática: `python -m analisegrafica app --sem-abrir` num
terminal e `npm run dev` em `web/` noutro (abre em `http://localhost:5173`, com proxy para a API).

## Uso (linha de comando)

```powershell
$py = "$env:USERPROFILE\.venvs\analise-grafica\Scripts\python.exe"
& $py -m analisegrafica app                            # o app web (API + interface)
& $py -m analisegrafica agenda listar                  # agendamentos da análise gráfica (executar = roda o que venceu)
& $py -m analisegrafica seguranca auditar              # audita os sites que o app consulta -> saida/seguranca_*.md
& $py -m analisegrafica seguranca verificar exemplo.com  # verifica um site com as 8 ferramentas
& $py -m analisegrafica analisar NVDA AAPL --abrir     # relatório HTML + bilhete por papel
& $py -m analisegrafica varrer                         # roda a [lista] do config.toml e gera ranking CSV
& $py -m analisegrafica validar                        # refaz os testes de poder preditivo (saida/validacao_*.md)
& $py -m pytest -q                             # testes (sem internet)
```

Opções: `--sem-noticias`, `--sem-finra`, `--debug`, `--config outro.toml`.

Saídas:
- `saida/AAAA-MM-DD_TICKER.html` — relatório interativo (abre offline, tema claro/escuro)
- `bilhetes/pregao/AAAA-MM-DD_TICKER.md` — bilhete do pregão: **Situação / Passos tomados / Passos a seguir**
- `saida/ranking_AAAA-MM-DD.csv` — ranking do comando `varrer`

**Rode depois de cada fechamento** (após 16h de Nova York = 18h de Brasília). Se rodar com
o mercado aberto, o relatório e o bilhete avisam que o último candle é **PARCIAL**. O Yahoo
só guarda 7 dias de barras de 1 minuto; o app acumula o que já viu no cache local (`%LOCALAPPDATA%\AnaliseGrafica\cache`),
então o histórico de grandes negócios cresce a cada execução.

---

## O que o relatório mostra

| Seção | Pergunta que responde |
|---|---|
| Painéis do topo | Chance de reversão, **chance de movimento forte (qualquer direção)**, análogos históricos, tendência, fluxo de 5 dias, sinais de exaustão ativos, fase de mercado, VPIN |
| Leitura | Texto em português explicando os números e o que **confirmaria / invalidaria** a exaustão |
| Fluxo diário, exaustão e fases | Preço + MM20 + VWAP20 com marcadores de exaustão; fluxo líquido do dia; delta acumulado; CMF; VPIN; faixa de fase (HMM) |
| Entradas e saídas de grande capital | Cada operação grande no intraday: **horário, duração, tipo, lado provável, financeiro**, e o **perfil horário** (em que hora o dinheiro grande atua) |
| Estatística dos sinais | Quantas vezes cada sinal precedeu reversão no papel e num universo de 25 ações, com IC95 e p-valor |
| Probabilidades | Modelos logísticos validados fora da amostra (AUC, Brier, calibração) para **reversão** e para **movimento forte** |
| Fases e tempo do movimento | Fase atual, há quantos pregões, duração esperada e P(acabar em 5 pregões) |
| Insiders e institucionais | Form 4 da SEC (com o **código da operação**) e detentores 13F com variação no trimestre |
| Derivativos e venda a descoberto | Opções incomuns (compra/venda de call/put) e volume vendido FINRA |
| Notícias — interferem ou não? | Estudo de evento por pregão: retorno anormal, t-estatístico, volume anormal, veredito |
| Qualidade dos dados | Conferência intraday × volume oficial e prints neutralizados |

### Tipos de operação detectados

**Intraday (barras de 1 min):**

| Tipo | Como é identificado |
|---|---|
| Agressão compradora / vendedora | Volume ≥ 4× o típico daquele horário, P(compra) ≥ 60% / ≤ 40% (BVC) |
| Absorção vendedora / compradora | Volume enorme com preço parado (\|z\| < 0,5) após alta / queda — alguém grande passivo segurando o outro lado |
| Leilão de abertura / fechamento | Primeira / última barra do pregão com volume anormal |
| Bloco confirmado | Barra gigante num dia em que o volume **oficial confirma** o total — negócio real (bloco/cruzamento) |
| Bloco neutro / cruzamento | Volume grande sem direção (P(compra) entre 40% e 60%) |

Barras próximas são agrupadas em **episódios** com início, fim e duração.

**Insiders (SEC Form 4):** P = compra no mercado (dinheiro do próprio bolso — o sinal mais
forte), S = venda, A = concessão, M = exercício de opção, G = doação, F = retenção para imposto.

**Opções:** compra de call (altista), compra de put (baixista), venda de call, venda de put —
pelo lado do último negócio em relação a bid/ask; volume > contratos em aberto = posição nova.

---

## Métodos

| Peça | Método | Referência |
|---|---|---|
| Lado do volume | **BVC** — P(compra) = F_t(ΔP/σ), t de Student com 3 g.l. | Easley, López de Prado & O'Hara (2012) |
| Fluxo informado | **VPIN** — desequilíbrio médio em baldes de volume; percentil expandindo (sem olhar o futuro) | idem, *Flow Toxicity and Liquidity in a High-Frequency World* |
| Indicadores de fluxo | CMF, MFI, OBV, Acumulação/Distribuição, VWAP, ATR, IFR | biblioteca `ta` |
| Exaustão | Divergência preço × fluxo (CMF e delta acumulado), absorção (esforço × resultado de Wyckoff), clímax de volume, movimento sem fluxo, VPIN alto | Wyckoff; pivôs confirmados k barras depois |
| Reversão | Preço anda ≥ 1,5 ATR contra a tendência (MM20) em até 10 pregões | configurável |
| Movimento forte | Máxima sobe OU mínima cai ≥ 3 ATR em até 10 pregões; volatilidade de preço + fluxo | `analise/movimento.py` |
| Estatística dos sinais | Intervalo de Wilson, teste binomial vs. taxa-base, sinais desagrupados (1 por grupo de 5 pregões) | — |
| Modelo | Regressão logística em **universo de 25 ações**, validação walk-forward por data com purga | scikit-learn |
| Análogos | k = 60 vizinhos mais próximos no espaço padronizado de atributos | — |
| Fases | **HMM** gaussiano, 4 estados, sobre retorno, fluxo, volume e volatilidade | hmmlearn |
| Tempo da fase | Duração esperada pela matriz de Markov + curva de **Kaplan-Meier** das fases passadas | — |
| Mudança estrutural | **PELT** (kernel rbf) em retorno e fluxo de 20 dias | ruptures |
| Notícias | Sentimento VADER + léxico financeiro; **estudo de evento** com modelo de mercado (SPY) | MacKinlay (1997) |
| Qualidade | Reconciliação do intraday com o volume oficial do dia | ver abaixo |

---

## Achados importantes (sessões 1 e 2) — leia antes de usar

1. **Os sinais clássicos de exaustão, sozinhos, NÃO previram reversão melhor que o acaso.**
   Universo de 25 ações dos EUA × 5 anos (30.075 pregões), reversão = 1,5 ATR em 10 pregões,
   taxa-base 25,8%:

   | Sinal | Ocorrências | Reverteu | IC95 | p-valor |
   |---|---:|---:|---|---:|
   | Divergência preço × fluxo | 610 | 24,6% | 21–28% | 0,76 |
   | Absorção | 223 | 29,1% | 24–35% | 0,14 |
   | Clímax de volume | 192 | 22,9% | 18–29% | 0,84 |
   | Movimento sem fluxo | 48 | 29,2% | 18–43% | 0,35 |

   O modelo logístico fora da amostra ficou com **AUC 0,51** (0,50 = moeda). Por isso o
   relatório mostra a **taxa-base** como a probabilidade útil e avisa "sem vantagem
   estatística" quando o modelo não supera o acaso. Isso é uma proteção: impede que você
   opere com base num número bonito e falso. (Em um teste anterior com 22 ações B3+EUA o
   resultado foi o mesmo: AUC 0,49.)

2. **Dados de 1 minuto do Yahoo para ações dos EUA vêm com volume "fantasma".**
   As barras de 1 min de AAPL, MSFT e NVDA somavam de 1,5× a 11× o volume oficial do dia
   (barras de 15–18 milhões de ações em um minuto). Sem tratamento, a ferramenta inventaria
   operações de grande capital — e o print fantasma tem a mesma cara de "absorção"
   (volume enorme, preço parado). O módulo `analise/qualidade.py` usa o **volume oficial
   como juiz**, comparado com a **razão típica** intraday/oficial de cada papel (~0,75,
   porque leilões e parte do fora-de-bolsa não entram nas barras):
   - bloco **real** entra no intraday E no oficial → a razão do dia não muda → mantido e
     marcado como "Bloco confirmado";
   - print **fantasma** só existe no intraday → a razão sobe → barra limitada/aparada até a
     soma voltar ao típico, e **nunca** conta como grande negócio;
   - se a mediana das barras de 1 min for incompatível com o oficial, os grandes negócios
     são calculados em barras de **5 min** (que vêm limpas) — o relatório avisa.

3. **Sessão 02 (15/11/2026) — onde o fluxo ajuda, e onde não:**

   | Pergunta | Resultado |
   |---|---|
   | Fluxo prevê **movimento forte** (≥ 3 ATR em 10 pregões, qualquer direção; base 35,8%)? | **Sim, pouco.** AUC só volatilidade de preço 0,552 → volatilidade + fluxo 0,562. Melhora em 5/5 blocos com modelo não linear, 3/5 com o logístico. |
   | Grandes negócios intraday preveem a **direção** do dia seguinte? (25 papéis, 61 pregões, retorno ajustado ao SPY) | **Não.** Acerto 49,6% em 1 pregão (p = 0,52) e 48,5% em 5 (p = 0,28). |
   | Absorção compradora intraday → alta nos 5 pregões seguintes? | +0,87%, acerto 56,7%, **p = 0,29** — promissor mas não significativo; re-testar com ~120 pregões. |

   Conclusão: o fluxo estimado mostra **quem empurrou o preço hoje** (correlação +0,26 com o
   retorno do mesmo dia) e ajuda um pouco a antecipar **se vem movimento grande** — não para
   onde. `python -m analisegrafica validar` refaz tudo com o histórico acumulado.

4. **12/11/2026, NVDA**: pregão real de evento (saída do CEO; abertura −14%, volume oficial
   740 milhões ≈ 2× o dia anterior) **e** dados intraday corrompidos ao mesmo tempo
   (5 min somando 8,4 bilhões). A reconciliação preserva o evento e remove o lixo.

5. **Sessão 03 (15/11/2026) — padrões gráficos clássicos quase não têm vantagem.**
   15 figuras × 5 universos/escalas (ações e cripto; diário, semanal, 60 min), barreira de
   ±2 ATR em 20 barras, comparadas à taxa-base e **corrigidas para comparações múltiplas**
   (Benjamini-Hochberg, q < 0,10) e estáveis nas duas metades do histórico. Só **2 de 75**
   combinações sobreviveram, ambas no sentido da leitura clássica:

   | Universo | Figura | Subiu primeiro | Taxa-base | n | q |
   |---|---|---:|---:|---:|---:|
   | 25 ações, diário | Topo duplo | 51,1% | 57,5% | 526 | 0,054 |
   | 12 criptos, diário | Canal de alta | 63,8% | 51,5% | 287 | < 0,001 |

   Sem a correção, 6 combinações (3 em ações e 3 em cripto, no diário) pareceriam "funcionar" — algumas ao contrário do que dizem os
   livros (ex.: OCO em cripto subiu 59%). Por isso o app mostra a taxa-base ao lado e diz
   "sem vantagem estatística" na maioria dos casos.

---

## Limitações

- Lado comprador/vendedor é estimado (BVC), não vem do *tape*. Para fluxo real
  (agressor de cada negócio, dark pools negócio a negócio) é preciso dado pago
  (Polygon, Databento, Unusual Whales etc.).
- Opções: só a foto do dia (o Yahoo não dá histórico); o app guarda uma foto por execução.
- 13F é trimestral e chega com até 45 dias de atraso.
- Notícias: só manchetes; o Google Notícias limita a ~100 itens por busca.
- O HMM é descritivo (ajustado no histórico inteiro), não preditivo.

---

## Estrutura

```
analise-grafica/
├── config.toml              parâmetros, lista de acompanhamento, universo de calibração
├── instalar.ps1             venv + dependências + build do frontend
├── iniciar.ps1              abre o app
├── .env.example             modelo do .env (SEC_USER_AGENT); o .env nunca vai para o git
├── requirements.txt
├── docs/arquitetura.md      camadas, regras de dependência e decisões (ADR)
├── analisegrafica/
│   ├── __main__.py          linha de comando (app, analisar, varrer, validar)
│   ├── ativos.py            modelo de domínio: ação/ETF/cripto, períodos, referência
│   ├── ambiente.py          leitura do .env
│   ├── pipeline.py          relatório completo; cada etapa falha isolada
│   ├── config.py, cache.py
│   ├── api/                 FastAPI: app (montagem), rotas (HTTP fino), servicos (casos de uso)
│   ├── dados/               precos, mercado (VIX, juros, F&G, DVOL), eventos, sec13f, insiders_eua,
│   │   │                    opcoes, finra, noticias (+ insiders_cvm inativo)
│   │   └── terceiros/       código do trader-skill (MIT): leitor 13F, gestores, calendário NYSE
│   ├── analise/             fluxo, capital, risco, medo, padroes, vpin, exaustao, probabilidade,
│   │                        universo, regimes, noticias, qualidade, movimento, validacao
│   └── relatorio/           html, bilhete, leitura, fmt, tema
├── web/                     frontend React + TypeScript (Vite); build em web/dist
│   └── src/                 api/ (contrato + cliente), componentes/, funcionalidades/, estilo/
├── tests/                   testes sem internet (inclui "nada olha o futuro" e 13F real offline)
└── saida/                   relatórios HTML e rankings (gerado; fora do git)
├── bilhetes/pregao/         um bilhete por papel por execução (gerado; fora do git)
```

## Repositórios de código aberto usados

[yfinance](https://github.com/ranaroussi/yfinance) ·
[ta](https://github.com/bukosabino/ta) ·
[hmmlearn](https://github.com/hmmlearn/hmmlearn) ·
[ruptures](https://github.com/deepcharles/ruptures) ·
[scikit-learn](https://github.com/scikit-learn/scikit-learn) ·
[vaderSentiment](https://github.com/cjhutto/vaderSentiment) ·
[LeIA](https://github.com/rafjaa/LeIA) ·
[plotly.py](https://github.com/plotly/plotly.py) ·
[feedparser](https://github.com/kurtmckee/feedparser) ·
[trader-skill](https://github.com/Jakeschincariol/trader-skill) (leitor 13F, lista de gestores, calendário NYSE) ·
[Lightweight Charts](https://github.com/tradingview/lightweight-charts) (TradingView) ·
[FastAPI](https://github.com/fastapi/fastapi) ·
[React](https://github.com/facebook/react) ·
[TanStack Query](https://github.com/TanStack/query) ·
[marked](https://github.com/markedjs/marked) + [DOMPurify](https://github.com/cure53/DOMPurify).
Paleta e regras dos gráficos: skill `dataviz` (paleta validada com o script da própria skill).
