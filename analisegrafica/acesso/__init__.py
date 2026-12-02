"""Controle de acesso do Análise Gráfica: contas de ADMINISTRADOR e de CLIENTE.

Mapa dos controles ISO/IEC 27001:2022 / 27002 e LGPD em `docs/seguranca/`.
- `senhas`    hash scrypt e política de senha
- `totp`      segundo fator (RFC 6238)
- `banco`     SQLite em %LOCALAPPDATA%/AnaliseGrafica (fora do git e do OneDrive)
- `auditoria` registro encadeado por hash, retenção de 180 dias
- `contas`    login, sessões, bloqueio, primeiro acesso, direitos do titular, administração
- `politica`  a tabela de quem acessa o quê (negado por padrão)
- `aviso`     aviso de privacidade (LGPD), versionado
"""
