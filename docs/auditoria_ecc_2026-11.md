# Revisão do site com os agentes do ECC — 26/11/2026 (sessão 22)

Feita com o **ECC (everything-claude-code) v2.2.3**. O repositório completo está em
`%USERPROFILE%\repos\everything-claude-code`, fora do projeto.

**Como foi feita:**
- Quatro grupos de agentes do ECC rodaram em paralelo, **só lendo** o código do `main`. Cada um seguia a definição do agente
  no repositório.
- Os grupos foram interrompidos pelo limite de uso da conta e retomados depois que ele voltou.
- Cada achado foi conferido no código antes de corrigir.
- As correções vieram com testes: **286 → 301+ testes**.
- Status: **✓ corrigido** · **◐ em parte** · **○ pendente** (com o motivo).

## 1. Segurança — security-reviewer + fastapi-reviewer

Nenhum achado crítico ou alto.

| # | Sev. | Achado | Status |
|---|---|---|---|
| 1 | média | O verificador de sites seguia redirecionamentos para qualquer lugar e resolvia o DNS de novo (SSRF para 127.0.0.1 e para a rede local; DNS rebinding) | ✓ Agora conecta no IP já conferido e segue os saltos à mão, só https:443 e só IP público (`seguranca._conexao_publica`, `get_seguro`, `proximo_salto`) |
| 2 | média | Trocar o servidor SMTP não pedia a senha de novo: quem tivesse a sessão do admin levava a senha de app | ✓ Mudar servidor, porta, conta ou destinatário exige a senha de app junto; servidor por IP é recusado |
| 3 | média | `/seguranca/verificar` sem limite podia esgotar as threads do app | ✓ No máximo 2 verificações ao mesmo tempo e 20 por hora por pessoa (HTTP 429) |
| 4 | baixa | A senha pedida com a sessão aberta (desligar o 2º fator, excluir a conta) não tinha limite nem bloqueio | ✓ Limite, bloqueio e contagem de falhas iguais aos do login. Sessão 24: conta bloqueada e e-mail sem conta têm a MESMA resposta na MESMA tentativa (limite por e-mail = MAX_FALHAS; login certo zera). O limite "por endereço" segue sendo 127.0.0.1 (app local; por isso existe o limite por e-mail) |
| 5 | baixa | `testserver` aceito no TrustedHost em produção | ✓ Só durante os testes. ○ O CORS da porta 5173 continua (não tem efeito prático) |
| 6 | baixa | `SMTP_SENHA` em texto puro no `.env` | ✓ Cifrada pelo DPAPI do Windows |
| 7 | baixa | Agenda na pasta do projeto (OneDrive) com nome de carteira; vários admins veem tudo | ✓ A agenda foi para `%LOCALAPPDATA%\AnaliseGrafica\agenda`, com migração. ○ Filtrar por dono e limpar ao rebaixar um admin: hoje só existe um admin |
| 8 | baixa | O PowerShell era chamado só pelo nome (sequestro pela pasta de trabalho) | ✓ Agora pelo caminho absoluto, e as aspas tipográficas são dobradas |

## 2. Código Python e falhas silenciosas — python-reviewer + silent-failure-hunter

| # | Sev. | Achado | Status |
|---|---|---|---|
| 1 | alta | Uma leitura da agenda que falhasse (arquivo preso pelo OneDrive) virava lista vazia, e a gravação seguinte **apagava todos os agendamentos** | ✓ Tenta 3 vezes; se não conseguir, dá erro e guarda uma cópia; nada é apagado |
| 2 | alta | O relógio engolia o erro e repetia a execução (**e-mail a cada minuto**) | ✓ Não repete o que já rodou; o erro vai para o log e para `relogio.ultimo_erro` |
| 3 | alta | Calibração vazia ou parcial ficava guardada a semana toda | ✓ Abaixo de 80% do universo não grava; a base dos movimentos parecidos responde 503 e tenta de novo |
| 4 | alta | O risco de uma carteira com ação + cripto perdia todas as segundas-feiras | ✓ Alinha os dias em comum antes de calcular o retorno |
| 5 | alta | A barra parcial do gráfico diário era tratada como fechada no relatório agendado | ✓ `validade_diario` também no histórico do gráfico |
| 6 | média | Ativo sem barra hoje aparecia com 0,00% no Valor de mercado | ✓ Vira "sem dado" |
| 7 | média | Na Gestão de risco, o stop sempre contava −1 R, mesmo com gap | ✓ Sai na abertura, como no backtest (`stop_com_gap`, `pior_r`) |
| 8 | média | ETFs de cripto fora da fonte viravam "sem ETF" | ✓ Sessão 24: `etfs_fora` e a nota dizem quem não respondeu |
| 9 | média | A classificação do ativo sem o perfil do Yahoo ficava guardada (SPY virava "ação") | ✓ Só o tipo vindo do perfil é guardado |
| 10 | baixa | "nan%" no texto; `dayofweek` (some no pandas 4) | ✓ |

## 3. Frontend e acessibilidade — react-reviewer + typescript-reviewer + a11y-architect

| # | Sev. | Achado | Status |
|---|---|---|---|
| 1 | alta | Erro numa aba derrubava o app inteiro; configuração da Gestão de risco não era validada | ✓ `LimiteErro` (ErrorBoundary) por aba e configuração conferida campo a campo |
| 2 | alta | Barras clicáveis só com mouse, e nome fixo "Saldo por período" | ✓ `BarrasDivergentes` com teclado e nome certo (Valor de mercado; sessão 24: Radar e 13F com nome próprio); bloco "Outros" do mapa pelo teclado |
| 3 | alta | Gráficos em canvas sem nome acessível e sem tabela (medo, drawdown, SOPR) | ✓ Sessão 24: `GraficoLinha` (medo, drawdown, liquidez) com nome que resume início/fim/mín./máx. e "Ver os números"; SOPR com nome e tabela semanal |
| 4 | alta | Contraste abaixo de 4,5:1 | ✓ `--apagado` claro (≈5,3:1) e escuro (#93918b, 5,1:1); sessão 24: tokens de TEXTO `--alta/baixa/compra/venda-texto` ≥ 4,5:1 (preenchimentos intactos); contador com `--marca-sobre` |
| 5 | alta | Sem ESLint (regras de hooks e de acessibilidade) | ○ Pendente: é dependência nova (regra de 2+ semanas e versão fixada); pede a decisão do usuário |
| 6 | média | Gestão de risco: o rótulo acionava o chip; campo vazio virava 0 | ✓ `fieldset`/`legend`; o campo guarda o texto e avisa quando o valor é inválido |
| 7 | média | Abas, barra de ferramentas e gaveta sem o padrão de teclado | ✓ Sessão 24: `teclasDeGrupo` (← → Home End) nas abas da área e das carteiras (tabindex móvel) e na barra do gráfico; Bilhetes viraram grupo de botões; a gaveta já tinha Esc e foco |
| 8 | média | Cotação do cabeçalho e da carteira parada | ✓ Atualiza a cada 1 min e 5 min, como consulta de fundo |
| 9 | média | ▲/▼ com sentidos opostos no RSI e no Cripto ao vivo | ✓ Sessão 24: ▲/▼ só para direção; zona do IFR = ▀ (topo) / ▄ (fundo) nas duas telas |
| 10 | média | Status só com ícone ou opacidade; erros sem `role="alert"` em 3 telas | ✓ Sessão 24: todos os `.erro` com `role="alert"` (10); histórico curto no Risco leva "*" com explicação |

**Para um trader (sugestões do agente, todas pendentes):**
- atalhos globais (`/` para a busca, `1–6` para as abas, `Ctrl+K`);
- carteira como lista lateral ao lado do gráfico;
- stop e alvo da Gestão de risco como linhas no gráfico;
- botão de alerta no cabeçalho do ativo;
- modo de densidade em todo o app;
- subnavegação na aba Liquidez.

## 4. Arquitetura e desempenho — architect + performance-optimizer

| # | Sev. | Achado | Status |
|---|---|---|---|
| 1 | alta | Cache em disco sem trava e com `.tmp` compartilhado; histórico intradiário sobrescrito | ✓ Sessão 24: `.tmp` único, cálculo único por chave, `acumular_serie` sob trava (fio + `.lock` entre processos) e nunca troca o histórico pelo pedaço novo; arquivo corrompido vai para o lado |
| 2 | alta | O "serve o velho e atualiza por trás" está empilhado: dado velho de uma camada interna é gravado como novo | ✓ Sessão 24: só na borda (dentro de um cálculo, vencido é recalculado); cada valor carrega `dados_de` e a API devolve `X-Analise-Dados-De` |
| 3 | média-alta | Cotações da carteira com a chave pelo conjunto de tickers | ✓ Sessão 24: guardadas POR ATIVO (`cotacao_v2_<ticker>`); só o que falta vai num lote, pela trava dos lotes do Yahoo |
| 4 | média | `api/servicos.py` com 1.641 linhas ("objeto deus") | ◐ Em parte. Sessão 42 (20/12/2026): extraídos o medo (`servicos_medo`), a liquidez (`servicos_liquidez`) e os setups (`servicos_setups`); `servicos.py` 2033 → 1606 linhas, mesma resposta (506 testes). Padrão: os módulos novos chamam o núcleo por `servicos.X` para o monkeypatch alcançar; ajudantes compartilhados (`so_fechados`, `_periodo_aberto`, `custo_padrao`, primitivas de gráfico, `ativo`, `_diario`) ficam no núcleo. Sessão 57 (27/12/2026): a agenda (`servicos_agenda`), 1606 → 1500 linhas, 535 testes. ○ Faltam valor de mercado e padrões/contexto/análogos. Sessão 23: os casos de uso novos já nascem em arquivos próprios (`servicos_rastreador`, `servicos_macro`) |
| 5 | média | Threads de fundo sem orçamento comum para o Yahoo | ✓ Sessão 24: no máximo 3 recálculos de fundo ao mesmo tempo no app inteiro (`FUNDO_SIMULTANEOS`) |
| 6 | média | Pacote único de ~795 kB | ✓ Abas sob demanda (386 kB no início) e `/assets` com cache longo |
| 7 | média | Respostas pesadas montadas barra a barra | ✓ Sessão 41: medido antes (dados sintéticos, sem rede) — o gráfico completo levava ~0,9 s com 9 mil barras diárias e ~1,5 s com 10 mil de 1 min, quase tudo no `limpo` e no `_tempo` de cada barra. Agora as datas saem de uma vez (`_tempos`), velas/volume/médias por colunas (`_velas_volume`, `_linhas`) e o `limpo` tem caminho rápido para os tipos simples: ~0,2 s nos dois casos (4 a 7 vezes mais rápido). `tests/test_respostas_rapidas.py` confere que a resposta é IGUAL à do código antigo |
| 8 | média | Consultas da tela não são canceladas (sem `AbortSignal`) | ✓ Sessão 24: as 58 consultas passam o `signal` do React Query ao `fetch` |
| 9 | baixa | `memo_ttl` sem limite de memória | ✓ Sessão 24: `max_chaves` (256 por função; sai o calculado há mais tempo) |
| 10 | baixa | A agenda limpa o cache de todos; "Executar agora" segura o pedido HTTP | ✓ Sessão 24: esquece só o ativo/período (`memo_ttl.esquecer`); "Executar agora" em segundo plano (202 + `executando`) |

## Próximos passos sugeridos (ordem)

Sessão 24 (27/11/2026): feitos 4.1, 4.2, 4.3, 4.5, 4.8, 4.9, 4.10, 3.2, 3.3, 3.4, 3.7, 3.9, 3.10, 2.8 e o resto do 1.4.
Ficam:
1. **ESLint** (3.5): o ESLint 9 e o typescript-eslint 8 pedem Node ≥ 18.18; aqui é 18.13. Atualizar o Node é decisão do
   usuário (instala no sistema); depois, ESLint com as regras de hooks e de acessibilidade, versão fixada.
2. **Separar `servicos.py`** (4.4), por fatias, com os testes protegendo. Sessão 42: feitas 3 fatias (medo, liquidez,
   setups; 2033 → 1606 linhas); sessão 57, a agenda (1606 → 1500). Faltam valor de mercado (o `aquecer` chama `valor_mercado`)
   e padrões/contexto/análogos (bem patch-entangled).
3. ~~Respostas pesadas montadas barra a barra (4.7)~~ — feito na sessão 41 (19/12/2026).
4. Baixos: CORS da porta 5173 (1.5, sem efeito prático); agenda por dono quando houver mais de um admin (1.7).
