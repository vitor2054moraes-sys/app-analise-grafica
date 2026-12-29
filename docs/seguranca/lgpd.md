# LGPD — registro das operações de tratamento (art. 37) e como os direitos são atendidos

**Controlador e encarregado:** o administrador do Análise Gráfica (pessoa física dona do app).
Os contatos dele **não** ficam no repositório (regra de privacidade do projeto); os clientes
falam com ele diretamente.

## 1. Dados pessoais tratados

| Dado | Titular | Finalidade | Base legal (art. 7º) | Onde fica | Retenção |
|---|---|---|---|---|---|
| Nome, e-mail | cliente, admin | identificar a conta e o login | V (execução do serviço) | `%LOCALAPPDATA%\AnaliseGrafica\acesso.db` (local, fora do git e do OneDrive) | enquanto a conta existir |
| Hash scrypt da senha | idem | autenticar | V | idem | idem |
| Papel, datas de criação/último acesso, estado da conta | idem | controle de acesso | V e IX (legítimo interesse: segurança) | idem | idem |
| Chave do 2º fator (opcional), cifrada pelo DPAPI do Windows | idem | autenticação forte | V | idem | até desativar |
| Sessões (hash do token, datas) | idem | manter o login | V | idem | ≤ 12 h |
| Carteiras (nome dado pelo titular a cada carteira; códigos dos ativos escolhidos e data em que entraram; sem quantidade nem valor) — desde 19/11/2026, várias desde a sessão 10 | idem | mostrar os ativos que o titular quer acompanhar, separados como ele quiser | V | idem (tabelas `carteiras` e `carteira_itens`) | até o titular tirar o ativo, apagar a carteira ou excluir a conta (apagadas junto). O nome é texto livre: o aviso pede para não pôr dado pessoal nele |
| Tempo de uso (SÓ se o titular ligar): minutos ativos por dia e por área do app, e os limites de alerta escolhidos — desde 24/11/2026 | idem | gráficos e alertas de tempo de uso para o próprio titular | V | idem (tabelas `uso_config` e `uso_tempo`) | 90 dias; apagado quando o titular pedir ou com a conta |
| Alertas de média (sessão 16) e de região de liquidez (sessão 17): regras criadas nas carteiras (média e dias, ou janela da região; ativos; margem) e os avisos disparados (ativo, dia, média ou faixa da região, preço) — desde 25/11/2026 | idem | avisar o próprio titular quando um ativo da carteira chega a uma média móvel | V | idem (tabelas `alertas_media` e `alertas_disparos`) | regras: até o titular apagar, ou com a carteira/conta; avisos: 90 dias; tudo com a conta |
| Relatórios agendados de carteira (só do administrador, sobre as carteiras DELE): o relatório de condições em Markdown — desde 24/11/2026 | idem | entregar o relatório que o administrador agendou | V | pasta local `%LOCALAPPDATA%\AnaliseGrafica\relatorios_carteira` (fora do OneDrive e do git) | os 12 últimos por carteira; apagados junto com a carteira ou a conta |
| Relatórios por e-mail (sessão 20; SÓ do administrador, SÓ nos agendamentos marcados): o relatório agendado (análise gráfica ou relatório de condições de uma carteira DELE) enviado pela conta de e-mail que ele configurou — desde 26/11/2026 | admin | entregar ao titular os relatórios que ele agendou | V (pedido do próprio titular em 26/11/2026) | sai do computador pelo SMTP com TLS para o provedor de e-mail do titular (ex.: Gmail), que passa a guardar a mensagem; conta, senha de app e destinatário em `%LOCALAPPDATA%\AnaliseGrafica\.env` | no app: nada além do relatório local e do registro de auditoria (sem endereço); no provedor: conforme a conta do titular |
| Registro de segurança (data/hora, evento, id aleatório da conta, IP local) | idem | segurança, apuração de incidentes | IX e II (obrigação de segurança, art. 46) | idem | **180 dias** (apagado automaticamente) |
| Nome e e-mail para a SEC (`SEC_USER_AGENT`) | admin | identificação exigida pela SEC para baixar 13F | V (autorizado pelo próprio titular em 15/11/2026) | `%LOCALAPPDATA%\AnaliseGrafica\.env` | até o admin remover |

**Só no navegador de quem usa (nunca no servidor):** posições da carteira (quantidade, preço pago), carteira simulada, capital da Gestão de risco e escolhas do relatório da carteira (`web/src/util/guardado.ts`). "Excluir minha conta" apaga essas chaves do navegador em que a exclusão foi feita (29/12/2026, `testes/guardado.test.mjs`); o aviso `2026-12-29` diz isso ao titular.

**Não há**: dados sensíveis (art. 5º II), dados de crianças, perfilamento, marketing, venda ou
compartilhamento com terceiros. Os dados de conta não saem do computador.

## 2. Princípios (art. 6º)

- **Finalidade e adequação:** só autenticação e segurança.
- **Necessidade:** só nome e e-mail; nada de CPF, telefone ou endereço.
- **Transparência:** aviso de privacidade versionado (`analisegrafica/acesso/aviso.py`), com ciência
  registrada na conta antes do primeiro uso.
- **Segurança e prevenção:** controles em `docs/seguranca/controles-iso27001.md`.
- **Responsabilização:** registro de auditoria encadeado e assinado (HMAC, chave fora do banco); testes automáticos.

## 3. Direitos do titular (art. 18) — onde estão no app

| Direito | Como o titular exerce | Implementação |
|---|---|---|
| Confirmação e acesso (I, II) | Minha conta → "Ver os dados que o app guarda sobre mim" | `GET /api/conta/dados` |
| Correção (III) | Minha conta → Nome (e-mail: pelo admin) | `PUT /api/conta` |
| Portabilidade (V) | Minha conta → "Baixar meus dados (JSON)" | `GET /api/conta/dados/exportar` |
| Eliminação (VI) | Minha conta → "Excluir minha conta" (pede a senha) | `POST /api/conta/excluir` |
| Informação sobre compartilhamento (VII) | aviso de privacidade: não há | — |
| Revogação / oposição (IX, §2º) | excluir a conta; demais pedidos ao admin | — |

**Após a exclusão:** a linha da conta e as sessões são apagadas. Os registros de segurança
restantes ficam até o fim da retenção só com o id aleatório — sem a conta, ele não identifica
mais ninguém (o registro nunca guardou nome nem e-mail; o teste
`test_lgpd_acesso_portabilidade_correcao_e_eliminacao` confere isso).

## 4. Incidentes (art. 48)

Em suspeita de acesso indevido: (1) desativar a conta e encerrar as sessões na aba
Administração; (2) conferir a integridade do registro de auditoria; (3) exportar os registros
do período; (4) avaliar o risco aos titulares e, se relevante, comunicar a ANPD e os titulares
em prazo razoável.

## 5. Segurança no desenvolvimento

- Nenhum dado pessoal no git (guarda em commit e push; `.env` e bancos ignorados e bloqueados).
- Nada pessoal na pasta sincronizada pelo OneDrive (desde 17/11/2026): tudo em `%LOCALAPPDATA%\AnaliseGrafica`. Cópias de
  segurança: 14 mais recentes na mesma pasta local; ao copiar para um disco externo, use um disco cifrado.
- Testes não usam o banco real: `tests/conftest.py` isola tudo em pasta temporária.
