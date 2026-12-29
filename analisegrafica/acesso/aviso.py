"""Aviso de privacidade (LGPD art. 6º VI, art. 9º) — versionado; a ciência fica registrada na conta."""
from __future__ import annotations

from .auditoria import RETENCAO_DIAS
from .contas import AVISO_VERSAO

TEXTO = f"""# Aviso de privacidade — Análise Gráfica

**Versão {AVISO_VERSAO}.** Este aplicativo roda no computador do administrador e não envia os seus
dados de conta para nenhum serviço externo. A única saída é o e-mail: os relatórios e alertas que o administrador ligar
para ELE MESMO e, SÓ se VOCÊ ligar e confirmar, os SEUS alertas no e-mail da SUA conta (veja abaixo).

## Quais dados guardamos
- **Nome e e-mail** — para identificar a sua conta.
- **Senha** — só como *hash* scrypt (irreversível); ninguém, nem o administrador, consegue lê-la.
- **Papel da conta** (cliente ou administrador), data de criação e do último acesso.
- **Segundo fator** (se você ativar) — a chave do aplicativo autenticador.
- **Registros de segurança**: data e hora de entradas, saídas, tentativas erradas e mudanças na conta,
  com o endereço de rede local de onde vieram. Nunca a senha.
- **Carteiras** — o nome que você der a cada carteira e os ativos que você escolher acompanhar, com a data
  em que entraram (só o código do ativo; nada de quantidade, preço pago ou valor). Você cria, renomeia, apaga,
  põe e tira quando quiser. Evite pôr dados pessoais no nome da carteira.
- **Tempo de uso** — SÓ se você ligar em "Tempo de uso": quantos minutos você usou o app por dia e em qual área
  (Ativo, Mercado, Carteiras, Sistema), e os limites de alerta que você escolher. Só você vê; apagado depois de 90 dias,
  quando você pedir ou junto com a conta.
- **Alertas (médias, regiões de liquidez, suporte e resistência, preço-alvo)** — as regras que você cria numa carteira
  (qual média, de quantos dias, qual janela, ou o preço-alvo e se é para avisar quando subir ou cair até ele, para quais
  ativos) e os avisos que elas deram (ativo, dia, nível, preço). Só você vê; os avisos ficam 90 dias; as regras saem com
  a carteira, e tudo sai junto com a conta.
- **Rastreadores salvos** — as fórmulas do Rastreador que você salvar (nome, fórmula, onde procurar, tempo gráfico e, se
  escolher, uma carteira sua) e os avisos que elas deram (ativo, barra, preço). Só você vê; os avisos ficam 90 dias; o
  rastreador de uma carteira sai com ela, e tudo sai junto com a conta.
- **Relatórios por e-mail** — SÓ para o administrador e SÓ nos agendamentos em que ele marcar "Enviar por e-mail": o
  relatório agendado (análise gráfica ou relatório de condições de uma carteira DELE, com os códigos dos ativos) sai pela
  conta de e-mail que ele mesmo configurou neste computador, para o endereço que ele escolheu. A partir daí a mensagem
  fica também com o provedor de e-mail dele (por exemplo, o Gmail), sob as regras desse provedor. A conta, a senha de app e
  o destinatário ficam só no arquivo `.env` deste computador; o app nunca os mostra de volta.
- **Alertas por e-mail** — cada pessoa recebe SÓ os PRÓPRIOS alertas (das carteiras e dos rastreadores salvos dela):
  - **Você (cliente):** desligado até VOCÊ ligar em Alertas → Receber por e-mail e escolher o que receber (preço-alvo,
    médias, regiões, suporte e resistência, rastreadores salvos) — e só se o administrador tiver liberado o envio. Antes
    do primeiro alerta, o app manda um código para o e-mail da sua conta e você o digita na tela (assim nada vai para um
    endereço errado). Vão só os avisos de DEPOIS que você ligou, no máximo um e-mail por rodada e alguns por dia. Saem
    pela conta de e-mail que o administrador configurou neste computador — **você verá o endereço dela como remetente**
    — e ficam também com o provedor dessa conta (por exemplo, o Gmail) e com o provedor do seu e-mail. Desligue quando
    quiser, na mesma tela. Guardamos: se está ligado, os tipos escolhidos, quando você ligou e confirmou, um resumo
    (hash) do endereço confirmado — não o endereço de novo — e quantos e-mails saíram no dia.
  - **Administrador:** os alertas dele, se ele ligar "Enviar também os meus alertas", para o destinatário que ele
    configurou.
  - O conteúdo é o mesmo da tela: código do ativo, o que aconteceu, o nível e o preço, e o nome da carteira. O app anota
    em cada aviso se e quando ele foi por e-mail; os avisos continuam com o prazo de 90 dias. Os alertas de uma pessoa
    NUNCA vão para o e-mail de outra.

## O que fica só no seu navegador
Algumas coisas nunca vão para o servidor: as **posições** da carteira (quantidade e preço pago), a **carteira simulada**, o
**capital da Gestão de risco** e as escolhas do relatório da carteira. Elas ficam guardadas neste navegador, sem senha: num
computador que outras pessoas usam, use um perfil do navegador só seu. Ao **excluir a sua conta**, o app as apaga deste
navegador; noutro navegador em que você as tenha usado, apague os dados do site nele. O tema, o idioma e os ajustes da tela
também ficam no navegador e não identificam você.

## Para quê (finalidade) e com que base legal
Autenticar você, proteger o acesso e guardar as carteiras que você montou (LGPD art. 7º, V — execução do serviço que você usa — e IX —
legítimo interesse na segurança); entregar ao administrador, por e-mail, os relatórios que ele mesmo agendou e os
alertas dele mesmo, quando ele ligar (art. 7º, V); e mandar os SEUS alertas ao seu e-mail, só com o seu consentimento
(art. 7º, I), que você pode retirar a qualquer momento, sem custo, desligando o envio (art. 8º, § 5º).
Não usamos os dados para marketing, perfilamento ou venda, e não compartilhamos com terceiros além dos provedores de
e-mail: o da conta que o administrador usa para enviar e o de quem recebe.

## Por quanto tempo
- Conta: enquanto existir. Você pode excluí-la quando quiser.
- Sessões: no máximo 12 horas (caem antes por inatividade).
- Alertas por e-mail: a sua escolha fica enquanto a conta existir (ou até você desligar); o código de confirmação vale
  30 minutos e é guardado só como hash.
- Registros de segurança: **{RETENCAO_DIAS} dias**, depois são apagados automaticamente. Após a
  exclusão da conta, os registros restantes ficam só com um código aleatório que não identifica mais você.

## Seus direitos (LGPD art. 18)
Em **Minha conta** você pode: ver todos os dados que guardamos (confirmação e acesso), baixá-los em
arquivo (portabilidade), corrigir o seu nome (correção) e excluir a sua conta (eliminação). Para
qualquer outro pedido, fale com o administrador do sistema, que é o controlador e o encarregado
desses dados.

## Segurança (LGPD art. 46)
Senhas com hash scrypt, sessões que expiram, bloqueio após tentativas erradas, segundo fator
opcional, registros encadeados à prova de alteração e acesso separado entre clientes e administrador.

*As análises do app são estatísticas sobre dados públicos de mercado e não são recomendação de investimento.*
"""


def obter() -> dict:
    return {"versao": AVISO_VERSAO, "markdown": TEXTO}
