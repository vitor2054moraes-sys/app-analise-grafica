// Sessão 37: o inglês da tela, por etapas. A chave é o texto em português EXATAMENTE como está no código (t("…") ou
// tt("…")); `{nome}` é uma variável e fica igual nos dois lados. O teste `testes/idioma.test.mjs` confere que toda chave
// usada no código está aqui. Etapa 1: a moldura do app (barra lateral, topo, áreas, abas, carteiras, bilhetes, rodapé).
export const EN: Record<string, string> = {
  // ---------------------------------------------------------------- idioma e tema
  "Idioma": "Language",
  "Português": "Portuguese",
  "Inglês": "English",
  "Tema": "Theme",
  "Auto": "Auto",
  "Escuro": "Dark",
  "Claro": "Light",
  "Segue o tema do sistema": "Follows the system theme",

  // ---------------------------------------------------------------- barra lateral
  "rastreador de capital": "capital tracker",
  "Fechar o menu": "Close the menu",
  "Abrir o menu": "Open the menu",
  "Navegação principal": "Main navigation",
  "Áreas": "Areas",
  "Análise": "Analysis",
  "Ativo": "Asset",
  "Mercado": "Market",
  "Carteiras": "Portfolios",
  "Alertas": "Alerts",
  "Administração": "Administration",
  "Tempo de uso": "Usage time",
  "Configurações": "Settings",
  "Conta e detalhes": "Account and details",
  "Sair": "Sign out",
  "{n} não vistos": "{n} unseen",
  "Análise de um ativo (agora: {ativo}) — visão geral, gráfico, RSI, liquidez e setups":
    "One asset's analysis (now: {ativo}) — overview, chart, RSI, liquidity and setups",
  "O mercado inteiro: valor de mercado por setor, radar de capital e on-chain do bitcoin":
    "The whole market: market cap by sector, capital radar and bitcoin on-chain",
  "As suas listas de ativos": "Your asset lists",

  // ---------------------------------------------------------------- abas do ativo
  "Visão geral": "Overview",
  "Capital, medo e risco do ativo": "Capital, fear and risk of the asset",
  "Gráfico": "Chart",
  "Histórico inteiro, figuras e comparação": "Full history, chart patterns and comparison",
  "RSI": "RSI",
  "Sobrecompra e sobrevenda, com teste contra o acaso": "Overbought and oversold, tested against chance",
  "Liquidez": "Liquidity",
  "Spread, profundidade e squeeze": "Spread, depth and squeeze",
  "Setups": "Setups",
  "Regras públicas testadas no ativo": "Public trading rules tested on the asset",
  "Gestão de risco": "Risk management",
  "Tamanho da posição, stop em ATR, alvo em R, sequência de perdas e dicas — o capital fica no navegador":
    "Position size, ATR stop, R target, losing streaks and tips — your capital stays in the browser",

  // ---------------------------------------------------------------- abas do mercado
  "Valor de mercado": "Market cap",
  "Quem ganhou e quem perdeu valor, por setor": "Who gained and who lost value, by sector",
  "Rastreador": "Screener",
  "Fórmula sobre os preços: quem passa nela agora e o que aconteceu depois, no passado":
    "A formula over prices: what passes it now and what happened next, in the past",
  "Tendência macro": "Macro trend",
  "Bolsa, juros, dólar, crédito, commodities e cripto: em que tendência cada um está":
    "Stocks, rates, dollar, credit, commodities and crypto: which trend each one is in",
  "Radar de capital": "Capital radar",
  "Para onde o capital grande está indo": "Where big money is going",
  "Cripto on-chain (SOPR)": "Crypto on-chain (SOPR)",
  "Quem vendeu bitcoin, vendeu no lucro ou no prejuízo?": "Did bitcoin sellers sell at a profit or at a loss?",
  "Cripto ao vivo": "Live crypto",
  "Livro, paredes, liquidações e RSI ao vivo (Hyperliquid) — mede e conta, não prevê direção":
    "Order book, walls, liquidations and live RSI (Hyperliquid) — measures and counts, does not predict direction",

  // ---------------------------------------------------------------- páginas do sistema
  "Agenda": "Schedule",
  "Análise gráfica automática: diária, semanal, mensal": "Automatic chart analysis: daily, weekly, monthly",
  "Bilhetes": "Notes",
  "Cartas de cada sessão e de cada análise": "A note for each work session and each analysis",
  "Contas, auditoria, cópias de segurança, varredura": "Accounts, audit log, backups, security scan",
  "Configurações e segurança": "Settings and security",
  "Verificar sites, fontes e configuração deste computador": "Check websites, data sources and this computer's settings",
  "Seus dados, senha, segundo fator e privacidade": "Your data, password, second factor and privacy",
  "Quanto tempo você passa no app, por dia e por área, e alertas de limite (só se você ligar)":
    "How much time you spend in the app, per day and per area, and limit alerts (only if you turn it on)",
  "Avisos de quando um ativo das suas carteiras chegou ao preço-alvo, a uma média móvel, região ou suporte/resistência, ou entrou em medo ou ganância extremos, e de quando um ativo começou a passar numa fórmula salva do Rastreador — e se você quer recebê-los por e-mail":
    "Notices when an asset in your portfolios reached a price target, a moving average, a liquidity zone or a support/resistance level, or entered extreme fear or greed, and when an asset started passing a saved Screener formula — and whether you want them by e-mail",

  // ---------------------------------------------------------------- topo, áreas e rodapé
  "Carregando…": "Loading…",
  "Não foi possível falar com o servidor do app.": "Could not reach the app server.",
  "Tipos de ativo: mostra os maiores e filtra a busca": "Asset types: shows the largest ones and filters the search",
  "Ações": "Stocks",
  "Criptos": "Crypto",
  "REITs": "REITs",
  "ETFs": "ETFs",
  "Renda fixa": "Fixed income",
  "Brasil (B3)": "Brazil (B3)",
  "Moedas": "Currencies",
  "Sua conta de administrador está sem o segundo fator.": "Your administrator account has no second factor.",
  "Quem descobrir a senha entra com acesso a tudo (contas, configuração e chaves, bilhetes). Ative o aplicativo autenticador em":
    "Anyone who finds out the password gets access to everything (accounts, settings and keys, notes). Turn on the authenticator app in",
  "Agora não": "Not now",
  "O mercado inteiro, sem escolher ativo: quem ganhou e perdeu valor, quem passa nas suas fórmulas, a tendência das peças grandes (juros, dólar, crédito), para onde vai o capital grande e o termômetro do cripto.":
    "The whole market, no asset picked: who gained and lost value, what passes your formulas, the trend of the big pieces (rates, dollar, credit), where big money is going and the crypto thermometer.",
  "Suas listas de ativos para acompanhar, cada uma com o nome que você quiser. Só você vê.":
    "Your lists of assets to follow, each with the name you choose. Only you can see them.",
  "Análises de {ativo}": "Analyses of {ativo}",
  "Abrindo a tela…": "Opening the screen…",
  "Análise Gráfica · dados públicos (Yahoo Finance, Nasdaq, SEC EDGAR, FINRA, Fed, BLS, FRED, Coinbase, Binance, BGeometrics, alternative.me, Deribit, DefiLlama) · estimativas estatísticas, não recomendação de investimento.":
    "Análise Gráfica · public data (Yahoo Finance, Nasdaq, SEC EDGAR, FINRA, Fed, BLS, FRED, Coinbase, Binance, BGeometrics, alternative.me, Deribit, DefiLlama) · statistical estimates, not investment advice.",

  // ---------------------------------------------------------------- busca
  "Ticker ou nome: NVDA, Bitcoin…": "Ticker or name: NVDA, Bitcoin…",
  "Buscar em {tipo}…": "Search {tipo}…",
  "Buscar ativo": "Search asset",
  "Buscar ativo em {tipo}": "Search asset in {tipo}",
  "Tirar o filtro {tipo}": "Remove the {tipo} filter",
  "Sugestões": "Suggestions",
  "Abrir": "Open",
  "Pôr nesta carteira": "Add to this portfolio",
  "Ativo para pôr: NVDA, Bitcoin, TLT…": "Asset to add: NVDA, Bitcoin, TLT…",
  "A busca mostra só ativos deste tipo": "The search shows only assets of this type",
  "Buscando…": "Searching…",
  'Nada em {tipo} com "{texto}"': 'Nothing in {tipo} matching "{texto}"',
  "Nada encontrado": "Nothing found",

  // ---------------------------------------------------------------- carteiras (moldura)
  "Suas carteiras": "Your portfolios",
  "+ Nova carteira": "+ New portfolio",
  "Nova carteira": "New portfolio",
  "Crie sua primeira carteira": "Create your first portfolio",
  "Vista da carteira": "Portfolio view",
  "Ativos": "Assets",
  "Posições": "Positions",
  "Compras e vendas, preço médio e resultado — ficam só neste navegador":
    "Buys and sells, average price and result — kept only in this browser",
  "Relatório de condições": "Conditions report",
  "🔔 Alertas": "🔔 Alerts",

  // ---------------------------------------------------------------- bilhetes (moldura; o conteúdo segue em português)
  "Sessões": "Sessions",
  "Pregões": "Trading days",
  "Análises agendadas": "Scheduled analyses",
  "Sessão": "Session",
  "Pregão": "Trading day",
  "Análise agendada": "Scheduled analysis",
  "Carteira": "Portfolio",
  "{tipo} de {data}": "{tipo} of {data}",
  "O que foi feito, decidido e o que vem depois": "What was done, decided and what comes next",
  "Tipo de bilhete": "Note type",
  "Lista de bilhetes": "List of notes",
  "Nenhum bilhete ainda.": "No notes yet.",
  "Abrindo bilhete…": "Opening note…",
};
