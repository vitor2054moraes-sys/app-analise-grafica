"""Verificador de sites (sessão 04) — partes que não dependem de internet."""
import pytest

from analisegrafica.api import protecao
from analisegrafica.dados import seguranca as seg


def test_normaliza_e_recusa_enderecos_internos():
    assert seg.normalizar_alvo("https://WWW.Exemplo.com.br/pagina?x=1") == "www.exemplo.com.br"
    assert seg.normalizar_alvo("binance.com") == "binance.com"
    # bug da sessão 04: a recusa de IP interno era engolida por um `except ValueError`
    for ruim in ("localhost", "http://127.0.0.1:8765", "192.168.0.10", "10.0.0.1", "169.254.1.1", "[::1]",
                 "impressora.local", "", "sem-ponto"):
        with pytest.raises(seg.AlvoInvalido):
            seg.normalizar_alvo(ruim)
    assert seg.normalizar_alvo("8.8.8.8") == "8.8.8.8"  # IP público é aceito


def test_dominio_registravel():
    assert seg.dominio_registravel("query2.finance.yahoo.com") == "yahoo.com"
    assert seg.dominio_registravel("www.reclameaqui.com.br") == "reclameaqui.com.br"
    assert seg.dominio_registravel("data.sec.gov") == "sec.gov"


def test_nota_de_cabecalhos_como_o_securityheaders():
    tudo = {n: "x" for n in seg.CABECALHOS_SEGURANCA}
    assert seg.nota_cabecalhos(tudo)[0] == "A+"
    assert seg.nota_cabecalhos({})[0] == "F"
    # frame-ancestors no CSP vale como X-Frame-Options
    so_csp = {"Content-Security-Policy": "frame-ancestors 'none'"}
    assert "X-Frame-Options" in seg.nota_cabecalhos(so_csp)[1]
    # o próprio app: A+ (HSTS não conta em http local)
    nota, _, faltam = seg.nota_cabecalhos({**protecao.CABECALHOS, "Content-Security-Policy": protecao.CSP}, https=False)
    assert nota == "A+" and faltam == []


def test_veredito_ignora_informativo_e_destaca_perigo():
    ok = {"ferramenta": "a", "status": "ok"}
    info = {"ferramenta": "Security Headers", "status": "informativo"}
    manual = {"ferramenta": "Reclame Aqui", "status": "manual"}
    assert seg.veredito([ok, info, manual])["status"] == "ok"
    assert "Reclame Aqui" in seg.veredito([ok, manual])["texto"]
    assert seg.veredito([ok, {"ferramenta": "b", "status": "perigo"}])["status"] == "perigo"
    assert seg.veredito([info, manual])["status"] == "indisponivel"


def test_sem_chave_vira_conferencia_manual(monkeypatch):
    monkeypatch.setattr(seg.ambiente, "ler", lambda *_a, **_k: None)
    assert seg.virustotal("exemplo.com")["status"] == "manual"
    assert seg.safe_browsing("exemplo.com")["status"] == "manual"
    assert {m["ferramenta"] for m in seg.manuais("exemplo.com")} == {"Scamadviser", "Trustpilot", "Reclame Aqui"}


# ------------------------------------------------------------------ sessão 22 (revisão ECC): SSRF e limite
def test_redirecionamento_so_para_https_publico():
    assert seg.proximo_salto("exemplo.com", "/a", "/b?x=1") == ("exemplo.com", "/b?x=1")
    assert seg.proximo_salto("exemplo.com", "/", "https://www.exemplo.com/") == ("www.exemplo.com", "/")
    for ruim in ("http://exemplo.com/", "https://127.0.0.1/", "https://192.168.0.1/admin", "https://exemplo.com:8443/",
                 "https://localhost/", "https://[::1]/"):
        with pytest.raises(seg.AlvoInvalido):
            seg.proximo_salto("exemplo.com", "/", ruim)


def test_conexao_so_em_ip_publico(monkeypatch):
    """DNS rebinding: se o nome resolve (agora) para endereço interno, nem conecta."""
    monkeypatch.setattr(seg.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    conectou = []
    monkeypatch.setattr(seg.socket, "create_connection", lambda *a, **k: conectou.append(a))
    with pytest.raises(seg.AlvoInvalido):
        seg._conexao_publica("rebind.exemplo.com")
    assert conectou == []


def test_verificar_site_tem_limite(monkeypatch):
    from analisegrafica.api import servicos as s
    monkeypatch.setattr(s.seguranca, "verificar_cacheado", lambda alvo, horas=6: {"alvo": alvo})
    monkeypatch.setattr(s, "_VERIFICACOES", {})
    monkeypatch.setattr(s, "VERIFICACOES_POR_HORA", 3)
    for _ in range(3):
        assert s.seguranca_verificar("exemplo.com", "u1") == {"alvo": "exemplo.com"}
    with pytest.raises(s.MuitosPedidos, match="por hora"):
        s.seguranca_verificar("exemplo.com", "u1")
    assert s.seguranca_verificar("exemplo.com", "u2")                     # o limite é por pessoa
    s._VERIFICANDO.acquire(); s._VERIFICANDO.acquire()
    try:
        with pytest.raises(s.MuitosPedidos, match="em andamento"):
            s.seguranca_verificar("exemplo.com", "u3")
    finally:
        s._VERIFICANDO.release(); s._VERIFICANDO.release()
