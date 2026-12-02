# Verificação dos 14 ataques "fáceis" (01/12/2026)

Pedido do usuário: *"Nos dois sites, faça uma verificação desses pontos, que podem ser facilmente feitos para acessar e
modificar coisas do site dentro do que o app pode fazer"*.

**Como:** cada ponto virou um teste que ataca o app como um atacante faria (`tests/test_ataques_comuns.py`), contra uma
instância de teste com banco temporário e contas falsas. O banco real não foi tocado. Os testes rodam em toda bateria
daqui em diante.

**Resultado:** nenhum dos 14 abriu acesso ou mudança indevida. Não foi preciso mudar código do app.

| # | Ataque | Resultado | Como foi conferido (teste) |
|---|---|---|---|
| 1 | Digitar `/admin` | ✓ fechado | Sem login: Bilhetes, Agenda, Configurações, usuários e `/openapi.json` respondem 401. Cliente logado recebe 403 (e a tentativa fica na auditoria). `/docs` e `/admin` mostram só a tela, sem dado: o Swagger está desligado. (`test_1_digitar_admin`) |
| 2 | Trocar o ID na URL | ✓ fechado | Carteira, alerta e ativo de outra pessoa respondem 404 em ler, mudar e apagar. O dono continua vendo. (`test_2_trocar_o_id`) |
| 3 | Chave de API no navegador | ✓ nenhuma | O JavaScript compilado (`web/dist`) não traz chave, token nem senha. A configuração do `.env` (senha de app do e-mail, chaves do VirusTotal etc.) nunca volta na API, nem para o administrador. (`test_3_…`) |
| 4 | Mudar o preço | — não se aplica | Não há venda nem preço. O ponto parecido: o preço-alvo do alerta só aceita valor maior que zero e até US$ 10 milhões. As "Posições" (quantidade e preço pago) ficam só no seu navegador e o servidor não as usa. (`test_4_e_5_…`) |
| 5 | Comprar -1 item | — não se aplica | Mesmo caso. Média negativa, margem negativa ou acima de 5%, lista de médias grande demais e nome de carteira longo demais são recusados (422). |
| 6 | Digitar "Pix pago" | — não se aplica | Não há pagamento. O ponto parecido: mandar `"confirmado": true` ao ligar os alertas por e-mail é ignorado, e o envio só começa com o código que chegou no e-mail. (`test_6_…`) |
| 7 | Cupom 100 vezes | — não se aplica | Não há cupom. O ponto parecido: o código de confirmação do e-mail vale uma vez, e a segunda tentativa com o mesmo código é recusada. (`test_7_…`) |
| 8 | Premium sem pagar | — não se aplica | Não há plano pago. O ponto parecido: o cliente não usa o que é do administrador (configuração, e-mail de teste, agenda, usuários, auditoria das fontes). (`test_8_…`) |
| 9 | Admin no cadastro | ✓ fechado | Não existe cadastro aberto: as contas são criadas pelo administrador. Mandar `"papel": "admin"` ao trocar o nome é ignorado. O "primeiro acesso" não funciona com o administrador já criado. (`test_9_…`) |
| 10 | Adivinhar o código | ✓ fechado | Senha errada repetida → 429 (a mesma resposta com ou sem conta). Chutar o código do primeiro acesso → 429. Código de e-mail: 5 tentativas e 3 códigos por hora (sessão 27). (`test_10_…`) |
| 11 | Mandar a IA ignorar | ✓ não se aplica | O app não usa IA. A entrada parecida é a fórmula do Rastreador, numa linguagem própria conferida por lista fechada: `__import__`, `open`, `exec`, `.__class__` e frases soltas são recusados, e nada é executado. (`test_11_…`) |
| 12 | Script no usuário | ✓ fechado | Nome com `<script>` é recusado. A tela (React) escreve tudo como texto. Os dois únicos lugares que montam HTML (aviso de privacidade e bilhetes) passam pelo DOMPurify. (`test_12_…`) |
| 13 | Senhas no GitHub | ✓ nenhuma | O projeto não tem servidor remoto (nada foi publicado). Nenhum `.env`, chave ou banco aparece no histórico do git. Gitleaks: 0. A guarda de privacidade roda em todo commit e push, e o `test_privacidade.py` varre o que está versionado. (`test_13_…`) |
| 14 | Abrir teu banco de dados | ✓ fechado | O banco fica em `%LOCALAPPDATA%\AnaliseGrafica`, fora do projeto e do OneDrive. Caminhos como `/acesso.db`, `/../.env`, `%2e%2e`, `/assets/..%2f` e caminho de rede (`\\servidor`) não entregam arquivo nenhum. O app só atende o próprio computador. Senhas e códigos estão como hash; a senha de app do e-mail e o 2º fator, cifrados pelo DPAPI. (`test_14_…`) |

## O que fica de atenção (não é brecha hoje)
- O banco de contas e carteiras não é cifrado inteiro. Quem entra na SUA conta do Windows consegue abrir o arquivo, mas
  só vê hashes de senha e as listas de ativos. Os segredos (senha de app, 2º fator) estão cifrados.
- Antes de abrir o app para fora deste computador, serão necessários:
  - HTTPS;
  - limite de tentativas por endereço de verdade (hoje todo acesso vem de 127.0.0.1).
