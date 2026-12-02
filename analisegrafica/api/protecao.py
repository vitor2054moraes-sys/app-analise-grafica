"""Cabeçalhos de segurança HTTP do próprio app (critérios do securityheaders.com).

Módulo neutro: usado por api/app.py (aplica) e api/servicos.py (mostra a nota
do próprio app na aba Segurança), sem import circular. HSTS não se aplica:
o app é http em 127.0.0.1.
"""
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
       "object-src 'none'")
CABECALHOS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
# Sem exceções: o Swagger/ReDoc (que buscavam scripts numa CDN externa, rodando com a sessão do admin)
# foram desligados em 17/11/2026; a especificação continua em /openapi.json (só admin, JSON puro).
SEM_CSP: tuple[str, ...] = ()
