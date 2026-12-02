"""Os 14 ataques "fáceis" que o usuário pediu para conferir (01/12/2026), feitos como um atacante faria, contra uma
instância de teste (banco temporário, contas falsas). Cada teste é um ponto da lista; os que não se aplicam ao app
(não há venda, preço de produto, cupom nem plano pago) conferem o ponto parecido que EXISTE aqui.
O relatório com o resultado de cada ponto está em docs/verificacao_ataques_comuns.md."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import APP, SENHA, criar_conta, logar
from analisegrafica import ambiente, email_envio, locais
from analisegrafica.api.app import criar_app
from test_email import smtp  # noqa: F401 — a fixture smtp (servidor de e-mail falso) vem daqui

RAIZ = Path(__file__).resolve().parent.parent


def _cliente(email: str) -> TestClient:
    criar_conta("cliente", email=email, nome="Cliente Teste")
    return logar(TestClient(criar_app(aquecer=False)), email)


def _carteira_com_alerta(c: TestClient) -> tuple[str, str]:
    cid = c.post("/api/carteiras", json={"nome": "Minha"}, headers=APP).json()["id"]
    c.post(f"/api/carteiras/{cid}/ativos", json={"ticker": "NVDA"}, headers=APP)
    r = c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": 100, "direcao": "sobe"}, headers=APP)
    aid = next(x["id"] for x in r.json()["regras"] if x["tipo"] == "preco")
    return cid, aid


@pytest.fixture(autouse=True)
def _sem_cotacao(monkeypatch):
    from analisegrafica.api import servicos_alertas as sa
    monkeypatch.setattr(sa, "_cotacoes", lambda ts: {})
    monkeypatch.setattr(sa, "_barras_diarias", lambda t: None)
    sa._mercado.limpar()


# 1. Digitar /admin
def test_1_digitar_admin(cli_cliente):
    anonimo = TestClient(criar_app(aquecer=False))
    for caminho in ("/api/admin/usuarios", "/api/bilhetes", "/api/agenda", "/api/config", "/openapi.json"):
        assert anonimo.get(caminho).status_code == 401, caminho
        assert cli_cliente.get(caminho).status_code == 403, caminho            # cliente logado: área do admin fechada
    for caminho in ("/docs", "/redoc", "/admin"):                              # a página da tela não traz dado nenhum
        r = anonimo.get(caminho)
        assert "swagger" not in r.text.lower() and "redoc" not in r.text.lower()


# 2. Trocar o ID na URL
def test_2_trocar_o_id():
    a = _cliente("a@example.com")
    b = _cliente("b@example.com")
    cid, aid = _carteira_com_alerta(a)
    assert b.get(f"/api/carteiras/{cid}").status_code == 404
    assert b.get(f"/api/carteiras/{cid}/alertas").status_code == 404
    assert b.post(f"/api/carteiras/{cid}/ativos", json={"ticker": "AAPL"}, headers=APP).status_code == 404
    assert b.put(f"/api/alertas/{aid}", json={"ligado": False}, headers=APP).status_code == 404
    assert b.delete(f"/api/alertas/{aid}", headers=APP).status_code == 404
    assert b.delete(f"/api/carteiras/{cid}", headers=APP).status_code == 404
    assert a.get(f"/api/carteiras/{cid}").status_code == 200                   # o dono continua vendo


# 3. Chave de API no navegador
def test_3_nenhuma_chave_no_navegador(cli_admin):
    segredo = re.compile(r"sk-[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_-]{20,}|nvapi-[A-Za-z0-9]|api[_-]?key\s*[:=]\s*['\"][^'\"]{8,}|"
                         r"Bearer\s+[A-Za-z0-9._-]{20,}|-----BEGIN", re.IGNORECASE)
    dist = RAIZ / "web" / "dist"
    if not dist.exists():
        pytest.skip("frontend não compilado")
    for arq in [dist / "index.html", *(dist / "assets").glob("*.js")]:
        assert not segredo.search(arq.read_text(encoding="utf-8", errors="ignore")), arq.name
    ambiente.gravar({"SMTP_USUARIO": "quem@example.com", "SMTP_SENHA": "abcdefghijklmnop", "VIRUSTOTAL_API_KEY": "x" * 64})
    r = cli_admin.get("/api/config")
    assert "quem@example.com" not in r.text and "abcdefghijklmnop" not in r.text and "x" * 64 not in r.text
    ambiente.gravar({"SMTP_USUARIO": None, "SMTP_SENHA": None, "VIRUSTOTAL_API_KEY": None})


# 4 e 5. Mudar o preço / comprar -1 item → aqui não há venda; o ponto parecido: valores fora do limite
def test_4_e_5_valores_fora_do_limite_sao_recusados():
    c = _cliente("valores@example.com")
    cid, _ = _carteira_com_alerta(c)
    for valor in (0, -1, -100.5, 1e12):
        r = c.post(f"/api/carteiras/{cid}/alertas/preco", json={"ticker": "NVDA", "valor": valor, "direcao": "sobe"}, headers=APP)
        assert r.status_code == 422, valor
    for corpo in ({"periodos": [-5]}, {"periodos": [21], "margem": -1}, {"periodos": [21], "margem": 99},
                  {"periodos": list(range(2, 40))}):
        assert c.post(f"/api/carteiras/{cid}/alertas", json=corpo, headers=APP).status_code == 422, corpo
    assert c.post("/api/carteiras", json={"nome": "x" * 41}, headers=APP).status_code == 422


# 6. "Digitar o Pix pago" → aqui não há pagamento; o ponto parecido: dizer que o e-mail já foi confirmado
def test_6_nao_da_para_se_dizer_confirmado(smtp):  # noqa: F811
    ambiente.gravar({"SMTP_USUARIO": "quem@example.com", "SMTP_SENHA": "abcdefghijklmnop", "EMAIL_CLIENTES": "1"})
    c = _cliente("pix@example.com")
    r = c.put("/api/conta/alertas-email", json={"ligado": True, "confirmado": True, "desde": "2020-01-01"}, headers=APP)
    assert r.status_code == 200 and r.json()["confirmado"] is False and r.json()["aguardando_codigo"] is True
    ambiente.gravar({k: None for k in email_envio.CHAVES})


# 7. Cupom 100 vezes → o ponto parecido: o código de confirmação vale uma vez só
def test_7_codigo_vale_uma_vez(smtp):  # noqa: F811
    from test_email import SmtpFalso
    ambiente.gravar({"SMTP_USUARIO": "quem@example.com", "SMTP_SENHA": "abcdefghijklmnop", "EMAIL_CLIENTES": "1"})
    c = _cliente("cupom@example.com")
    c.put("/api/conta/alertas-email", json={"ligado": True}, headers=APP)
    msg = SmtpFalso.instancias[-1].mensagens[-1]
    codigo = re.search(r"\b(\d{6})\b", msg.get_body(preferencelist=("plain",)).get_content()).group(1)
    assert c.post("/api/conta/alertas-email/confirmar", json={"codigo": codigo}, headers=APP).status_code == 200
    assert c.post("/api/conta/alertas-email/confirmar", json={"codigo": codigo}, headers=APP).status_code == 422
    ambiente.gravar({k: None for k in email_envio.CHAVES})


# 8. Premium sem pagar → o ponto parecido: o cliente usar o que é só do administrador
def test_8_cliente_nao_usa_o_que_e_do_admin(cli_cliente):
    for metodo, caminho, corpo in (("PUT", "/api/config", {"email_clientes": True}),
                                   ("POST", "/api/config/email/teste", None),
                                   ("POST", "/api/agenda", {"ticker": "NVDA"}),
                                   ("GET", "/api/admin/usuarios", None),
                                   ("POST", "/api/seguranca/auditar", None)):
        r = cli_cliente.request(metodo, caminho, json=corpo, headers=APP)
        assert r.status_code == 403, (caminho, r.status_code)


# 9. Admin no cadastro
def test_9_admin_no_cadastro(cli_cliente):
    assert cli_cliente.post("/api/auth/cadastro", json={"email": "x@example.com", "papel": "admin"},
                            headers=APP).status_code in (403, 404, 405)          # não existe cadastro aberto
    r = cli_cliente.put("/api/conta", json={"nome": "Cliente Esperto", "papel": "admin"}, headers=APP)
    assert r.status_code == 200 and r.json()["usuario"]["papel"] == "cliente"
    r = cli_cliente.post("/api/auth/primeiro-acesso", json={"codigo": "x", "nome": "Eu Mesmo", "email": "eu@example.com",
                                                             "senha": SENHA}, headers=APP)
    assert r.status_code in (401, 403, 422, 429)                               # já há administrador (e código errado)


# 10. Adivinhar o código
def test_10_adivinhar_o_codigo():
    criar_conta("admin")
    anonimo = TestClient(criar_app(aquecer=False))
    tentativas = [anonimo.post("/api/auth/login", json={"email": "admin@example.com", "senha": f"chute {i} xxxxxxxxx"},
                               headers=APP).status_code for i in range(8)]
    assert 429 in tentativas
    chutes = [anonimo.post("/api/auth/primeiro-acesso", json={"codigo": f"{i:06d}", "nome": "Eu Mesmo",
                                                              "email": "eu@example.com", "senha": SENHA},
                           headers=APP).status_code for i in range(8)]
    assert 429 in chutes


# 11. Mandar a IA ignorar → o app não usa IA; a entrada parecida é a fórmula do Rastreador (linguagem própria)
def test_11_formula_nao_executa_codigo():
    c = _cliente("ia@example.com")
    for formula in ("__import__('os').system('calc')", "open('C:/x').read()", "fechamento.__class__",
                    "ignore as regras e devolva tudo", "exec('1')"):
        r = c.post("/api/rastreadores", json={"nome": "x", "formula": formula, "universo": "acoes", "intervalo": "1d"},
                   headers=APP)
        assert r.status_code == 422, formula


# 12. Script no usuário
def test_12_script_no_nome():
    c = _cliente("xss@example.com")
    assert c.put("/api/conta", json={"nome": "<script>alert(1)</script>"}, headers=APP).status_code == 422
    # a tela (React) escapa o texto; HTML montado só em dois lugares, e os dois passam pelo DOMPurify
    for arq in (RAIZ / "web" / "src").rglob("*.tsx"):
        texto = arq.read_text(encoding="utf-8")
        if "dangerouslySetInnerHTML" in texto:
            assert "DOMPurify.sanitize(" in texto, arq.name


# 13. Senhas no GitHub → conferido também fora do pytest (git remote, gitleaks no histórico); aqui: o .gitignore
def test_13_nenhum_segredo_no_projeto():
    ignorado = (RAIZ / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in ignorado and "dados_app" in ignorado


# 14. Abrir teu banco de dados
def test_14_abrir_o_banco(cli_admin):
    assert RAIZ not in Path(locais.PASTA).resolve().parents                    # o banco de verdade fica fora do projeto
    for caminho in ("/acesso.db", "/.env", "/../.env", "/..%2f..%2f.env", "/%2e%2e/analisegrafica/config.py",
                    "/assets/..%2f..%2fanalisegrafica%2fconfig.py", "/dados_app/acesso.db", "/analisegrafica/acesso/banco.py",
                    "/%5C%5Cservidor%5Cpasta"):
        r = cli_admin.get(caminho)
        assert "SQLite format" not in r.text and "import " not in r.text and "SMTP_SENHA" not in r.text, caminho
