"""Controle de acesso (sessão 06): ISO 27001/27002 (separação admin × cliente, negado por padrão,
autenticação segura, auditoria) e LGPD (direitos do titular, minimização). Sem internet."""
import re
import sqlite3
import time

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from conftest import APP, SENHA, criar_conta, logar
from analisegrafica.acesso import auditoria, banco, contas, politica, senhas, totp
from analisegrafica.api import app as modulo_app
from analisegrafica.api.app import criar_app


def novo_cli():
    return TestClient(criar_app(aquecer=False))


# ------------------------------------------------------------------ senhas e 2º fator
def test_hash_scrypt_e_politica():
    h = senhas.gerar_hash(SENHA)
    assert h.startswith("scrypt$") and SENHA not in h
    assert senhas.verificar(SENHA, h) and not senhas.verificar(SENHA + "x", h) and not senhas.verificar(SENHA, "lixo")
    assert senhas.gerar_hash(SENHA) != h  # sal diferente a cada vez
    assert senhas.problemas("curta1") and senhas.problemas("123456789012") and senhas.problemas("a" * 20)
    assert senhas.problemas("fulanodetal2026x", email="fulanodetal@example.com")
    assert senhas.problemas("minha frase marcos 99", nome="Marcos Souza")
    assert senhas.problemas("café com pão às sete") == []
    p = senhas.senha_provisoria()
    assert len(p) == 19 and senhas.problemas(p) == []


def test_totp_vetores_da_rfc_6238_e_sem_reuso():
    segredo = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890" (RFC 6238, apêndice B)
    assert totp.codigo(segredo, 59 // 30) == "287082"            # 94287082 com 6 dígitos
    assert totp.codigo(segredo, 1111111109 // 30) == "081804"    # 07081804
    passo = totp.verificar(segredo, "081804", agora=1111111109)
    assert passo == 1111111109 // 30
    assert totp.verificar(segredo, "081804", ultimo_passo=passo, agora=1111111109) is None  # reuso recusado
    assert totp.verificar(segredo, "000000", agora=1111111109) is None


# ------------------------------------------------------------------ primeiro acesso
def test_primeiro_acesso_exige_o_codigo_local_e_so_funciona_uma_vez():
    cli = novo_cli()
    assert cli.get("/api/auth/estado").json()["primeiro_acesso"] is True
    codigo = contas.garantir_codigo_primeiro_acesso()
    assert contas.arquivo_primeiro_acesso().read_text(encoding="utf-8") == codigo
    corpo = {"codigo": "errado", "nome": "Dono do App", "email": "dono@example.com", "senha": SENHA}
    assert cli.post("/api/auth/primeiro-acesso", json=corpo, headers=APP).status_code == 403
    assert cli.post("/api/auth/primeiro-acesso", json={**corpo, "codigo": codigo}).status_code == 403  # sem cabeçalho
    fraca = cli.post("/api/auth/primeiro-acesso", json={**corpo, "codigo": codigo, "senha": "123"}, headers=APP)
    assert fraca.status_code == 422 and "senha fraca" in fraca.json()["erro"]
    r = cli.post("/api/auth/primeiro-acesso", json={**corpo, "codigo": codigo}, headers=APP)
    assert r.status_code == 200 and r.json()["usuario"]["papel"] == "admin"
    assert not contas.arquivo_primeiro_acesso().exists()
    assert cli.get("/api/auth/eu").json()["usuario"]["email"] == "dono@example.com"
    assert cli.get("/api/auth/estado").json()["primeiro_acesso"] is False
    assert contas.garantir_codigo_primeiro_acesso() is None
    outro = novo_cli().post("/api/auth/primeiro-acesso", json={**corpo, "codigo": codigo, "email": "x@example.com"},
                            headers=APP)
    assert outro.status_code == 403


# ------------------------------------------------------------------ login, bloqueio, cookie
def test_login_cookie_seguro_e_token_so_como_hash():
    criar_conta(fator=False)
    cli = novo_cli()
    r = cli.post("/api/auth/login", json={"email": "ADMIN@example.com", "senha": SENHA}, headers=APP)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "analise_sessao=" in cookie and "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    token = re.search(r"analise_sessao=([^;]+)", cookie).group(1)
    assert token.encode() not in banco.CAMINHO.read_bytes()   # o banco guarda só o hash do token
    assert cli.post("/api/auth/sair", headers=APP).status_code == 200
    assert cli.get("/api/auth/eu").status_code == 401


def test_erro_generico_tempo_igual_e_bloqueio_progressivo():
    uid = criar_conta()
    cli = novo_cli()
    sem_conta = cli.post("/api/auth/login", json={"email": "ninguem@example.com", "senha": SENHA}, headers=APP)
    errada = cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": "errada errada 1"}, headers=APP)
    assert sem_conta.status_code == errada.status_code == 401
    assert sem_conta.json()["erro"] == errada.json()["erro"] == "e-mail ou senha incorretos"  # não revela quem existe
    for _ in range(contas.MAX_FALHAS - 1):
        cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": "errada errada 1"}, headers=APP)
    certa = cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": SENHA}, headers=APP)
    assert certa.status_code == 429 and certa.json()["erro"] == contas.MUITAS_TENTATIVAS   # nem a senha certa entra
    # sessão 24 (revisão ECC 1.4): e-mail SEM conta trava na MESMA tentativa e com a MESMA resposta — não revela quem existe
    ninguem = [cli.post("/api/auth/login", json={"email": "ninguem@example.com", "senha": "errada errada 1"}, headers=APP)
               for _ in range(contas.MAX_FALHAS)]
    assert [r.status_code for r in ninguem] == [401] * (contas.MAX_FALHAS - 1) + [429]   # 1 já foi lá em cima
    assert ninguem[-1].json() == certa.json()
    eventos = [x["evento"] for x in auditoria.listar(50, usuario_id=uid)]
    assert eventos.count("login_falha") == contas.MAX_FALHAS - 1 and "conta_bloqueada" in eventos
    contas.limpar_limites()                       # passado o limite por e-mail, a conta continua bloqueada…
    de_novo = cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": SENHA}, headers=APP)
    assert de_novo.status_code == 429 and de_novo.json() == certa.json()      # …com a mesma resposta
    assert "login_bloqueado" in [x["evento"] for x in auditoria.listar(50, usuario_id=uid)]


def test_login_certo_zera_o_limite_do_email():
    criar_conta(fator=False)
    cli = novo_cli()
    for _ in range(contas.MAX_FALHAS + 3):        # entrar várias vezes seguidas não trava quem acerta a senha
        r = cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": SENHA}, headers=APP)
        assert r.status_code == 200, r.text


def test_limite_por_endereco():
    cli = novo_cli()
    codigos = [cli.post("/api/auth/login", json={"email": f"x{i}@example.com", "senha": "qualquer coisa 1"},
                        headers=APP).status_code for i in range(contas.LIMITE_IP[0] + 1)]
    assert codigos[-1] == 429 and set(codigos[:-1]) == {401}


def test_sessao_expira_por_inatividade_e_no_limite_absoluto(monkeypatch):
    criar_conta("cliente", email="cliente@example.com")
    token, _ = contas.login("cliente@example.com", SENHA)
    agora = time.time()
    assert contas.validar(token) is not None
    monkeypatch.setattr(contas, "_agora", lambda: agora + contas.OCIOSIDADE["cliente"] + 5)
    assert contas.validar(token) is None
    token, _ = contas.login("cliente@example.com", SENHA)
    for passo in range(1, 30):  # usando sempre, mas passando de 12 h
        monkeypatch.setattr(contas, "_agora", lambda p=passo: agora + p * 25 * 60)
        if contas.validar(token) is None:
            break
    assert passo * 25 * 60 >= contas.ABSOLUTA


# ------------------------------------------------------------------ negado por padrão
MIN_ROTAS = 40  # o app tem 50+; menos que isto = a enumeração quebrou e o teste passaria "vazio"


def _percorrer(rotas):
    """Rotas de verdade, inclusive dentro de roteadores incluídos (no FastAPI ≥ 0.16x eles ficam como
    `_IncludedRouter`, e só olhar `app.routes` enxergava 1 rota — o teste passava sem testar nada)."""
    for r in rotas:
        if isinstance(r, APIRoute):
            yield r.path, set(r.methods)
        elif hasattr(r, "original_router"):
            yield from _percorrer(r.original_router.routes)


def _todas_as_rotas_api():
    app = criar_app(aquecer=False)
    vistas: set[tuple[str, str]] = set()
    for caminho, metodos in _percorrer(app.routes):
        vistas |= {(m, caminho) for m in metodos - {"HEAD"}}
    for caminho, ops in app.openapi()["paths"].items():  # segunda fonte, independente
        vistas |= {(m.upper(), caminho) for m in ops}
    api = sorted((m, p) for m, p in vistas if p.startswith("/api"))
    assert len(api) >= MIN_ROTAS, f"só {len(api)} rotas encontradas — a enumeração quebrou"
    for m, molde in api:
        yield m, molde, re.sub(r"\{[^}]+\}", "x", molde)


def test_nenhuma_rota_da_api_fica_aberta_sem_login():
    cli = novo_cli()
    abertas = []
    for metodo, molde, caminho in _todas_as_rotas_api():
        st = cli.request(metodo, caminho, headers=APP, json={}).status_code
        if politica.classificar(metodo, caminho) == "publica":
            continue
        if st != 401:
            abertas.append((metodo, molde, st))
    assert abertas == [], f"rotas acessíveis sem login: {abertas}"
    for doc in ("/docs", "/redoc", "/openapi.json"):
        assert cli.get(doc).status_code == 401


def _rotas_objeto(rotas):
    for r in rotas:
        if isinstance(r, APIRoute):
            yield r
        elif hasattr(r, "original_router"):
            yield from _rotas_objeto(r.original_router.routes)


def test_toda_rota_declara_o_papel_e_bate_com_a_politica():
    """2ª camada (api/papeis.py): rota nova sem papel declarado, ou com papel diferente do que o
    middleware aplica pelo caminho, derruba este teste."""
    equivale = {"publica": "publico", "usuario": "usuario", "admin": "admin"}
    rotas = [r for r in _rotas_objeto(criar_app(aquecer=False).routes) if r.path.startswith("/api")]
    assert len(rotas) >= MIN_ROTAS - 10
    problemas = []
    for r in rotas:
        declarados = [d.dependency.papel for d in r.dependencies if hasattr(d.dependency, "papel")]
        if len(declarados) != 1:
            problemas.append((r.path, f"declara {declarados}"))
            continue
        for m in r.methods - {"HEAD"}:
            esperado = equivale[politica.classificar(m, re.sub(r"\{[^}]+\}", "x", r.path))]
            if declarados[0] != esperado:
                problemas.append((m, r.path, f"declara {declarados[0]}, política diz {esperado}"))
    assert problemas == [], problemas


def test_rota_de_admin_em_caminho_de_cliente_continua_fechada(cli_cliente):
    from analisegrafica.api.papeis import papel

    app = criar_app(aquecer=False)

    @app.get("/api/ativos/{ticker}/so-admin", dependencies=[papel("admin")])
    async def so_admin(ticker: str):
        return {"segredo": True}

    app.router.routes.insert(0, app.router.routes.pop())
    cli = TestClient(app)
    cli.cookies = cli_cliente.cookies
    r = cli.get("/api/ativos/NVDA/so-admin")   # o middleware deixa passar (caminho de usuário)…
    assert r.status_code == 403 and "segredo" not in r.text   # …a declaração da rota barra


def test_cliente_nao_entra_em_nenhuma_area_do_admin(cli_cliente):
    vazou = []
    for metodo, molde, caminho in _todas_as_rotas_api():
        if politica.classificar(metodo, caminho) == "admin":
            st = cli_cliente.request(metodo, caminho, headers=APP, json={}).status_code
            if st != 403:
                vazou.append((metodo, molde, st))
    assert vazou == [], f"cliente acessou área do admin: {vazou}"
    assert cli_cliente.get("/api/bilhetes").status_code == 403
    assert cli_cliente.get("/docs").status_code == 403
    assert "acesso_negado" in [x["evento"] for x in auditoria.listar(20)]


def test_admin_entra_nas_areas_dele(cli_admin):
    assert cli_admin.get("/api/bilhetes").status_code == 200
    assert cli_admin.get("/api/admin/usuarios").status_code == 200
    assert cli_admin.get("/openapi.json").status_code == 200
    # Swagger/ReDoc desligados (buscavam scripts numa CDN externa): /docs é só a tela do app, com CSP
    docs = cli_admin.get("/docs")
    assert "swagger" not in docs.text.lower() and "script-src 'self'" in docs.headers["content-security-policy"]


def test_escrita_sem_cabecalho_do_app_e_recusada(cli_admin):
    assert cli_admin.post("/api/admin/usuarios", json={"nome": "X Y", "email": "a@example.com"}).status_code == 403
    assert cli_admin.post("/api/auth/sair").status_code == 403


# ------------------------------------------------------------------ provisionamento (admin)
def test_admin_cria_cliente_com_senha_provisoria_e_pendencias(cli_admin):
    r = cli_admin.post("/api/admin/usuarios", json={"nome": "Cliente Novo", "email": "novo@example.com"}, headers=APP)
    assert r.status_code == 201
    prov = r.json()["senha_provisoria"]
    assert cli_admin.post("/api/admin/usuarios", json={"nome": "Outro", "email": "novo@example.com"},
                          headers=APP).status_code == 422  # e-mail repetido
    cli = logar(novo_cli(), "novo@example.com", prov)
    bloqueado = cli.get("/api/setups/catalogo")
    assert bloqueado.status_code == 403 and bloqueado.json()["codigo"] == "pendencia"
    assert cli.get("/api/privacidade").status_code == 200
    assert cli.put("/api/conta/senha", json={"atual": prov, "nova": "curta"}, headers=APP).status_code == 422
    assert cli.put("/api/conta/senha", json={"atual": prov, "nova": SENHA}, headers=APP).status_code == 200
    assert cli.get("/api/setups/catalogo").status_code == 403    # falta a ciência do aviso
    assert cli.post("/api/conta/aviso", headers=APP).status_code == 200
    assert cli.get("/api/setups/catalogo").status_code == 200


def test_desativar_redefinir_e_nunca_ficar_sem_admin(cli_admin):
    admin_id = cli_admin.get("/api/auth/eu").json()["usuario"]["id"]
    assert cli_admin.put(f"/api/admin/usuarios/{admin_id}", json={"papel": "cliente"}, headers=APP).status_code == 403
    assert cli_admin.put(f"/api/admin/usuarios/{admin_id}", json={"ativo": False}, headers=APP).status_code == 403
    assert cli_admin.delete(f"/api/admin/usuarios/{admin_id}", headers=APP).status_code == 403
    uid = criar_conta("cliente", email="cliente@example.com")
    cli = logar(novo_cli(), "cliente@example.com")
    assert cli.get("/api/auth/eu").status_code == 200
    assert cli_admin.put(f"/api/admin/usuarios/{uid}", json={"ativo": False}, headers=APP).status_code == 200
    assert cli.get("/api/auth/eu").status_code == 401            # sessão derrubada na hora
    assert novo_cli().post("/api/auth/login", json={"email": "cliente@example.com", "senha": SENHA},
                           headers=APP).status_code == 401
    cli_admin.put(f"/api/admin/usuarios/{uid}", json={"ativo": True}, headers=APP)
    prov = cli_admin.post(f"/api/admin/usuarios/{uid}/senha", headers=APP).json()["senha_provisoria"]
    assert novo_cli().post("/api/auth/login", json={"email": "cliente@example.com", "senha": SENHA},
                           headers=APP).status_code == 401       # a senha antiga deixou de valer
    logar(novo_cli(), "cliente@example.com", prov)


# ------------------------------------------------------------------ LGPD
def test_lgpd_acesso_portabilidade_correcao_e_eliminacao(cli_cliente):
    d = cli_cliente.get("/api/conta/dados").json()
    assert d["titular"]["email"] == "cliente@example.com" and "hash" not in str(d["titular"])
    assert any(x["evento"] == "login_ok" for x in d["registros_de_seguranca"])
    exp = cli_cliente.get("/api/conta/dados/exportar")
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    assert cli_cliente.put("/api/conta", json={"nome": "Nome Corrigido"}, headers=APP).json()["usuario"]["nome"] == "Nome Corrigido"
    assert cli_cliente.post("/api/conta/excluir", json={"senha": "errada errada 9"}, headers=APP).status_code == 401
    uid = d["registros_de_seguranca"][0]["usuario_id"]
    assert cli_cliente.post("/api/conta/excluir", json={"senha": SENHA}, headers=APP).status_code == 200
    assert cli_cliente.get("/api/auth/eu").status_code == 401
    with sqlite3.connect(banco.CAMINHO) as c:
        assert c.execute("SELECT COUNT(*) FROM usuarios WHERE id = ?", (uid,)).fetchone()[0] == 0
        textos = " ".join(str(x) for row in c.execute("SELECT * FROM auditoria") for x in row)
    assert "@" not in textos and "Nome Corrigido" not in textos   # a auditoria nunca guardou e-mail/nome


def test_aviso_de_privacidade_publico():
    r = novo_cli().get("/api/privacidade").json()
    assert r["versao"] == contas.AVISO_VERSAO and "Seus direitos" in r["markdown"] and "180 dias" in r["markdown"]


# ------------------------------------------------------------------ auditoria
def test_auditoria_encadeada_detecta_alteracao(cli_admin):
    cli_admin.get("/api/admin/usuarios")
    assert auditoria.verificar_cadeia()["integra"] is True
    with sqlite3.connect(banco.CAMINHO) as c:
        c.execute("UPDATE auditoria SET evento = 'logout' WHERE id = 1")
    v = auditoria.verificar_cadeia()
    assert v["integra"] is False and v["quebra_em"] == 1
    assert cli_admin.get("/api/admin/auditoria").json()["integridade"]["integra"] is False


# ------------------------------------------------------------------ segundo fator pela API
def _cli_sem_fator(papel="admin", email="admin@example.com"):
    criar_conta(papel, email=email, fator=False)
    return logar(novo_cli(), email)


def _ativar(cli):
    seg = cli.post("/api/conta/totp/iniciar", headers=APP).json()
    cod = totp.codigo(seg["segredo"], int(time.time() // 30))
    r = cli.post("/api/conta/totp/confirmar", json={"codigo": cod}, headers=APP).json()
    return seg, cod, r


def test_segundo_fator_pela_api(monkeypatch):
    cli = _cli_sem_fator()
    seg, cod, r = _ativar(cli)
    assert seg["uri"].startswith("otpauth://totp/")
    assert seg["qr"].startswith("data:image/svg+xml;base64,")          # sessão 32: o QR code do mesmo endereço
    assert r["usuario"]["totp_ativo"] and not r["usuario"]["precisa_2fa"]
    assert len(r["codigos_recuperacao"]) == 10 and len(set(r["codigos_recuperacao"])) == 10
    agora = time.time()
    cli = novo_cli()
    r = cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": SENHA}, headers=APP)
    assert r.status_code == 401 and r.json().get("precisa_totp") is True
    r = cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": SENHA, "codigo": cod}, headers=APP)
    assert r.status_code == 401   # o mesmo código não vale duas vezes
    monkeypatch.setattr(time, "time", lambda: agora + 30)
    prox = totp.codigo(seg["segredo"], int((agora + 30) // 30))
    assert cli.post("/api/auth/login", json={"email": "admin@example.com", "senha": SENHA, "codigo": prox},
                    headers=APP).status_code == 200


# ------------------------------------------------------------------ sessão 40: obrigatório para o admin + recuperação
def test_admin_sem_segundo_fator_so_consegue_cadastra_lo():
    cli = _cli_sem_fator()
    assert cli.get("/api/auth/eu").json()["usuario"]["precisa_2fa"] is True
    for rota in ("/api/conta/uso", "/api/admin/usuarios", "/api/carteiras"):
        r = cli.get(rota)
        assert r.status_code == 403 and r.json()["codigo"] == "pendencia_2fa", rota
    assert cli.get("/api/conta/segundo-fator").json() == {"ativo": False, "obrigatorio": True, "codigos_restantes": 0}
    _ativar(cli)
    assert cli.get("/api/conta/uso").status_code == 200 and cli.get("/api/admin/usuarios").status_code == 200
    r = cli.post("/api/conta/totp/desativar", json={"senha": SENHA}, headers=APP)
    assert r.status_code == 403 and "obrigatório" in r.json()["erro"]      # o admin não desliga


def test_cliente_nao_tem_pendencia_e_pode_desativar():
    cli = _cli_sem_fator("cliente", "cliente@example.com")
    assert cli.get("/api/conta/uso").status_code == 200
    _ativar(cli)
    assert cli.get("/api/conta/segundo-fator").json()["codigos_restantes"] == 10
    r = cli.post("/api/conta/totp/desativar", json={"senha": SENHA}, headers=APP)
    assert r.status_code == 200 and not r.json()["usuario"]["totp_ativo"]
    assert cli.get("/api/conta/segundo-fator").json()["codigos_restantes"] == 0, "os códigos vão junto"


def test_codigo_de_recuperacao_entra_uma_vez_e_avisa_quantos_restam():
    cli = _cli_sem_fator("cliente", "cliente@example.com")
    codigos = _ativar(cli)[2]["codigos_recuperacao"]
    outro = novo_cli()
    r = outro.post("/api/auth/login", json={"email": "cliente@example.com", "senha": SENHA,
                                            "codigo": codigos[0].upper().replace("-", " ")}, headers=APP)
    assert r.status_code == 200 and r.json()["usuario"]["recuperacao_restantes"] == 9
    r = novo_cli().post("/api/auth/login", json={"email": "cliente@example.com", "senha": SENHA, "codigo": codigos[0]},
                        headers=APP)
    assert r.status_code == 401 and "já usado" in r.json()["erro"]
    eventos = [x["evento"] for x in auditoria.listar(50)]
    assert "codigo_recuperacao_usado" in eventos and "login_falha" in eventos


def test_codigo_de_recuperacao_na_corrida_so_passa_uma_vez():
    import threading
    uid = criar_conta("cliente", email="cliente@example.com", fator=False)
    contas.totp_iniciar(uid)
    with banco.conexao() as c:
        pend = c.execute("SELECT totp_pendente FROM usuarios WHERE id = ?", (uid,)).fetchone()[0]
    from analisegrafica.acesso import cofre
    _, codigos = contas.totp_confirmar(uid, totp.codigo(cofre.abrir_texto(pend), int(time.time() // 30)))
    resultados, largada = [], threading.Barrier(8)

    def tentar():
        largada.wait()
        try:
            contas.login("cliente@example.com", SENHA, codigos[3], ip=f"10.0.0.{len(resultados)}")
            resultados.append("ok")
        except contas.ErroAcesso:
            resultados.append("negado")
    fios = [threading.Thread(target=tentar) for _ in range(8)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    assert resultados.count("ok") == 1, resultados


def test_novos_codigos_pedem_senha_e_codigo_e_invalidam_os_antigos(monkeypatch):
    cli = _cli_sem_fator("cliente", "cliente@example.com")
    seg, _, r = _ativar(cli)
    antigos = r["codigos_recuperacao"]
    monkeypatch.setattr(time, "time", lambda t=time.time(): t + 30)
    cod = totp.codigo(seg["segredo"], int(time.time() // 30))
    assert cli.post("/api/conta/segundo-fator/codigos", json={"senha": "errada errada 1", "codigo": cod},
                    headers=APP).status_code == 401
    novos = cli.post("/api/conta/segundo-fator/codigos", json={"senha": SENHA, "codigo": cod},
                     headers=APP).json()["codigos_recuperacao"]
    assert len(novos) == 10 and not set(novos) & set(antigos)
    assert novo_cli().post("/api/auth/login", json={"email": "cliente@example.com", "senha": SENHA,
                                                     "codigo": antigos[0]}, headers=APP).status_code == 401
    assert novo_cli().post("/api/auth/login", json={"email": "cliente@example.com", "senha": SENHA,
                                                     "codigo": novos[0]}, headers=APP).status_code == 200


def test_trocar_de_celular_pede_a_senha(cli_admin):
    assert cli_admin.post("/api/conta/totp/iniciar", headers=APP).status_code == 401       # sem senha: não troca
    assert cli_admin.post("/api/conta/totp/iniciar", json={"senha": "errada errada 1"}, headers=APP).status_code == 401
    seg = cli_admin.post("/api/conta/totp/iniciar", json={"senha": SENHA}, headers=APP).json()
    cod = totp.codigo(seg["segredo"], int(time.time() // 30))
    r = cli_admin.post("/api/conta/totp/confirmar", json={"codigo": cod}, headers=APP).json()
    assert r["usuario"]["totp_ativo"] and len(r["codigos_recuperacao"]) == 10
    assert "totp_trocado" in [x["evento"] for x in auditoria.listar(20)]


def test_zerar_segundo_fator_pelo_admin_e_pela_linha_de_comando(cli_admin):
    from analisegrafica.__main__ import main
    cliente = _cli_sem_fator("cliente", "cliente@example.com")
    _ativar(cliente)
    uid = cliente.get("/api/auth/eu").json()["usuario"]["id"]
    eu = cli_admin.get("/api/auth/eu").json()["usuario"]["id"]
    assert cli_admin.post(f"/api/admin/usuarios/{eu}/segundo-fator/zerar", headers=APP).status_code == 403
    assert cliente.post(f"/api/admin/usuarios/{uid}/segundo-fator/zerar", headers=APP).status_code == 403
    assert cli_admin.post(f"/api/admin/usuarios/{uid}/segundo-fator/zerar", headers=APP).json() == {"havia": True}
    assert cliente.get("/api/auth/eu").status_code == 401, "as sessões da conta caem"
    assert main(["zerar-segundo-fator", "admin@example.com"]) == 0                 # o único admin perdeu tudo
    admin = logar(novo_cli(), "admin@example.com")                                 # entra só com a senha…
    assert admin.get("/api/auth/eu").json()["usuario"]["precisa_2fa"] is True       # …e cai na pendência
    assert main(["zerar-segundo-fator", "ninguem@example.com"]) == 1
    assert "totp_zerado" in [x["evento"] for x in auditoria.listar(50)]


def test_guia_de_primeiro_acesso_por_conta(cli_cliente):
    assert cli_cliente.get("/api/auth/eu").json()["usuario"]["guia_visto"] is False
    assert cli_cliente.post("/api/conta/guia", headers=APP).json()["usuario"]["guia_visto"] is True
    outro = logar(novo_cli(), "cliente@example.com")                                # outro navegador, mesma conta
    assert outro.get("/api/auth/eu").json()["usuario"]["guia_visto"] is True


def test_codigos_de_recuperacao_so_como_hmac_no_banco():
    cli = _cli_sem_fator("cliente", "cliente@example.com")
    codigos = _ativar(cli)[2]["codigos_recuperacao"]
    cru = banco.CAMINHO.read_bytes() + b"".join(p.read_bytes() for p in banco.CAMINHO.parent.glob("acesso.db-*"))
    for c in codigos:
        assert c.encode() not in cru and c.replace("-", "").encode() not in cru


# ------------------------------------------------------------------ outras proteções
def test_caminho_estatico_nao_toca_unc_nem_sai_da_pasta(monkeypatch):
    import pathlib

    tocados = []
    real = pathlib.Path.is_file
    monkeypatch.setattr(pathlib.Path, "is_file", lambda self: tocados.append(str(self)) or real(self))
    ruins = ["\\\\servidor\\pasta\\x", "//servidor/pasta", "/etc/passwd", "C:/Windows/win.ini", "../CLAUDE.md",
             "assets/../../CLAUDE.md", "a\x00b", "assets\\..\\..\\x"]
    for c in ruins:
        assert modulo_app.caminho_estatico_seguro(c) is None, c
    assert tocados == [], f"o disco foi consultado para caminhos ruins: {tocados}"


def test_erro_interno_nao_vaza_detalhe(cli_admin):
    app = criar_app(aquecer=False)

    @app.get("/api/teste-erro")
    async def explode():
        raise RuntimeError("detalhe interno secreto")

    app.router.routes.insert(0, app.router.routes.pop())  # antes da rota coringa do frontend
    cli = TestClient(app, raise_server_exceptions=False)
    cli.cookies = cli_admin.cookies
    r = cli.get("/api/teste-erro")
    assert r.status_code == 500 and "secreto" not in r.text


@pytest.mark.parametrize("ataque", ["admin@example.com' OR '1'='1", "admin@example.com\"; DROP TABLE usuarios;--"])
def test_injecao_sql_no_login_nao_passa(ataque):
    criar_conta()
    r = novo_cli().post("/api/auth/login", json={"email": ataque, "senha": "' OR '1'='1"}, headers=APP)
    assert r.status_code == 401
    with sqlite3.connect(banco.CAMINHO) as c:
        assert c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1


def test_senha_pedida_com_a_sessao_aberta_tem_limite_e_bloqueio():
    """Revisão ECC (sessão 22): desligar o 2º fator / excluir a conta / trocar a senha contam a falha e respeitam o bloqueio
    — uma sessão esquecida aberta não vira chute de senha à vontade."""
    from conftest import SENHA, criar_conta
    from analisegrafica.acesso import contas
    uid = criar_conta("cliente", email="alvo@example.com")
    for _ in range(contas.MAX_FALHAS):
        with pytest.raises(contas.NaoAutenticado):
            contas.totp_desativar(uid, "chute errado", ip="127.0.0.1")
    with pytest.raises(contas.Bloqueado):
        contas.totp_desativar(uid, SENHA, ip="127.0.0.1")            # bloqueada: nem a senha certa passa agora
    with pytest.raises(contas.Bloqueado):
        contas.excluir_conta(uid, SENHA, ip="127.0.0.1")
