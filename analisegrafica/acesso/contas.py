"""Contas, autenticação e sessões — separação ADMINISTRADOR × CLIENTE.

ISO/IEC 27001:2022 (Anexo A) e 27002 — o que este módulo implementa:
- 5.15/5.18 controle e direitos de acesso: dois papéis, menor privilégio, o admin concede e revoga;
- 5.16 gestão de identidade: id aleatório por conta, e-mail único, contas desativáveis;
- 5.17 informação de autenticação: senha provisória com troca obrigatória, política de senha,
  hash scrypt, nunca registrada em log;
- 8.2 acesso privilegiado: papel admin separado, sessão mais curta, 2º fator (TOTP) OBRIGATÓRIO para o admin
  (sessão 40: sem ele a sessão só serve para cadastrá-lo) e disponível para o cliente, com códigos de recuperação,
  nunca fica sem administrador (o último admin não pode ser rebaixado/desativado/excluído);
- 8.5 autenticação segura: mensagem genérica de erro, tempo igual com ou sem conta, bloqueio
  progressivo após 5 erros, limite por endereço, sessão com expiração por inatividade e absoluta;
- 8.15 registro: todo evento relevante em `auditoria` (encadeado por hash).

LGPD (Lei 13.709/2018): dados mínimos (art. 6º III), ciência do aviso de privacidade versionada,
direitos do titular (art. 18): confirmação/acesso e portabilidade (`meus_dados`), correção
(`atualizar_perfil`), eliminação (`excluir_conta`); segurança (art. 46) e registro (art. 37).
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from . import alertas, auditoria, banco, cofre, qrcode, recuperacao, senhas, totp, uso

PAPEIS = ("admin", "cliente")
OCIOSIDADE = {"admin": 15 * 60, "cliente": 30 * 60}   # segundos sem uso até a sessão cair
ABSOLUTA = 12 * 3600                                    # sessão nunca passa de 12 h
MAX_FALHAS = 5
BLOQUEIO_BASE = 15 * 60
BLOQUEIO_MAX = 24 * 3600
LIMITE_IP = (100, 600)                                  # por endereço (ver _checar_limites)
AVISO_VERSAO = "2026-12-01.2"   # sessão 27: clientes escolhem receber os alertas por e-mail; preço-alvo (antes: 2026-12-01)
VALIDADE_CODIGO = 24 * 3600
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}$")
_NOME = re.compile(r"^[^\W\d_][\w .'\-]{1,79}$")


class ErroAcesso(Exception):
    status = 401

    def __init__(self, mensagem: str, **extra) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.extra = extra


class NaoAutenticado(ErroAcesso):
    status = 401


class Proibido(ErroAcesso):
    status = 403


class Bloqueado(ErroAcesso):
    status = 429


# ------------------------------------------------------------------ utilidades
def _agora() -> float:
    return time.time()


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else _agora(), timezone.utc).isoformat(timespec="seconds")


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def arquivo_primeiro_acesso() -> Path:
    return banco.CAMINHO.parent / "primeiro-acesso.txt"


def validar_email(email: str) -> str:
    e = (email or "").strip().lower()
    if not _EMAIL.match(e):
        raise ValueError("e-mail inválido")
    return e


def validar_nome(nome: str) -> str:
    n = " ".join((nome or "").split())
    if not _NOME.match(n):
        raise ValueError("nome: de 2 a 80 caracteres, letras, espaços, ponto, apóstrofo ou hífen")
    return n


def _exigir_senha_boa(senha: str, email: str, nome: str) -> None:
    erros = senhas.problemas(senha, email, nome)
    if erros:
        raise ValueError("senha fraca: " + "; ".join(erros))


def publico(u) -> dict:
    """O que a tela pode saber da conta (nunca hash, segredo do 2º fator, contadores internos)."""
    if u is None:
        return {}
    return {"id": u["id"], "nome": u["nome"], "email": u["email"], "papel": u["papel"], "ativo": bool(u["ativo"]),
            "trocar_senha": bool(u["trocar_senha"]), "aviso_ok": u["aviso_versao"] == AVISO_VERSAO,
            "totp_ativo": bool(u["totp_segredo"]), "criado_em": u["criado_em"], "ultimo_login": u["ultimo_login"],
            "bloqueado": bool(u["bloqueado_ate"] and u["bloqueado_ate"] > _agora()),
            # sessão 40: admin sem segundo fator = pendência (a sessão só serve para cadastrá-lo); guia por conta
            "precisa_2fa": precisa_2fa(u), "guia_visto": bool(u["guia_visto_em"])}


def precisa_2fa(u) -> bool:
    """O segundo fator é OBRIGATÓRIO para o administrador (ISO 27002 8.5; pedido do usuário, sessão 40)."""
    return u["papel"] == "admin" and not u["totp_segredo"]


def _usuario(con, *, id_: str | None = None, email: str | None = None):
    if id_ is not None:
        return con.execute("SELECT * FROM usuarios WHERE id = ?", (id_,)).fetchone()
    return con.execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()


def _admins_ativos(con, exceto: str | None = None) -> int:
    return con.execute("SELECT COUNT(*) FROM usuarios WHERE papel = 'admin' AND ativo = 1 AND id != ?",
                       (exceto or "",)).fetchone()[0]


# ------------------------------------------------------------------ limite de tentativas (no banco)
# Gravado no banco (sobrevive a reinício). Como todo acesso local vem de 127.0.0.1, um limite só por
# endereço viraria um limite GLOBAL: quem atacasse um e-mail travaria o login de todos. Por isso:
#   - por endereço + e-mail (hash): 10 em 10 min — trava o ataque a UMA conta (e a e-mail inexistente);
#   - por endereço: 100 em 10 min — trava quem testa senhas em muitas contas.
# Soma-se ao bloqueio da própria conta após 5 senhas erradas.
# sessão 24 (revisão ECC 1.4): o limite por e-mail é o MESMO número do bloqueio da conta (MAX_FALHAS) e a resposta é
# a MESMA — antes, e-mail sem conta só travava na 11ª tentativa e conta de verdade na 6ª, com texto "conta bloqueada":
# dava para descobrir quem tem conta. Login certo zera a contagem daquele e-mail.
LIMITE_CONTA = (MAX_FALHAS, 600)
MUITAS_TENTATIVAS = "muitas tentativas para esta conta; espere alguns minutos"


def _chaves_limite(ip: str, email: str) -> list[tuple[str, tuple[int, int]]]:
    alvo = hashlib.sha256((email or "").strip().lower().encode("utf-8")).hexdigest()[:16]
    return [(f"ip:{ip or '?'}", LIMITE_IP), (f"conta:{ip or '?'}:{alvo}", LIMITE_CONTA)]


def _checar_limites(ip: str, email: str = "") -> None:
    agora = _agora()
    estourou = None
    with banco.transacao() as c:
        # Só as chaves DESTE limite: a tabela também guarda os pedidos de código por e-mail ("codigo-email:", janela de
        # 1 h, preferencias_email.py). Limpar tudo com mais de 10 min zerava aquela conta (auditoria da sessão 44).
        c.execute("DELETE FROM tentativas WHERE quando < ? AND (chave LIKE 'ip:%' OR chave LIKE 'conta:%')",
                  (agora - max(LIMITE_IP[1], LIMITE_CONTA[1]),))
        for chave, (n, janela) in _chaves_limite(ip, email):
            if c.execute("SELECT COUNT(*) FROM tentativas WHERE chave = ? AND quando >= ?",
                         (chave, agora - janela)).fetchone()[0] >= n:
                estourou = chave.split(":")[0]
                break
        if estourou:
            auditoria.registrar("limite_ip", ip=ip, detalhe="por conta" if estourou == "conta" else "por endereço", con=c)
        else:
            for chave, _ in _chaves_limite(ip, email):
                c.execute("INSERT INTO tentativas (chave, quando) VALUES (?, ?)", (chave, agora))
    if estourou:  # erro só DEPOIS de gravar (exceção dentro da transação desfaria o registro)
        raise Bloqueado(MUITAS_TENTATIVAS if estourou == "conta" else "muitas tentativas deste endereço; espere alguns minutos")


def _zerar_limite_da_conta(ip: str, email: str) -> None:
    chave = _chaves_limite(ip, email)[1][0]
    with banco.transacao() as c:
        c.execute("DELETE FROM tentativas WHERE chave = ?", (chave,))


def limpar_limites() -> None:
    if not banco.CAMINHO.exists():  # não cria banco só para limpar
        return
    with banco.transacao() as c:
        c.execute("DELETE FROM tentativas")


# ------------------------------------------------------------------ primeiro acesso (cria o admin)
def precisa_primeiro_acesso() -> bool:
    with banco.conexao() as c:
        return _admins_ativos(c) == 0 and c.execute("SELECT COUNT(*) FROM usuarios WHERE papel='admin'").fetchone()[0] == 0


def garantir_codigo_primeiro_acesso() -> str | None:
    """Sem nenhum admin: gera um código de uso único (24 h) em primeiro-acesso.txt, na pasta local.
    O atalho do app abre o navegador já com ele; nada passa pela rede."""
    if not precisa_primeiro_acesso():
        arquivo_primeiro_acesso().unlink(missing_ok=True)
        return None
    arq = arquivo_primeiro_acesso()
    with banco.transacao() as c:
        lin = c.execute("SELECT * FROM primeiro_acesso WHERE id = 1").fetchone()
        if lin and lin["expira_em"] > _agora() and arq.exists():
            atual = arq.read_text(encoding="utf-8").strip()
            if hmac.compare_digest(_sha(atual), lin["codigo_hash"]):
                return atual
        codigo = secrets.token_urlsafe(18)
        c.execute("INSERT OR REPLACE INTO primeiro_acesso (id, codigo_hash, expira_em) VALUES (1, ?, ?)",
                  (_sha(codigo), _agora() + VALIDADE_CODIGO))
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(codigo, encoding="utf-8")
    return codigo


def primeiro_acesso(codigo: str, nome: str, email: str, senha: str, ip: str = "") -> tuple[str, dict]:
    _checar_limites(ip, "primeiro-acesso")
    nome, email = validar_nome(nome), validar_email(email)
    with banco.transacao() as c:
        if c.execute("SELECT COUNT(*) FROM usuarios WHERE papel='admin'").fetchone()[0]:
            raise Proibido("o administrador já foi criado")
        lin = c.execute("SELECT * FROM primeiro_acesso WHERE id = 1").fetchone()
        if not lin or lin["expira_em"] < _agora() or not hmac.compare_digest(_sha(codigo or ""), lin["codigo_hash"]):
            raise Proibido("código de primeiro acesso inválido ou vencido — abra o app pelo atalho de novo")
        _exigir_senha_boa(senha, email, nome)
        uid = secrets.token_hex(8)
        agora = _iso()
        c.execute("INSERT INTO usuarios (id, email, nome, papel, senha_hash, criado_em, atualizado_em, aviso_versao, "
                  "aviso_em) VALUES (?, ?, ?, 'admin', ?, ?, ?, ?, ?)",
                  (uid, email, nome, senhas.gerar_hash(senha), agora, agora, AVISO_VERSAO, agora))
        c.execute("DELETE FROM primeiro_acesso")
        auditoria.registrar("primeiro_acesso", uid, ip=ip, con=c)
    arquivo_primeiro_acesso().unlink(missing_ok=True)
    return _abrir_sessao(uid, ip, "login_ok")


# ------------------------------------------------------------------ login / sessão
GENERICA = "e-mail ou senha incorretos"


def _falhou(uid: str, ip: str) -> None:
    """Conta a falha e, a partir da 5ª seguida, bloqueia (15 min, dobrando até 24 h). Grava ANTES de
    sinalizar o erro: uma exceção dentro da transação desfaria o contador e o registro."""
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET falhas = falhas + 1 WHERE id = ?", (uid,))
        falhas = c.execute("SELECT falhas FROM usuarios WHERE id = ?", (uid,)).fetchone()[0]
        bloqueio = None
        if falhas >= MAX_FALHAS:
            bloqueio = _agora() + min(BLOQUEIO_MAX, BLOQUEIO_BASE * 2 ** (falhas - MAX_FALHAS))
            c.execute("UPDATE usuarios SET bloqueado_ate = ? WHERE id = ?", (bloqueio, uid))
        auditoria.registrar("conta_bloqueada" if bloqueio else "login_falha", uid, ip=ip,
                            detalhe=f"falhas seguidas: {falhas}", con=c)


def login(email: str, senha: str, codigo_totp: str = "", ip: str = "") -> tuple[str, dict]:
    _checar_limites(ip, email)
    try:
        email = validar_email(email)
    except ValueError:
        email = ""
    with banco.conexao() as c:  # leitura; o scrypt roda FORA da trava de escrita
        u = _usuario(c, email=email) if email else None
    if u is None:
        senhas.verificar(senha or "", senhas.hash_falso())   # mesmo tempo: não revela quem tem conta
        auditoria.registrar("login_sem_conta", ip=ip)
        raise NaoAutenticado(GENERICA)
    if u["bloqueado_ate"] and u["bloqueado_ate"] > _agora():
        senhas.verificar(senha or "", senhas.hash_falso())   # mesmo tempo e mesma resposta de um e-mail sem conta
        auditoria.registrar("login_bloqueado", u["id"], ip=ip)
        raise Bloqueado(MUITAS_TENTATIVAS)
    if not senhas.verificar(senha or "", u["senha_hash"]):
        _falhou(u["id"], ip)
        raise NaoAutenticado(GENERICA)
    if not u["ativo"]:   # antes do 2º fator: um código de recuperação não se gasta numa conta desativada
        auditoria.registrar("login_conta_inativa", u["id"], ip=ip)
        raise NaoAutenticado(GENERICA)
    passo, restantes = None, None
    if u["totp_segredo"]:
        codigo = (codigo_totp or "").strip()
        if not codigo:
            raise NaoAutenticado("informe o código do aplicativo autenticador (ou um código de recuperação)",
                                 precisa_totp=True)
        if recuperacao.parece_codigo(codigo):
            with banco.transacao() as c:   # uso único: UPDATE condicionado, só um pedido passa
                usou = recuperacao.usar(c, u["id"], codigo)
                restantes = recuperacao.restantes(c, u["id"]) if usou else None
            if not usou:
                _falhou(u["id"], ip)
                raise NaoAutenticado("código de recuperação incorreto ou já usado", precisa_totp=True)
            auditoria.registrar("codigo_recuperacao_usado", u["id"], ip=ip, detalhe=f"restam {restantes}")
        else:
            passo = totp.verificar(cofre.abrir_texto(u["totp_segredo"]), codigo, u["totp_ultimo_passo"])
            if passo is None:
                _falhou(u["id"], ip)
                raise NaoAutenticado("código do autenticador incorreto ou já usado", precisa_totp=True)
    novo_hash = senhas.gerar_hash(senha) if senhas.precisa_rehash(u["senha_hash"]) else u["senha_hash"]
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET falhas = 0, bloqueado_ate = NULL, ultimo_login = ?, senha_hash = ?, "
                  "totp_ultimo_passo = COALESCE(?, totp_ultimo_passo) WHERE id = ?",
                  (_iso(), novo_hash, passo, u["id"]))
    _zerar_limite_da_conta(ip, email)
    token, pub = _abrir_sessao(u["id"], ip, "login_ok")
    if restantes is not None:   # a tela avisa: entrou com código de recuperação, restam N (e oferece gerar novos)
        pub = pub | {"recuperacao_restantes": restantes}
    return token, pub


def _abrir_sessao(uid: str, ip: str, evento: str) -> tuple[str, dict]:
    token = secrets.token_urlsafe(32)
    agora = _agora()
    with banco.transacao() as c:
        c.execute("INSERT INTO sessoes (token_hash, usuario_id, criada_em, ultimo_uso, expira_em) VALUES (?, ?, ?, ?, ?)",
                  (_sha(token), uid, agora, agora, agora + ABSOLUTA))
        auditoria.registrar(evento, uid, ip=ip, con=c)
        u = _usuario(c, id_=uid)
    return token, publico(u)


def validar(token: str | None, atividade: bool = True) -> dict | None:
    """Sessão → conta pública (ou None). Só renova o 'último uso' com ATIVIDADE do usuário: as
    consultas automáticas da tela (cabeçalho X-Analise-Fundo) não impedem a queda por inatividade."""
    if not token or len(token) > 200:
        return None
    th = _sha(token)
    agora = _agora()
    with banco.conexao() as c:
        s = c.execute("SELECT * FROM sessoes WHERE token_hash = ?", (th,)).fetchone()
        if not s:
            return None
        u = _usuario(c, id_=s["usuario_id"])
        if (u is None or not u["ativo"] or s["expira_em"] < agora
                or agora - s["ultimo_uso"] > OCIOSIDADE.get(u["papel"], 900)):
            c.execute("DELETE FROM sessoes WHERE token_hash = ?", (th,))
            return None
        if atividade and agora - s["ultimo_uso"] > 30:
            c.execute("UPDATE sessoes SET ultimo_uso = ? WHERE token_hash = ?", (agora, th))
        return publico(u) | {"sessao_expira_em": _iso(s["expira_em"])}


def logout(token: str | None, ip: str = "") -> None:
    if not token:
        return
    with banco.transacao() as c:
        s = c.execute("SELECT usuario_id FROM sessoes WHERE token_hash = ?", (_sha(token),)).fetchone()
        c.execute("DELETE FROM sessoes WHERE token_hash = ?", (_sha(token),))
        if s:
            auditoria.registrar("logout", s["usuario_id"], ip=ip, con=c)


def _encerrar(con, uid: str, exceto_token: str | None = None) -> int:
    if exceto_token:
        return con.execute("DELETE FROM sessoes WHERE usuario_id = ? AND token_hash != ?",
                           (uid, _sha(exceto_token))).rowcount
    return con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (uid,)).rowcount


# ------------------------------------------------------------------ a própria conta
def _conferir_senha_da_sessao(uid: str, senha: str, ip: str, erro: str):
    """Senha pedida a quem JÁ tem sessão (trocar senha, desligar o 2º fator, excluir a conta): mesmo limite de tentativas,
    mesmo bloqueio e mesma contagem de falhas do login — uma sessão esquecida aberta não vira chute de senha à vontade
    (revisão ECC, sessão 22)."""
    with banco.conexao() as c:
        u = _usuario(c, id_=uid)
    _checar_limites(ip, u["email"])
    if u["bloqueado_ate"] and u["bloqueado_ate"] > _agora():
        minutos = int((u["bloqueado_ate"] - _agora()) // 60) + 1
        raise Bloqueado(f"conta bloqueada por tentativas erradas; tente de novo em {minutos} min")
    if not senhas.verificar(senha or "", u["senha_hash"]):
        _falhou(uid, ip)
        raise NaoAutenticado(erro)
    return u


def trocar_senha(uid: str, atual: str, nova: str, token: str | None, ip: str = "") -> dict:
    u = _conferir_senha_da_sessao(uid, atual, ip, "senha atual incorreta")
    if hmac.compare_digest(atual.encode("utf-8"), nova.encode("utf-8")):
        raise ValueError("a nova senha precisa ser diferente da atual")
    _exigir_senha_boa(nova, u["email"], u["nome"])
    novo_hash = senhas.gerar_hash(nova)
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 0, atualizado_em = ? WHERE id = ?",
                  (novo_hash, _iso(), uid))
        _encerrar(c, uid, exceto_token=token)  # as outras sessões caem
        auditoria.registrar("senha_trocada", uid, ip=ip, con=c)
        return publico(_usuario(c, id_=uid))


def aceitar_aviso(uid: str, ip: str = "") -> dict:
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET aviso_versao = ?, aviso_em = ? WHERE id = ?", (AVISO_VERSAO, _iso(), uid))
        auditoria.registrar("aviso_aceito", uid, ip=ip, detalhe=f"versão {AVISO_VERSAO}", con=c)
        return publico(_usuario(c, id_=uid))


def atualizar_perfil(uid: str, nome: str, ip: str = "") -> dict:
    nome = validar_nome(nome)
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET nome = ?, atualizado_em = ? WHERE id = ?", (nome, _iso(), uid))
        auditoria.registrar("perfil_alterado", uid, ip=ip, con=c)
        return publico(_usuario(c, id_=uid))


def meus_dados(uid: str, ip: str = "", registrar_exportacao: bool = False) -> dict:
    """LGPD art. 18 (confirmação, acesso, portabilidade): TUDO o que o app guarda sobre a pessoa."""
    with banco.conexao() as c:
        u = _usuario(c, id_=uid)
        sess = [{"criada_em": _iso(s["criada_em"]), "ultimo_uso": _iso(s["ultimo_uso"]), "expira_em": _iso(s["expira_em"])}
                for s in c.execute("SELECT * FROM sessoes WHERE usuario_id = ?", (uid,))]
        carteiras = [{"nome": r["nome"], "criada_em": r["criado_em"],
                      "ativos": [{"ticker": i["ticker"], "desde": i["criado_em"]} for i in c.execute(
                          "SELECT ticker, criado_em FROM carteira_itens WHERE carteira_id = ? ORDER BY criado_em, rowid", (r["id"],))]}
                     for r in c.execute("SELECT id, nome, criado_em FROM carteiras WHERE usuario_id = ? ORDER BY criado_em, rowid", (uid,)).fetchall()]
        tempo_de_uso = uso.exportar(c, uid)
        alertas_media = alertas.exportar(c, uid)
        from . import rastreadores as ac_rastreadores   # local: rastreadores importa carteira, que importa banco
        rastreadores_salvos = ac_rastreadores.exportar(c, uid)
        from . import preferencias_email   # local: preferencias_email importa contas (Bloqueado)
        alertas_por_email = preferencias_email.exportar(c, uid)
    if registrar_exportacao:
        auditoria.registrar("dados_exportados", uid, ip=ip)
    return {
        "titular": {"nome": u["nome"], "email": u["email"], "papel": u["papel"], "criado_em": u["criado_em"],
                    "atualizado_em": u["atualizado_em"], "ultimo_login": u["ultimo_login"],
                    "segundo_fator": bool(u["totp_segredo"]),
                    "aviso_privacidade": {"versao": u["aviso_versao"], "ciencia_em": u["aviso_em"]}},
        "senha": "guardada só como hash scrypt — nem o administrador consegue ler",
        "sessoes_ativas": sess,
        "carteiras": carteiras,
        "tempo_de_uso": tempo_de_uso,
        "alertas_de_media": alertas_media,
        "rastreadores": rastreadores_salvos,
        "alertas_por_email": alertas_por_email,
        "registros_de_seguranca": auditoria.listar(500, usuario_id=uid),
        "finalidade": ("autenticação e segurança do acesso ao Análise Gráfica; carteiras = listas de ativos que você montou "
                       "para acompanhar; tempo de uso = só se você ligou, para os seus gráficos e alertas; alertas (médias, "
                       "regiões de liquidez, suporte e resistência, preço-alvo) = as regras que você criou nas carteiras e os "
                       "avisos que elas deram; alertas por e-mail = só se você ligou e confirmou, os tipos que você escolheu"),
        "gerado_em": _iso(),
    }


def excluir_conta(uid: str, senha: str, ip: str = "") -> None:
    """LGPD art. 18, VI. Os registros de segurança ficam (obrigação de segurança, art. 16 I), mas só
    com o id aleatório — sem a conta, ele não identifica mais ninguém."""
    _conferir_senha_da_sessao(uid, senha, ip, "senha incorreta")
    with banco.transacao() as c:
        u = _usuario(c, id_=uid)
        if u["papel"] == "admin" and _admins_ativos(c, exceto=uid) == 0:
            raise Proibido("você é o único administrador: crie outro admin antes de excluir a sua conta")
        c.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
        auditoria.registrar("conta_excluida", uid, ip=ip, con=c)


# ------------------------------------------------------------------ segundo fator
def totp_iniciar(uid: str, senha: str = "", ip: str = "") -> dict:
    """Semente nova (pendente até confirmar). Com o fator JÁ ativo (trocar de celular), pede a senha: uma sessão
    esquecida aberta não troca o segundo fator de ninguém."""
    with banco.conexao() as c:
        u = _usuario(c, id_=uid)
    if u["totp_segredo"]:
        _conferir_senha_da_sessao(uid, senha, ip, "senha incorreta")
    segredo = totp.novo_segredo()
    with banco.transacao() as c:
        # guardado CIFRADO (DPAPI do Windows); o texto puro só aparece agora, na tela de configuração
        c.execute("UPDATE usuarios SET totp_pendente = ? WHERE id = ?", (cofre.proteger_texto(segredo), uid))
    uri = totp.uri(segredo, u["email"])
    # sessão 32: o QR code do mesmo endereço, para o aplicativo autenticador ler pela câmera (sem digitar a chave)
    return {"segredo": segredo, "uri": uri, "qr": qrcode.svg_data_uri(uri)}


def totp_confirmar(uid: str, codigo: str, ip: str = "") -> tuple[dict, list[str]]:
    """Código certo → o fator passa a valer e saem 10 códigos de recuperação NOVOS (em claro só agora)."""
    with banco.transacao() as c:
        u = _usuario(c, id_=uid)
        if not u["totp_pendente"]:
            raise ValueError("comece a configuração do segundo fator primeiro")
        passo = totp.verificar(cofre.abrir_texto(u["totp_pendente"]), codigo)
        if passo is None:
            raise ValueError("código inválido — confira a hora do celular e digite o código atual")
        trocou = bool(u["totp_segredo"])
        c.execute("UPDATE usuarios SET totp_segredo = totp_pendente, totp_pendente = NULL, totp_ultimo_passo = ? "
                  "WHERE id = ?", (passo, uid))
        codigos = recuperacao.gerar(c, uid)
        auditoria.registrar("totp_trocado" if trocou else "totp_ativado", uid, ip=ip, con=c)
        return publico(_usuario(c, id_=uid)), codigos


def totp_desativar(uid: str, senha: str, ip: str = "") -> dict:
    with banco.conexao() as c:
        if _usuario(c, id_=uid)["papel"] == "admin":
            raise Proibido("o segundo fator é obrigatório para o administrador; para mudar de celular, use "
                           "\"Trocar de celular\"")
    _conferir_senha_da_sessao(uid, senha, ip, "senha incorreta")
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET totp_segredo = NULL, totp_pendente = NULL, totp_ultimo_passo = NULL WHERE id = ?",
                  (uid,))
        recuperacao.apagar(c, uid)
        auditoria.registrar("totp_desativado", uid, ip=ip, con=c)
        return publico(_usuario(c, id_=uid))


def situacao_segundo_fator(uid: str) -> dict:
    with banco.conexao() as c:
        u = _usuario(c, id_=uid)
        return {"ativo": bool(u["totp_segredo"]), "obrigatorio": u["papel"] == "admin",
                "codigos_restantes": recuperacao.restantes(c, uid)}


def novos_codigos_recuperacao(uid: str, senha: str, codigo: str, ip: str = "") -> list[str]:
    """Troca os 10 códigos (os antigos deixam de valer). Pede a senha E um código do aplicativo."""
    u = _conferir_senha_da_sessao(uid, senha, ip, "senha incorreta")
    if not u["totp_segredo"]:
        raise ValueError("ative o segundo fator primeiro")
    passo = totp.verificar(cofre.abrir_texto(u["totp_segredo"]), codigo, u["totp_ultimo_passo"])
    if passo is None:
        _falhou(uid, ip)
        raise NaoAutenticado("código do autenticador incorreto ou já usado")
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET totp_ultimo_passo = ?, falhas = 0 WHERE id = ?", (passo, uid))
        codigos = recuperacao.gerar(c, uid)
        auditoria.registrar("codigos_recuperacao_novos", uid, ip=ip, con=c)
    return codigos


def zerar_segundo_fator(uid: str, *, admin_id: str | None = None, ip: str = "") -> bool:
    """Apaga o segundo fator e os códigos e derruba as sessões: no próximo login a pessoa cadastra de novo (o admin,
    obrigatoriamente). Pelo admin (outra conta, depois de conferir a identidade fora do app) ou pela linha de comando
    deste computador (`python -m analisegrafica zerar-segundo-fator`, quando o único admin perdeu o celular e os códigos)."""
    if admin_id is not None and admin_id == uid:
        raise Proibido("o seu próprio segundo fator não se zera por aqui: use um código de recuperação")
    with banco.transacao() as c:
        u = _usuario(c, id_=uid)
        if u is None:
            raise LookupError("conta não encontrada")
        havia = bool(u["totp_segredo"])
        c.execute("UPDATE usuarios SET totp_segredo = NULL, totp_pendente = NULL, totp_ultimo_passo = NULL WHERE id = ?",
                  (uid,))
        recuperacao.apagar(c, uid)
        _encerrar(c, uid)
        auditoria.registrar("totp_zerado", admin_id, alvo_id=uid, ip=ip,
                            detalhe="pelo admin" if admin_id else "linha de comando local", con=c)
    return havia


def marcar_guia_visto(uid: str) -> dict:
    """O guia de primeiro acesso não abre mais sozinho nesta conta, em nenhum navegador (o botão continua)."""
    with banco.transacao() as c:
        c.execute("UPDATE usuarios SET guia_visto_em = COALESCE(guia_visto_em, ?) WHERE id = ?", (_iso(), uid))
        return publico(_usuario(c, id_=uid))


# ------------------------------------------------------------------ administração (só admin)
def listar_usuarios() -> list[dict]:
    with banco.conexao() as c:
        return [publico(u) | {"sessoes": c.execute("SELECT COUNT(*) FROM sessoes WHERE usuario_id = ?",
                                                    (u["id"],)).fetchone()[0]}
                for u in c.execute("SELECT * FROM usuarios ORDER BY papel, nome")]


def criar_usuario(admin_id: str, nome: str, email: str, papel: str = "cliente", ip: str = "") -> dict:
    """Provisionamento formal (ISO 5.18): o admin cria; a senha provisória aparece UMA vez."""
    if papel not in PAPEIS:
        raise ValueError("papel deve ser 'admin' ou 'cliente'")
    nome, email = validar_nome(nome), validar_email(email)
    provisoria = senhas.senha_provisoria()
    uid = secrets.token_hex(8)
    with banco.transacao() as c:
        if _usuario(c, email=email):
            raise ValueError("já existe uma conta com esse e-mail")
        agora = _iso()
        c.execute("INSERT INTO usuarios (id, email, nome, papel, senha_hash, trocar_senha, criado_em, atualizado_em) "
                  "VALUES (?, ?, ?, ?, ?, 1, ?, ?)", (uid, email, nome, papel, senhas.gerar_hash(provisoria), agora, agora))
        auditoria.registrar("usuario_criado", admin_id, alvo_id=uid, ip=ip, detalhe=f"papel {papel}", con=c)
        return {"usuario": publico(_usuario(c, id_=uid)), "senha_provisoria": provisoria}


def alterar_usuario(admin_id: str, uid: str, ativo: bool | None = None, papel: str | None = None, ip: str = "") -> dict:
    if papel is not None and papel not in PAPEIS:
        raise ValueError("papel deve ser 'admin' ou 'cliente'")
    with banco.transacao() as c:
        u = _usuario(c, id_=uid)
        if u is None:
            raise LookupError("conta não encontrada")
        perde_admin = u["papel"] == "admin" and u["ativo"] and (ativo is False or papel == "cliente")
        if perde_admin and _admins_ativos(c, exceto=uid) == 0:
            raise Proibido("o sistema não pode ficar sem administrador ativo")
        mud = []
        if ativo is not None and bool(ativo) != bool(u["ativo"]):
            c.execute("UPDATE usuarios SET ativo = ? WHERE id = ?", (int(bool(ativo)), uid))
            mud.append("ativada" if ativo else "desativada")
            if not ativo:
                _encerrar(c, uid)
        if papel is not None and papel != u["papel"]:
            c.execute("UPDATE usuarios SET papel = ? WHERE id = ?", (papel, uid))
            mud.append(f"papel {u['papel']} → {papel}")
            _encerrar(c, uid)  # privilégio mudou: entra de novo
        if mud:
            c.execute("UPDATE usuarios SET atualizado_em = ? WHERE id = ?", (_iso(), uid))
            auditoria.registrar("usuario_alterado", admin_id, alvo_id=uid, ip=ip, detalhe=", ".join(mud), con=c)
        return publico(_usuario(c, id_=uid))


def redefinir_senha(admin_id: str, uid: str, ip: str = "") -> dict:
    provisoria = senhas.senha_provisoria()
    with banco.transacao() as c:
        if _usuario(c, id_=uid) is None:
            raise LookupError("conta não encontrada")
        c.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 1, falhas = 0, bloqueado_ate = NULL, "
                  "atualizado_em = ? WHERE id = ?", (senhas.gerar_hash(provisoria), _iso(), uid))
        _encerrar(c, uid)
        auditoria.registrar("senha_redefinida", admin_id, alvo_id=uid, ip=ip, con=c)
        return {"usuario": publico(_usuario(c, id_=uid)), "senha_provisoria": provisoria}


def encerrar_sessoes(admin_id: str, uid: str, ip: str = "") -> int:
    with banco.transacao() as c:
        n = _encerrar(c, uid)
        auditoria.registrar("sessoes_encerradas", admin_id, alvo_id=uid, ip=ip, detalhe=f"{n} sessão(ões)", con=c)
        return n


def excluir_usuario(admin_id: str, uid: str, ip: str = "") -> None:
    with banco.transacao() as c:
        u = _usuario(c, id_=uid)
        if u is None:
            raise LookupError("conta não encontrada")
        if u["papel"] == "admin" and _admins_ativos(c, exceto=uid) == 0:
            raise Proibido("o sistema não pode ficar sem administrador ativo")
        c.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
        auditoria.registrar("usuario_excluido", admin_id, alvo_id=uid, ip=ip, con=c)


def manutencao() -> dict:
    """Ao subir o app: sessões vencidas somem; auditoria além da retenção é apagada (LGPD art. 15/16);
    backup se o último tiver mais de 24 h."""
    with banco.transacao() as c:
        sess = c.execute("DELETE FROM sessoes WHERE expira_em < ?", (_agora(),)).rowcount
    return {"sessoes_removidas": sess, "auditoria_removida": auditoria.purgar(), "totp_cifrados": cifrar_totp_antigos(),
            "backup": backup_se_preciso()}


def cifrar_totp_antigos() -> int:
    """Segredos do 2º fator gravados em texto puro (antes de 17/11/2026) passam a ficar cifrados."""
    n = 0
    with banco.transacao() as c:
        for u in c.execute("SELECT id, totp_segredo, totp_pendente FROM usuarios").fetchall():
            for col in ("totp_segredo", "totp_pendente"):
                if u[col] and not cofre.protegido(u[col]):
                    c.execute(f"UPDATE usuarios SET {col} = ? WHERE id = ?",  # noqa: S608 — coluna de lista fixa
                              (cofre.proteger_texto(u[col]), u["id"]))
                    n += 1
    return n


INTERVALO_BACKUP = 24 * 3600


def backup_se_preciso(horas: float | None = None, admin_id: str | None = None, ip: str = "") -> dict:
    """Backup automático (horas=None → 24 h desde o último) ou manual (horas=0)."""
    limite = INTERVALO_BACKUP if horas is None else horas * 3600
    ult = banco.listar_backups()
    if ult and _agora() - ult[0]["quando"] < limite:
        return {"feito": False, "motivo": "backup recente", "ultimo": ult[0]["nome"]}
    r = banco.fazer_backup()
    if r.get("feito"):
        auditoria.registrar("backup_feito", admin_id, ip=ip, detalhe=f"{'manual' if admin_id else 'automático'}: {r['nome']}")
    return r
