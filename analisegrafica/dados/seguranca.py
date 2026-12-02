"""Verificador de sites: as 8 ferramentas que o usuário indicou (15/11/2026).

| Ferramenta              | Como o app usa                                                     | Precisa de chave? |
|-------------------------|-----------------------------------------------------------------------|-------------------|
| VirusTotal              | API v3 /domains (mais de 70 antivírus)                                 | sim: VIRUSTOTAL_API_KEY no .env |
| Google Safe Browsing    | API v4 threatMatches:find                                              | sim: GOOGLE_SAFE_BROWSING_KEY   |
| URLScan.io              | SÓ BUSCA de varreduras existentes (enviar varredura a tornaria pública) | não              |
| Whois / ICANN           | RDAP (rdap.org → registro oficial): idade do domínio                  | não               |
| SSL Labs                | API v3 com cache (a v4 exige e-mail — não enviamos o seu)             | não               |
| Security Headers        | mesmos critérios do securityheaders.com, calculados aqui (a API deles exige chave) | não  |
| Scamadviser / Trustpilot| bloqueiam robôs → link para conferência manual                        | —                 |
| Reclame Aqui            | sem API pública → link para conferência manual                        | —                 |

Cada ferramenta roda isolada (uma fora do ar não derruba as outras) e devolve
{ferramenta, status, resumo, detalhes, link}. status ∈ ok | alerta | perigo |
informativo | indisponivel | manual. O veredito do site considera só os
automáticos que não são "informativo".

Privacidade: o domínio verificado é enviado a esses serviços (é o propósito);
nenhum dado do usuário vai junto. Endereços internos (127.0.0.1, 10.x, 192.168.x…)
são recusados para o verificador não virar sonda da rede local.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote, urljoin, urlparse

import requests

from .. import ambiente, cache

UA = {"User-Agent": "Mozilla/5.0 (compatible; analise-grafica/0.4; verificador-de-sites)"}
_MULTI = {"com.br", "net.br", "org.br", "gov.br", "edu.br", "co.uk", "org.uk", "ac.uk", "com.au", "co.jp", "com.mx"}

# domínios que o próprio app consulta (auditados na aba Segurança)
FONTES = [
    ("query2.finance.yahoo.com", "Preços, opções, calendário de balanços (yfinance)"),
    ("data.sec.gov", "13F: lista de entregas dos gestores"),
    ("www.sec.gov", "13F: arquivos das carteiras"),
    ("cdn.finra.org", "Venda a descoberto diária"),
    ("api.nasdaq.com", "Calendário de IPOs"),
    ("www.federalreserve.gov", "Datas do FOMC"),
    ("www.bls.gov", "Datas do CPI"),
    ("api.alternative.me", "Fear & Greed de cripto"),
    ("www.deribit.com", "DVOL (vol. implícita BTC/ETH)"),
    ("mempool.space", "Altura do bloco (halving)"),
    ("news.google.com", "Notícias (relatório completo)"),
    ("github.com", "Repositórios de referência (trader-skill)"),
    ("api.exchange.coinbase.com", "Livro de ofertas de cripto (mapa de liquidez)"),
    ("api.kraken.com", "Livro de ofertas de cripto (reserva)"),
    ("api.binance.com", "Livro de ofertas de cripto (reserva, em USDT)"),
    ("fred.stlouisfed.org", "Juros do Fed, inflação, curvas e spread de crédito (pós-evento e Tendência macro)"),
    ("bitcoin-data.com", "SOPR do Bitcoin (modelo on-chain pronto da BGeometrics)"),
    ("fapi.binance.com", "Futuros de cripto: financiamento, contratos em aberto (squeeze)"),
    ("api.hyperliquid.xyz", "Cripto ao vivo: livro, velas, contratos em aberto e financiamento (Hyperliquid)"),
    ("www.okx.com", "Cripto ao vivo: liquidações reais de perpétuos (OKX)"),
    ("stablecoins.llama.fi", "Tendência macro: estoque de stablecoins (DefiLlama)"),
]


class AlvoInvalido(ValueError):
    pass


# ------------------------------------------------------------------ entrada
def normalizar_alvo(texto: str) -> str:
    """'https://Exemplo.com/x?y' -> 'exemplo.com'. Recusa IP privado/local e lixo."""
    t = (texto or "").strip()
    if not t or len(t) > 300:
        raise AlvoInvalido("informe um endereço como exemplo.com ou https://exemplo.com")
    host = (urlparse(t if "://" in t else f"https://{t}").hostname or "").lower().rstrip(".")
    if not host or "." not in host or any(c in host for c in " /\\@"):
        raise AlvoInvalido("endereço inválido")
    if host in ("localhost",) or host.endswith((".local", ".lan", ".internal")):
        raise AlvoInvalido("endereços internos não são verificados")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:  # não é IP literal: é um nome — segue
        ip = None
    # (fora do try: AlvoInvalido é ValueError e seria engolido pelo except acima)
    if ip is not None and not ip.is_global:
        raise AlvoInvalido("endereços internos não são verificados")
    return host


def _conexao_publica(host: str, tempo: float = 10) -> ssl.SSLSocket:
    """Resolve UMA vez, exige que TODOS os IPs sejam públicos e conecta NESSE IP, com o certificado conferido pelo nome.
    Sessão 22 (revisão ECC): antes o `requests` resolvia de novo e seguia redirecionamento para qualquer lugar — um site
    podia mandar o app para 127.0.0.1 ou para a rede local (SSRF), ou trocar o DNS entre a checagem e a conexão."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise AlvoInvalido(f"{host} não resolve") from None
    ips = [i[4][0] for i in infos]
    if not ips or not all(ipaddress.ip_address(x.split("%")[0]).is_global for x in ips):
        raise AlvoInvalido("endereços internos não são verificados")
    bruto = socket.create_connection((ips[0], 443), timeout=tempo)
    try:
        return ssl.create_default_context().wrap_socket(bruto, server_hostname=host)
    except Exception:
        bruto.close()
        raise


class _HttpsNoIp(http.client.HTTPSConnection):
    """Conexão HTTPS que usa o socket já aberto no IP conferido (não resolve o nome de novo)."""

    def __init__(self, host: str, sock: ssl.SSLSocket, tempo: float):
        super().__init__(host, 443, timeout=tempo)
        self._pronto = sock

    def connect(self):
        self.sock = self._pronto


def proximo_salto(host: str, caminho: str, local: str) -> tuple[str, str]:
    """Para onde um redirecionamento leva — só https na porta 443 e para nome/IP público (o IP é conferido na conexão)."""
    u = urlparse(urljoin(f"https://{host}{caminho}", local))
    if u.scheme != "https" or u.port not in (None, 443):
        raise AlvoInvalido("redirecionamento para fora de https na porta 443 — não seguido")
    novo = normalizar_alvo(u.hostname or "")
    return novo, (u.path or "/") + (f"?{u.query}" if u.query else "")


def get_seguro(host: str, caminho: str = "/", saltos: int = 3, tempo: float = 20) -> tuple[int, dict, str]:
    """(status, cabeçalhos, host final) de um GET https que nunca sai da internet pública."""
    for _ in range(saltos + 1):
        c = _HttpsNoIp(host, _conexao_publica(host, tempo), tempo)
        try:
            c.request("GET", caminho, headers=UA)
            r = c.getresponse()
            status, cab = r.status, dict(r.getheaders())
        finally:
            c.close()
        local = cab.get("Location") or cab.get("location")
        if status in (301, 302, 303, 307, 308) and local:
            host, caminho = proximo_salto(host, caminho, local)
            continue
        return status, cab, host
    raise AlvoInvalido("redirecionamentos demais — não seguido")


def _resolve_publico(host: str) -> bool:
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except socket.gaierror:
        return False
    return bool(ips) and all(ipaddress.ip_address(i.split("%")[0]).is_global for i in ips)


def dominio_registravel(host: str) -> str:
    partes = host.split(".")
    if len(partes) >= 3 and ".".join(partes[-2:]) in _MULTI:
        return ".".join(partes[-3:])
    return ".".join(partes[-2:])


def _r(ferramenta: str, status: str, resumo: str, link: str, **detalhes) -> dict:
    return {"ferramenta": ferramenta, "status": status, "resumo": resumo, "link": link, "detalhes": detalhes}


# ------------------------------------------------------------------ ferramentas
def whois(host: str) -> dict:
    dom = dominio_registravel(host)
    link = f"https://lookup.icann.org/pt/lookup?name={quote(dom)}"
    r = requests.get(f"https://rdap.org/domain/{quote(dom)}", headers=UA, timeout=20)
    if r.status_code == 404:
        # 404 no rdap.org = o registro desse sufixo (.me, .io…) não publica RDAP OU o domínio
        # não existe. Como o site respondeu ao TLS, é falta de dado, não sinal de risco.
        return _r("Whois / ICANN", "indisponivel", f"o registro de .{dom.split('.')[-1]} não respondeu via RDAP — "
                  "confira a idade no ICANN Lookup", link)
    r.raise_for_status()
    j = r.json()
    eventos = {e.get("eventAction"): e.get("eventDate") for e in j.get("events", [])}
    criado = eventos.get("registration")
    registrador = ""
    for ent in j.get("entities", []):
        if "registrar" in ent.get("roles", []):
            for campo in (ent.get("vcardArray") or [None, []])[1]:
                if campo and campo[0] == "fn":
                    registrador = campo[3]
    if not criado:
        return _r("Whois / ICANN", "indisponivel", f"{dom}: registro sem data de criação", link, registrador=registrador)
    idade = (datetime.now(timezone.utc) - datetime.fromisoformat(criado.replace("Z", "+00:00"))).days
    status = "perigo" if idade < 30 else "alerta" if idade < 180 else "ok"
    anos = f"{idade / 365.25:.0f} anos" if idade >= 365 else f"{idade} dias"
    return _r("Whois / ICANN", status, f"{dom} registrado há {anos} ({criado[:10]})", link,
              criado_em=criado[:10], idade_dias=idade, expira_em=(eventos.get("expiration") or "")[:10], registrador=registrador)


def ssl_labs(host: str, espera_s: int = 20) -> dict:
    link = f"https://www.ssllabs.com/ssltest/analyze.html?d={quote(host)}&hideResults=on"
    url = "https://api.ssllabs.com/api/v3/analyze"
    fim = time.time() + espera_s
    j: dict = {}
    while True:
        r = requests.get(url, params={"host": host, "fromCache": "on", "maxAge": 168, "all": "done"}, headers=UA, timeout=30)
        if r.status_code == 429 or r.status_code >= 500:
            return _r("SSL Labs", "indisponivel", f"SSL Labs ocupado (HTTP {r.status_code}); tente mais tarde", link)
        j = r.json()
        if j.get("status") in ("READY", "ERROR") or time.time() > fim:
            break
        time.sleep(5)
    if j.get("status") == "ERROR":
        return _r("SSL Labs", "alerta", f"SSL Labs não conseguiu testar: {j.get('statusMessage', '')}", link)
    if j.get("status") != "READY":
        return _r("SSL Labs", "indisponivel", "avaliação em andamento no SSL Labs — rode de novo em alguns minutos", link)
    notas = [e.get("grade") for e in j.get("endpoints", []) if e.get("grade")]
    if not notas:
        return _r("SSL Labs", "indisponivel", "sem nota (servidor não respondeu ao teste)", link)
    ordem = ["A+", "A", "A-", "B", "C", "D", "E", "F", "T", "M"]
    pior = max(notas, key=lambda n: ordem.index(n) if n in ordem else len(ordem))
    status = "ok" if pior.startswith("A") else "alerta" if pior == "B" else "perigo"
    return _r("SSL Labs", status, f"nota {pior} ({len(notas)} servidor(es))", link, notas=notas)


def tls_local(host: str) -> dict:
    """Conferência TLS feita daqui (complementa o SSL Labs quando ele está ocupado)."""
    link = f"https://www.ssllabs.com/ssltest/analyze.html?d={quote(host)}&hideResults=on"
    try:
        with _conexao_publica(host) as t:
            versao, cert = t.version(), t.getpeercert()
    except ssl.SSLCertVerificationError as e:
        return _r("TLS (conferência local)", "perigo", f"certificado inválido: {e.verify_message}", link)
    except OSError as e:
        return _r("TLS (conferência local)", "indisponivel", f"sem conexão TLS: {type(e).__name__}", link)
    expira = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    dias = (expira - datetime.now(timezone.utc)).days
    emissor = dict(x[0] for x in cert.get("issuer", ())).get("organizationName", "?")
    status = "perigo" if versao in ("TLSv1", "TLSv1.1") else "alerta" if dias < 14 else "ok"
    return _r("TLS (conferência local)", status, f"{versao}, certificado válido por {dias} dias ({emissor})", link,
              versao=versao, dias_para_expirar=dias, emissor=emissor)


CABECALHOS_SEGURANCA = ["Strict-Transport-Security", "Content-Security-Policy", "X-Frame-Options",
                        "X-Content-Type-Options", "Referrer-Policy", "Permissions-Policy"]


def nota_cabecalhos(h: dict, https: bool = True) -> tuple[str, list[str], list[str]]:
    """Mesma lógica do securityheaders.com: quantos dos 6 cabeçalhos estão presentes."""
    h = {k.lower(): v for k, v in h.items()}
    tem = []
    for nome in CABECALHOS_SEGURANCA:
        k = nome.lower()
        if k in h or (k == "x-frame-options" and "frame-ancestors" in h.get("content-security-policy", "")):
            tem.append(nome)
    faltam = [n for n in CABECALHOS_SEGURANCA if n not in tem and (https or n != "Strict-Transport-Security")]
    total = len(CABECALHOS_SEGURANCA) - (0 if https else 1)
    n = len(tem)
    nota = "A+" if n == total and total else "A" if n >= total - 1 else "B" if n >= total - 2 else \
        "C" if n >= total - 3 else "D" if n >= 2 else "E" if n == 1 else "F"
    return nota, tem, faltam


def cabecalhos(host: str) -> dict:
    link = f"https://securityheaders.com/?q={quote(host)}&hide=on&followRedirects=on"
    status, cab, _final = get_seguro(host)
    nota, tem, faltam = nota_cabecalhos(cab)
    # informativo: esses cabeçalhos protegem quem NAVEGA no site; para uma API lida
    # pelo nosso código o risco de faltarem é baixo — não entra no veredito.
    return _r("Security Headers", "informativo", f"nota {nota} (critérios do securityheaders.com, calculada aqui)", link,
              nota=nota, presentes=tem, ausentes=faltam, http=status)


def urlscan(host: str) -> dict:
    link = f"https://urlscan.io/domain/{quote(host)}"
    base = "https://urlscan.io/api/v1/search/"
    cab = {**UA}
    if ambiente.ler("URLSCAN_API_KEY"):
        cab["API-Key"] = ambiente.ler("URLSCAN_API_KEY")
    total = requests.get(base, params={"q": f"domain:{host}", "size": 1}, headers=cab, timeout=20)
    mal = requests.get(base, params={"q": f"domain:{host} AND verdicts.malicious:true", "size": 1}, headers=cab, timeout=20)
    if total.status_code == 429 or mal.status_code == 429:
        return _r("URLScan.io", "indisponivel", "limite de consultas do urlscan atingido; tente mais tarde", link)
    total.raise_for_status()
    n, nm = total.json().get("total", 0), (mal.json().get("total", 0) if mal.ok else 0)
    ultimo = (total.json().get("results") or [{}])[0].get("task", {}).get("time", "")[:10]
    if n == 0:
        return _r("URLScan.io", "informativo", "nenhuma varredura pública deste domínio", link, varreduras=0)
    status = "perigo" if nm else "ok"
    return _r("URLScan.io", status, f"{n} varreduras públicas, {nm} marcadas como maliciosas (última {ultimo})", link,
              varreduras=n, maliciosas=nm, ultima=ultimo)


def virustotal(host: str) -> dict:
    dom = dominio_registravel(host)
    link = f"https://www.virustotal.com/gui/domain/{quote(dom)}"
    chave = ambiente.ler("VIRUSTOTAL_API_KEY")
    if not chave:
        return _r("VirusTotal", "manual", "sem chave: confira no site (ou ponha VIRUSTOTAL_API_KEY no .env)", link)
    r = requests.get(f"https://www.virustotal.com/api/v3/domains/{quote(dom)}", headers={**UA, "x-apikey": chave}, timeout=20)
    if r.status_code in (401, 403):
        return _r("VirusTotal", "indisponivel", "chave do VirusTotal recusada", link)
    r.raise_for_status()
    s = r.json()["data"]["attributes"].get("last_analysis_stats", {})
    mal, sus = int(s.get("malicious", 0)), int(s.get("suspicious", 0))
    total = sum(int(v) for v in s.values())
    status = "perigo" if mal >= 2 else "alerta" if mal or sus else "ok"
    return _r("VirusTotal", status, f"{mal} de {total} antivírus marcam como malicioso, {sus} como suspeito", link, **s)


def safe_browsing(host: str) -> dict:
    link = f"https://transparencyreport.google.com/safe-browsing/search?url={quote(host)}&hl=pt-BR"
    chave = ambiente.ler("GOOGLE_SAFE_BROWSING_KEY")
    if not chave:
        return _r("Google Safe Browsing", "manual", "sem chave: confira no site (ou ponha GOOGLE_SAFE_BROWSING_KEY no .env)", link)
    corpo = {"client": {"clientId": "analise-grafica", "clientVersion": "0.4"},
             "threatInfo": {"threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"],
                            "platformTypes": ["ANY_PLATFORM"], "threatEntryTypes": ["URL"],
                            "threatEntries": [{"url": f"https://{host}/"}, {"url": f"http://{host}/"}]}}
    r = requests.post(f"https://safebrowsing.googleapis.com/v4/threatMatches:find?key={quote(chave)}", json=corpo, timeout=20)
    if r.status_code in (400, 403):
        return _r("Google Safe Browsing", "indisponivel", "chave do Google recusada", link)
    r.raise_for_status()
    achados = r.json().get("matches", [])
    if achados:
        return _r("Google Safe Browsing", "perigo", f"marcado pelo Google: {', '.join({m['threatType'] for m in achados})}", link)
    return _r("Google Safe Browsing", "ok", "não consta na lista de sites perigosos do Google", link)


def manuais(host: str) -> list[dict]:
    dom = dominio_registravel(host)
    nome = dom.split(".")[0]
    return [
        _r("Scamadviser", "manual", "reputação e sinais de golpe (o site bloqueia consulta automática)",
           f"https://www.scamadviser.com/check-website/{quote(dom)}"),
        _r("Trustpilot", "manual", "avaliações de usuários (o site bloqueia consulta automática)",
           f"https://www.trustpilot.com/review/{quote(dom)}"),
        _r("Reclame Aqui", "manual", "reclamações de consumidores brasileiros (sem API pública)",
           f"https://www.reclameaqui.com.br/busca/?q={quote(nome)}"),
    ]


AUTOMATICAS = [virustotal, safe_browsing, urlscan, whois, ssl_labs, tls_local, cabecalhos]
NOMES = {"virustotal": "VirusTotal", "safe_browsing": "Google Safe Browsing", "urlscan": "URLScan.io",
         "whois": "Whois / ICANN", "ssl_labs": "SSL Labs", "tls_local": "TLS (conferência local)",
         "cabecalhos": "Security Headers"}


def veredito(itens: list[dict]) -> dict:
    conta = [i for i in itens if i["status"] in ("ok", "alerta", "perigo")]
    if any(i["status"] == "perigo" for i in conta):
        v, txt = "perigo", "Sinal de PERIGO em pelo menos uma ferramenta — não use sem investigar."
    elif any(i["status"] == "alerta" for i in conta):
        v, txt = "alerta", "Ponto de atenção — veja os detalhes."
    elif conta:
        v, txt = "ok", f"Nenhum sinal de risco nas {len(conta)} verificações automáticas."
    else:
        v, txt = "indisponivel", "Nenhuma verificação automática respondeu."
    pend = [i["ferramenta"] for i in itens if i["status"] == "manual"]
    if pend:
        txt += f" Conferência manual sugerida: {', '.join(pend)}."
    return {"status": v, "texto": txt}


def verificar(alvo: str, espera_ssl: int = 20) -> dict:
    host = normalizar_alvo(alvo)
    if not _resolve_publico(host):
        raise AlvoInvalido(f"{host} não resolve para um endereço público")

    def rodar(f):
        try:
            return f(host, espera_ssl) if f is ssl_labs else f(host)
        except Exception as e:  # noqa: BLE001 — ferramenta fora não derruba as outras
            return _r(NOMES.get(f.__name__, f.__name__), "indisponivel", f"não respondeu agora ({type(e).__name__})", "")

    with ThreadPoolExecutor(max_workers=len(AUTOMATICAS)) as ex:
        itens = list(ex.map(rodar, AUTOMATICAS))
    itens += manuais(host)
    return {"alvo": host, "dominio": dominio_registravel(host), "verificado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ferramentas": itens, "veredito": veredito(itens)}


def verificar_cacheado(alvo: str, horas: float = 24, espera_ssl: int = 20) -> dict:
    host = normalizar_alvo(alvo)
    salvo = cache.ler(f"seguranca_{host}", horas)
    if salvo and salvo["veredito"]["status"] != "indisponivel":
        return salvo
    res = verificar(host, espera_ssl)
    cache.gravar(f"seguranca_{host}", res)
    return res


# ------------------------------------------------------------------ auditoria das fontes (segundo plano)
class _Auditoria:
    PARALELO = 2  # o SSL Labs devolve 429 com mais avaliações simultâneas

    def __init__(self):
        self.trava = threading.Lock()
        self.estado = {"status": "parado", "feitos": 0, "total": len(FONTES)}
        self.resultados: dict[str, dict] = {}
        self.espera_ssl = 20

    def reauditar(self, espera_ssl: int = 20) -> dict:
        """Ignora o cache de 24 h e refaz tudo."""
        for h, _ in FONTES:
            cache.gravar(f"seguranca_{h}", None)
        self.resultados.clear()
        self.espera_ssl = espera_ssl
        return self.iniciar()

    def iniciar(self) -> dict:
        with self.trava:
            if self.estado["status"] == "rodando":
                return dict(self.estado)
            self.estado = {"status": "rodando", "feitos": 0, "total": len(FONTES)}
        threading.Thread(target=self._rodar, daemon=True, name="auditoria-seguranca").start()
        return dict(self.estado)

    def _rodar(self):
        def um(par):
            host, _uso = par
            try:
                self.resultados[host] = verificar_cacheado(host, espera_ssl=self.espera_ssl)
            except Exception as e:  # noqa: BLE001
                self.resultados[host] = {"alvo": host, "ferramentas": [], "veredito": {"status": "indisponivel", "texto": str(e)}}
            self.estado["feitos"] += 1

        with ThreadPoolExecutor(max_workers=self.PARALELO) as ex:
            list(ex.map(um, FONTES))
        self.estado["status"] = "pronto"
        self.estado["concluida_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


AUDITORIA = _Auditoria()


def fontes() -> dict:
    if AUDITORIA.estado["status"] == "parado":
        AUDITORIA.iniciar()
    return {"estado": dict(AUDITORIA.estado),
            "fontes": [{"host": h, "uso": u, **(AUDITORIA.resultados.get(h) or {})} for h, u in FONTES],
            "chaves": {"virustotal": bool(ambiente.ler("VIRUSTOTAL_API_KEY")),
                       "safe_browsing": bool(ambiente.ler("GOOGLE_SAFE_BROWSING_KEY"))}}


def relatorio_md(dados: dict) -> str:
    """Relatório em markdown da auditoria (comando `python -m analisegrafica seguranca auditar`)."""
    marca = {"ok": "✓ ok", "alerta": "⚠ alerta", "perigo": "✖ PERIGO", "informativo": "ℹ", "indisponivel": "—", "manual": "manual"}
    L = [f"# Auditoria de segurança das fontes do app — {datetime.now():%d/%m/%Y %H:%M}", "",
         "Ferramentas: VirusTotal, Google Safe Browsing, URLScan.io, Whois/ICANN (RDAP), SSL Labs, TLS local, "
         "Security Headers (critérios), Scamadviser, Trustpilot, Reclame Aqui.", "",
         "| Domínio | Uso no app | Veredito | Whois | SSL Labs | TLS | URLScan | Headers |", "|---|---|---|---|---|---|---|---|"]
    for f in dados["fontes"]:
        it = {i["ferramenta"]: i for i in f.get("ferramentas", [])}

        def c(nome):
            i = it.get(nome)
            return f"{marca.get(i['status'], i['status'])} {i['resumo']}" if i else "—"
        L.append(f"| {f['host']} | {f['uso']} | **{marca.get(f.get('veredito', {}).get('status', ''), '—')}** | "
                 f"{c('Whois / ICANN')} | {c('SSL Labs')} | {c('TLS (conferência local)')} | {c('URLScan.io')} | {c('Security Headers')} |")
    L += ["", "VirusTotal e Google Safe Browsing: " + ("consultados com chave." if any(dados["chaves"].values())
          else "sem chave no .env — use os links na aba Segurança para conferir à mão.")]
    return "\n".join(L) + "\n"
