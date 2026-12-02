# Controles de segurança — ISO/IEC 27001:2022 (Anexo A) e ISO/IEC 27002:2022

Declaração de aplicabilidade **resumida** do Análise Gráfica (16/11/2026). O app roda localmente
(`127.0.0.1:8765`) no computador do administrador; clientes têm contas próprias criadas por ele.
Cada linha diz **o que foi implementado e onde**, para auditoria e manutenção. Controles
organizacionais que dependem de pessoas (contratos, treinamento, RH) estão fora do código e
marcados como "processo".

## Papéis

| Papel | Quem | O que pode |
|---|---|---|
| **Administrador** | o dono do app | tudo: contas, bilhetes (cartas do projeto), agenda, configuração `.env`, auditoria das fontes e do código, registro de auditoria, documentação da API |
| **Cliente** | contas criadas pelo administrador | análises (visão geral, gráfico, setups, valor de mercado, radar), verificar um site, a própria conta |

A tabela que o servidor aplica está em `analisegrafica/acesso/politica.py` (fonte única); o teste
`tests/test_acesso.py` percorre **todas** as rotas e prova que nenhuma abre sem login e que o
cliente não entra em nenhuma área do administrador.

## Controles

| Controle | Como está atendido | Onde |
|---|---|---|
| **5.15 Controle de acesso** | Negado por padrão: middleware aplica a política antes de qualquer rota; só 5 rotas públicas (saúde, estado, login, primeiro acesso, aviso de privacidade) | `api/app.py` `_controle_acesso`, `acesso/politica.py` |
| **5.16 Gestão de identidade** | Uma conta por pessoa, e-mail único, id aleatório; contas desativáveis e excluíveis | `acesso/contas.py` |
| **5.17 Informação de autenticação** | Senha provisória aleatória mostrada uma vez e troca obrigatória; política (12+ caracteres, recusa comuns/repetitivas/com nome ou e-mail); hash **scrypt** (N=2¹⁷); nunca em log | `acesso/senhas.py` |
| **5.18 Direitos de acesso** | Provisionamento só pelo admin; revisão na aba Administração; mudança de papel ou desativação derruba as sessões na hora | `contas.criar_usuario` / `alterar_usuario` |
| **5.33 Proteção de registros** | Bilhetes (cartas do projeto) só para o admin; registro de auditoria encadeado e assinado (HMAC) | `politica.ADMIN`, `acesso/auditoria.py` |
| **5.34 Privacidade e dados pessoais** | LGPD: ver `docs/seguranca/lgpd.md` | `acesso/aviso.py`, `contas.meus_dados` / `excluir_conta` |
| **8.2 Acesso privilegiado** | Papel admin separado; sessão ociosa de 15 min (cliente: 30) — só uso real renova (consultas automáticas da tela não contam); 2º fator TOTP disponível e recomendado; o último admin não pode ser rebaixado, desativado ou excluído | `contas.OCIOSIDADE`, `acesso/totp.py` |
| **8.3 Restrição de acesso à informação** | Cada rota classificada (pública / usuário / admin) no middleware E declarada na própria rota (`papel(...)`), com teste que exige as duas iguais; `/openapi.json` só para o admin; Swagger desligado (usava CDN) | `politica.classificar` |
| **8.5 Autenticação segura** | Erro genérico e tempo igual com ou sem conta; bloqueio após 5 erros (15 min, dobrando até 24 h); limite gravado no banco por endereço+e-mail (10/10 min) e por endereço (100/10 min); cookie `HttpOnly` + `SameSite=Strict`; token aleatório de 256 bits guardado só como hash; expiração por inatividade e absoluta (12 h); TOTP sem reuso | `contas.login`, `rotas_acesso` |
| **8.8 Vulnerabilidades técnicas** | Trivy nas dependências (Python com versões travadas em `requirements-travado.txt`, npm com `package-lock.json`); achados de 16/11/2026 corrigidos (Starlette 3 CVEs altas, DOMPurify 23 CVEs) | `analisegrafica/varredura.py`, `saida/varredura_codigo_*.md` |
| **8.9 Gestão de configuração** | Segredos só no `.env` local, gravados pela tela do admin e nunca devolvidos; dependências fixadas | `ambiente.py`, `requirements*.txt` |
| **8.12 Prevenção de vazamento** | Guarda de privacidade em todo commit e push (dados pessoais, `.env`, bancos, `dados_app/`); dados pessoais em `%LOCALAPPDATA%\AnaliseGrafica`, fora do OneDrive + gitleaks no pre-commit | `.githooks/` |
| **8.13 Backup** | Cópia do banco de contas ao abrir o app e a cada 24 h, pela API de backup do SQLite, com integridade conferida e a chave da auditoria junto; 14 mais recentes; restauração testada (`contas restaurar`) | `acesso/banco.py`, Administração → Cópias de segurança |
| **8.15 Registro (logging)** | Login, falhas, bloqueios, logout, troca de senha, mudanças de conta, acesso negado, alteração de configuração, varredura; sem senha/token/e-mail; IP local | `acesso/auditoria.py` |
| **8.16 Monitoramento** | Tela "Registro de auditoria" com destaque para falhas, bloqueios e acessos negados; verificação da integridade da cadeia | `funcionalidades/admin/AbaAdmin.tsx` |
| **8.20–8.22 Segurança de rede** | Servidor só em `127.0.0.1`; Host confiável (anti DNS-rebinding); CORS só do próprio app | `api/app.py` |
| **8.23 Filtragem web** | Verificador de sites com 8 ferramentas; recusa IP interno (anti-SSRF) | `dados/seguranca.py` |
| **8.24 Criptografia** | scrypt para senhas; SHA-256 para tokens; HMAC-SHA256 na cadeia de auditoria com chave cifrada pelo DPAPI do Windows (fora do banco); segredo do 2º fator cifrado pelo DPAPI; HMAC-SHA1 do TOTP (padrão RFC 6238); `secrets` para aleatoriedade | `acesso/` |
| **8.25–8.29 Desenvolvimento e testes seguros** | Semgrep (OWASP Top 10, Python, TypeScript/React, segredos) + gitleaks + Trivy num comando; 90+ testes automáticos, incluindo os de segurança; tratamento de erro sem detalhe interno na resposta (8.28) | `python -m analisegrafica varredura`, `tests/` |
| **8.28 Codificação segura** | Sem `eval` (regras de setup em gramática fechada); SQL só parametrizado; HTML do markdown passa pelo DOMPurify; caminho de arquivo validado ANTES de tocar o disco (UNC/NTLM) | `analise/regras.py`, `api/app.py` |
| **8.32 Gestão de mudanças** | Commits por etapa, mensagem descritiva, bilhete de sessão, branch por sessão, sem push sem pedido | `bilhetes/sessoes/` |
| 5.24–5.28 Incidentes | **Processo**: em suspeita, o admin desativa a conta, encerra sessões, exporta o registro de auditoria e verifica a cadeia | aba Administração |
| 6.x Pessoas | **Processo**: entregar senha provisória por canal seguro; revisar contas periodicamente | — |
| 7.x Físico | **Processo**: o computador do admin com bloqueio de tela e disco criptografado (BitLocker recomendado — o banco `%LOCALAPPDATA%\AnaliseGrafica\acesso.db` e os backups ficam nele) | — |

## Fora do escopo atual (próximos passos se o app for exposto na rede)

- **HTTPS** obrigatório (o cookie passa a sair com `Secure` automaticamente quando o pedido é https).
- Cabeçalho `Strict-Transport-Security` e certificado válido.
- Backup cifrado do banco de contas.
- Recuperação de senha por e-mail (hoje: o admin redefine).
