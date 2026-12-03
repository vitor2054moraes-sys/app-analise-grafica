# Defesa técnica: as três partes para defender a fundo (e as perguntas difíceis)

Para quem avalia o projeto e para quem vai defendê-lo numa entrevista. O app é grande (~36 mil linhas, 10 fontes de
dados, mais de 15 funcionalidades) e foi feito com apoio de IA. A pergunta honesta é: **o que você domina de ponta a
ponta?** São estas três partes. Para cada uma: o problema, a solução, o que dá errado sem ela, onde está no código e o
teste que prova.

---

## 1. Validação fora da amostra (por que o app diz "sem vantagem estatística")

**O problema.** Em mercado é fácil achar um sinal que "funcionou" no passado. Testando 75 combinações de figura gráfica,
algumas dão p < 0,05 só por sorte. Treinando um modelo com dados de 2020 a 2025 e medindo nele mesmo, ele parece bom. O
app precisava de um jeito de NÃO enganar quem usa.

**A solução, em camadas:**
1. **Nada olha o futuro:**
   - cada sinal é datado no dia em que seria conhecido;
   - um pivô de topo só existe k barras depois (quando fica confirmado);
   - percentis são móveis (só o passado);
   - indicadores usam `shift(1)` onde o valor do dia ainda não existe.

   Testes como `test_zigzag_nao_olha_o_futuro` e `test_percentil_movel_nao_olha_o_futuro` quebram se alguém usar
   dado do futuro.
2. **Taxa-base ao lado de toda probabilidade.**
   - "Subiu 57% das vezes depois do topo duplo" não diz nada sozinho: em ações, no período, um dia QUALQUER subiu
     57,5%. O app mostra os dois números lado a lado.
   - A medida é a **barreira tripla**: o preço anda ±2 ATR em até 20 barras; o que bate primeiro? Assim o movimento
     tem tamanho e prazo, e não é "fechou acima amanhã".
3. **Correção para muitos testes (Benjamini-Hochberg):**
   - a correção controla a fração de "descobertas" falsas entre as que passam (FDR, q < 0,10);
   - foi escolhida em vez de Bonferroni, que, com 75 testes, não deixaria passar nada que fosse real.
4. **Estabilidade:** o efeito precisa aparecer nas duas metades do histórico, e não só numa época.
5. **Modelos fora da amostra, por DATA (walk-forward com purga):**
   - o modelo treina só com datas antes do bloco de teste;
   - entre treino e teste fica um intervalo de 1,5 × o horizonte (a **purga**), porque o rótulo de uma data usa os
     dias seguintes e vazaria para o treino;
   - o corte é por data, e não aleatório, porque as 25 ações do universo andam juntas no mesmo dia: misturar datas
     entre treino e teste vaza o mercado;
   - a métrica é a AUC (0,50 = moeda), e não a acurácia, que engana quando uma classe é bem mais comum.

**O que isso achou (e o app mostra):**
- Os sinais clássicos de exaustão têm AUC 0,51: não preveem reversão.
- Das 75 combinações de figura × universo × tempo gráfico, só **2** sobreviveram:
  - topo duplo em ações, no diário;
  - canal de alta em cripto, no diário.
- Dos 48 testes de setups em NVDA e BTC (24 setups × 2 lados), nenhum bateu o acaso. O IFR 2 em NVDA tinha p = 0,036
  sozinho, mas q = 0,90 entre os 48: é exatamente o caso que a correção existe para pegar.

**Onde:**
- `analisegrafica/analise/probabilidade.py` (walk-forward com purga);
- `analisegrafica/analise/padroes.py` (barreira tripla e BH);
- `analisegrafica/analise/backtest.py` (`benjamini_hochberg`, teste contra o acaso);
- `analisegrafica/analise/validacao.py`.

**Pergunta provável: "Por que não usar só p < 0,05?"** Com 48 testes, espera-se ~2,4 "significativos" por puro acaso.

---

## 2. O cache incremental (dados que não dá para baixar de novo)

**O problema.**
- O Yahoo entrega só os últimos 7 dias de barras de 1 minuto. Para ter meses de intraday, o app precisa GUARDAR o que já
  viu e ir juntando.
- Se uma leitura falha e o código grava só o pedaço novo, o histórico de meses some. E não volta.
- O app e a tarefa agendada do sistema podem gravar ao mesmo tempo.

**A solução (`analisegrafica/cache.py`):**
- `acumular_serie(chave, novo)`:
  - **lê, junta e grava** sob trava por chave (dentro do processo) e um arquivo `.lock` (entre processos);
  - junta sem duplicar o índice, e o dado novo vence no mesmo instante;
  - **nunca troca o histórico pelo pedaço novo**: se o arquivo está preso, devolve a junção na memória e não grava desta
    vez;
  - se está corrompido, guarda o arquivo como `.corrompido-<data>` para conferir e recomeça.
- Gravação atômica: escreve num `.tmp` ÚNICO por gravação e troca (`os.replace`). Um `.tmp` por chave fazia duas
  gravações simultâneas escreverem no mesmo arquivo; foi um achado de revisão, já corrigido.
- `memo`: calcula UMA vez por chave. Quem chega junto espera e reaproveita (single-flight), o que dá menos pedidos ao
  Yahoo, que recusa pedidos simultâneos demais.

**"Serve o velho e atualiza por trás" (stale-while-revalidate), só na borda (`analisegrafica/api/servicos.py`, `memo_ttl`):**
- **O comportamento:** vencida a validade, a tela recebe NA HORA o último valor, e o recálculo roda em segundo plano.
- **O bug que a revisão achou:**
  - um `memo_ttl` chamado DENTRO do cálculo de outro devolvia o valor velho;
  - o de fora gravava o resultado como novo, com o relógio zerado;
  - o dado velho ficava mais uma validade inteira.
- **A correção:** dentro de um cálculo, o valor vencido é recalculado ali mesmo.
- **A idade do dado:** cada valor carrega `dados_de` (a hora do dado mais antigo usado nele), e a API devolve isso no
  cabeçalho `X-Analise-Dados-De`.
- **Os limites:**
  - no máximo 3 recálculos de fundo no app inteiro;
  - no máximo 256 chaves por função, saindo a calculada há mais tempo.

**Onde:** `analisegrafica/cache.py`, `analisegrafica/api/servicos.py`.

**Teste:** `tests/test_cache_concorrencia.py`, com gravações concorrentes, leitura que falha sem perder histórico e "o
velho só na borda".

**Pergunta provável: "Por que pickle e não um banco?"**
- São séries do pandas lidas inteiras, por uma pessoa, num computador.
- O pickle é o formato nativo e o mais rápido para isso.
- O risco do pickle (executar código ao ler) não se aplica: o arquivo é gerado pelo próprio app, numa pasta do usuário
  fora de pastas sincronizadas.
- Para vários usuários, o caminho seria Parquet ou um banco de séries temporais.

---

## 3. A linguagem das fórmulas do Rastreador (uma DSL sem `eval`)

**O problema.** O usuário quer escrever condições como `ifr(14) < 30 e fechamento > mm(fechamento, 200)` (ou, na
grafia em inglês, `ta.rsi(close, 14) < 30 and close > ta.sma(close, 200)`) e ver quem passa agora, em 500 ativos. Rodar
o texto com `eval` seria execução remota de código.

**A solução (`analisegrafica/analise/formula.py`):**
1. **Normalização:**
   - minúsculas, sem acento;
   - "e/ou/não" viram "and/or/not";
   - `ta.rsi` vira `ifr`;
   - só um conjunto fechado de caracteres passa.
2. **`ast.parse` só monta a árvore. Nada é executado.** Cada nó passa por uma lista FECHADA:
   - números, + − × ÷, comparações, e/ou/não;
   - `x[k]` (k barras atrás, com k número fixo);
   - as séries de preço e as funções do catálogo (`FUNCOES`).

   Fica de fora: atributo, chamada de nome desconhecido, palavra-chave e texto entre aspas.
3. **Tipos conferidos ANTES de avaliar:** número, série e condição. `ifr(14) + (close > 3)` é recusado com uma mensagem
   que diz o que corrigir.
4. **Limites:** 400 caracteres, 120 nós, janelas de 1 a 1000 barras. Uma fórmula não derruba o servidor.
5. **Compilação:**
   - a árvore validada vira funções Python NOSSAS, avaliadas de forma vetorizada sobre um painel (barras × ativos) do
     pandas;
   - cada valor numa barra usa só barras até ela;
   - indicador sem histórico sai NaN, e comparação com NaN é falsa.

**Onde:** `analisegrafica/analise/formula.py`, `analisegrafica/analise/rastreador.py` (quem passa agora e o estudo contra a taxa-base).

**Teste:** `tests/test_rastreador.py`, com fórmulas válidas e inválidas e tentativas de fuga (`__import__`, atributo,
lambda, texto…).

**Pergunta provável: "Por que não Pine Script?"** Pine é a linguagem fechada de outra plataforma. Uma linguagem própria
e pequena é auditável, e o `ast` dá o parser pronto e seguro.

---

## Perguntas difíceis (respostas curtas)

### "Por que escreveu um QR code em vez de usar uma biblioteca?"
- **Contexto:** na sessão em que o botão do QR foi pedido, instalar a biblioteca `segno` não foi permitido no ambiente.
  O projeto tem a regra de dependência nova só com versão fixada e 2+ semanas de publicação.
- **Por que é defensável:**
  1. o QR leva o endereço `otpauth://` do segundo fator, que a tela também mostra em texto. Um defeito no QR faz o
     celular NÃO LER (o usuário digita a chave), não vaza nada;
  2. a parte sensível do 2º fator (o TOTP) usa `hmac` da biblioteca padrão, não o QR;
  3. a implementação foi conferida módulo a módulo contra a `segno` em 560 combinações de versão, nível e máscara;
  4. zero dependência nova = nada a mais na cadeia de suprimentos.
- **O trade-off, reconhecido:**
  - em produção, a escolha padrão é a biblioteca mantida;
  - o próprio teste de referência tinha um vetor errado (versão pequena demais para o texto, aceita em silêncio), achado
    e corrigido na revisão pública; é exatamente o risco de reinventar;
  - se a dependência for liberada, trocar pela `segno` fixada é uma linha.
- **Onde:** `analisegrafica/acesso/qrcode.py`, `tests/test_qrcode.py`.

### "Isso não é engenharia demais para um app local?"
- O app tem **contas de clientes** (o administrador cria contas para outras pessoas), alertas por e-mail e dados
  pessoais. Login, 2º fator, auditoria e LGPD vêm daí, e não de enfeite.
- O que é só do uso local ficou simples: SQLite, pickle, uma pasta do usuário.
- A segurança parecida com a do outro projeto do autor é a mesma decisão nos dois. A extração numa biblioteca própria
  está na lista do que fazer.

### "E os termos de uso do Yahoo Finance?"
- O Yahoo não tem API oficial; o app usa o `yfinance`.
- O projeto é de **uso pessoal, não comercial**, e faz poucos pedidos: cache em disco, um pedido por ativo, lote
  completo.
- Para uso comercial, o caminho é um provedor licenciado (Polygon, Databento, Nasdaq Data Link…) atrás da mesma
  interface (`analisegrafica/dados/`).
- As outras fontes são oficiais ou abertas: SEC, FINRA, FRED, Nasdaq, DefiLlama e as APIs públicas das corretoras de
  cripto.

### "Só roda no Windows?"
- **Não mais:**
  - o cofre é trocável (DPAPI no Windows, AES-256-GCM com chave mestra do gerenciador de segredos/KMS fora dele);
  - a pasta de dados é configurável (`ANALISE_PASTA_DADOS`);
  - a integração contínua roda a suíte no Windows e no Linux.
- O que continua só do Windows é opcional: a tarefa agendada do sistema e o atalho. No Linux, o equivalente é um
  `cron`/`systemd timer` chamando `python -m analisegrafica agenda executar`.

### "O BVC e o 13F não são enganosos?"
- São estimativas com atraso, e a tela diz isso NO TOPO do painel "Para onde o capital está indo", com ícone e texto, não
  só no rodapé:
  - o BVC estima o lado comprador × vendedor pelo preço e volume de cada barra (não é o livro de ofertas);
  - o 13F é trimestral, sai até 45 dias depois do fim do trimestre e mostra só posições compradas (a tela mostra de
    qual trimestre é o dado).
- A validação mostra quanto o fluxo estimado ajuda:
  - para prever movimento forte em qualquer direção, ajuda **pouco** (AUC de 0,55 para 0,56);
  - para prever a direção do dia seguinte, **nada**.

### "Como você usou a IA, e como garante que entende o código?"
- **Ferramenta:** Claude Code, como par de programação, em sessões curtas e documentadas.
- **Papel do autor:**
  - os requisitos e as decisões de produto;
  - as perguntas a cada etapa;
  - a revisão.
- **Registros:** cada decisão técnica tem um ADR em `docs/arquitetura.md`, com contexto, decisão e consequência.
- **Revisões:** com agentes de código e de segurança. Os achados viraram testes, e o relatório está em
  `docs/auditoria_ecc_2026-11.md`.
- **As três partes acima** são as que o autor defende de ponta a ponta.
