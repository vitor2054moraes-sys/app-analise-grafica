"""Alertas por e-mail — a escolha de CADA pessoa (sessão 27).

Pedido do usuário: "o cliente escolhe se quer ou não receber e o que receber, como exemplo valor de um ativo chegou x".

- **Se quer receber** (`ligado`): desligado por padrão; só a própria pessoa liga e desliga (consentimento, LGPD art. 7º I
  e art. 8º §5º — revogável a qualquer momento, sem custo). Vai para o e-mail DA CONTA dela.
- **O que receber** (`tipos`): preço-alvo, médias, regiões de liquidez, suporte e resistência, rastreadores salvos.
- **Endereço confirmado** antes do 1º envio (confirmação dupla): o app manda um código de 6 dígitos para o e-mail da conta e
  a pessoa digita o código na tela. Quem criou a conta foi o administrador; se ele digitou o e-mail errado, nenhum alerta
  vai parar na caixa de um estranho. Guardamos só o HASH do endereço confirmado: se o e-mail da conta mudar, precisa
  confirmar de novo.
- Só avisos de DEPOIS do consentimento (`desde`) e no máximo LIMITE_DIA e-mails por pessoa por dia.
- Para o ADMINISTRADOR, a linha guarda só os `tipos`: liga/desliga e o destinatário dele continuam em Configurações deste
  computador → E-mail (sessão 26, `EMAIL_ALERTAS`/`EMAIL_PARA`).

Dado pessoal: entra na exportação (`exportar`) e sai com a conta (ON DELETE CASCADE). Auditoria sem endereço nem código.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import auditoria, banco
from .contas import Bloqueado

CATEGORIAS = {"preco": "Preço-alvo", "media": "Médias móveis", "regiao": "Regiões de liquidez",
              "sr": "Suporte e resistência", "medo": "Medo × ganância extremos", "rastreador": "Rastreadores salvos"}
# tipo do alerta (alertas_media.tipo) → categoria; os avisos dos rastreadores são a categoria "rastreador"
TIPO_CATEGORIA = {"simples": "media", "exponencial": "media", "regiao": "regiao", "sr": "sr", "preco": "preco", "medo": "medo"}
# (sessão 36) quem já escolheu os tipos NÃO ganha "medo" sozinho: o consentimento é por tipo (LGPD); quem nunca escolheu
# (o padrão) recebe todos
FUSO = ZoneInfo("America/Sao_Paulo")
CODIGO_MIN = 30              # validade do código
CODIGO_TENTATIVAS = 5        # erros por código (depois, peça outro)
CODIGOS_POR_HORA = 3
LIMITE_DIA = 24              # e-mails de alerta por pessoa por dia
FALHAS_DESLIGA = 3           # o servidor recusou o endereço 3 vezes seguidas → desliga e avisa na tela


class MuitosCodigos(Bloqueado):
    """Pediu código demais em pouco tempo (HTTP 429)."""


def _agora() -> float:
    return time.time()


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(_agora() if ts is None else ts, timezone.utc).isoformat(timespec="seconds")


def hoje(ts: float | None = None) -> str:
    return datetime.fromtimestamp(_agora() if ts is None else ts, FUSO).date().isoformat()


def _hash_email(email: str) -> str:
    return hashlib.sha256((email or "").strip().lower().encode("utf-8")).hexdigest()


def _hash_codigo(uid: str, codigo: str) -> str:
    return hashlib.sha256(f"{uid}:{codigo}".encode("utf-8")).hexdigest()


def _linha(c: sqlite3.Connection, uid: str) -> sqlite3.Row | None:
    return c.execute("SELECT * FROM alertas_email_pref WHERE usuario_id = ?", (uid,)).fetchone()


def _garantir(c: sqlite3.Connection, uid: str) -> sqlite3.Row:
    c.execute("INSERT OR IGNORE INTO alertas_email_pref (usuario_id, tipos, atualizado_em) VALUES (?, ?, ?)",
              (uid, ",".join(CATEGORIAS), _iso()))
    return _linha(c, uid)


def _tipos(texto: str | None) -> list[str]:
    escolhidos = {t for t in (texto or "").split(",") if t}
    return [t for t in CATEGORIAS if t in escolhidos]          # na ordem da tela


def validar_tipos(tipos) -> list[str]:
    ts = list(dict.fromkeys(tipos or []))
    ruins = [t for t in ts if t not in CATEGORIAS]
    if ruins:
        raise ValueError(f"tipo de alerta desconhecido: {', '.join(map(str, ruins))}")
    return [t for t in CATEGORIAS if t in ts]


def _email_da_conta(c: sqlite3.Connection, uid: str) -> sqlite3.Row:
    u = c.execute("SELECT email, papel, ativo FROM usuarios WHERE id = ?", (uid,)).fetchone()
    if u is None:
        raise LookupError("conta não encontrada")
    return u


def _publico(r: sqlite3.Row | None, u: sqlite3.Row, agora: float) -> dict:
    if r is None:
        return {"ligado": False, "tipos": list(CATEGORIAS), "confirmado": False, "aguardando_codigo": False,
                "desde": None, "envios_hoje": 0, "limite_dia": LIMITE_DIA, "ultimo_erro": None, "admin": u["papel"] == "admin"}
    confirmado = bool(r["email_hash"]) and hmac.compare_digest(r["email_hash"], _hash_email(u["email"]))
    return {"ligado": bool(r["ligado"]), "tipos": _tipos(r["tipos"]), "confirmado": confirmado,
            "aguardando_codigo": bool(r["codigo_hash"]) and (r["codigo_expira"] or 0) > agora,
            "desde": r["desde"], "envios_hoje": r["n_envios"] if r["dia_envios"] == hoje(agora) else 0,
            "limite_dia": LIMITE_DIA, "ultimo_erro": r["ultimo_erro"], "admin": u["papel"] == "admin"}


def ver(uid: str) -> dict:
    with banco.conexao() as c:
        return _publico(_linha(c, uid), _email_da_conta(c, uid), _agora())


def definir(uid: str, ligado: bool | None = None, tipos=None, ip: str = "") -> dict:
    """Liga/desliga e escolhe os tipos. Ligar sem o endereço confirmado deixa `ligado` com `confirmado` falso: nada sai até
    a pessoa digitar o código (a rota pede o código logo em seguida)."""
    ts = None if tipos is None else validar_tipos(tipos)
    with banco.transacao() as c:
        u = _email_da_conta(c, uid)
        r = _garantir(c, uid)
        if ts is not None:
            if not ts and (ligado if ligado is not None else bool(r["ligado"])) and u["papel"] != "admin":
                raise ValueError("escolha pelo menos um tipo de alerta (ou desligue o envio por e-mail)")
            c.execute("UPDATE alertas_email_pref SET tipos = ?, atualizado_em = ? WHERE usuario_id = ?", (",".join(ts), _iso(), uid))
        if ligado is not None and u["papel"] != "admin" and bool(ligado) != bool(r["ligado"]):
            if ligado:
                if ts is None and not _tipos(r["tipos"]):   # tinha desmarcado tudo: ligar sem tipo não mandaria nada
                    c.execute("UPDATE alertas_email_pref SET tipos = ? WHERE usuario_id = ?", (",".join(CATEGORIAS), uid))
                confirmado = bool(r["email_hash"]) and hmac.compare_digest(r["email_hash"], _hash_email(u["email"]))
                # consentimento: só avisos de agora em diante (se ainda falta confirmar, `desde` vem na confirmação)
                c.execute("UPDATE alertas_email_pref SET ligado = 1, desde = ?, falhas = 0, ultimo_erro = NULL, atualizado_em = ? "
                          "WHERE usuario_id = ?", (_iso() if confirmado else None, _iso(), uid))
            else:
                c.execute("UPDATE alertas_email_pref SET ligado = 0, desde = NULL, codigo_hash = NULL, codigo_expira = NULL, "
                          "atualizado_em = ? WHERE usuario_id = ?", (_iso(), uid))
            auditoria.registrar("alertas_email_ligado" if ligado else "alertas_email_desligado", uid, ip=ip, con=c)
        return _publico(_linha(c, uid), u, _agora())


def novo_codigo(uid: str) -> tuple[str, str]:
    """Gera o código de confirmação (o anterior deixa de valer). Devolve (código, e-mail da conta) para quem vai mandar."""
    agora = _agora()
    chave = f"codigo-email:{uid}"
    with banco.transacao() as c:
        u = _email_da_conta(c, uid)
        if u["papel"] == "admin":
            raise ValueError("o administrador recebe no destinatário de Configurações deste computador → E-mail")
        r = _garantir(c, uid)
        if not r["ligado"]:
            raise ValueError("ligue o envio por e-mail primeiro")
        c.execute("DELETE FROM tentativas WHERE chave = ? AND quando < ?", (chave, agora - 3600))
        if c.execute("SELECT COUNT(*) FROM tentativas WHERE chave = ?", (chave,)).fetchone()[0] >= CODIGOS_POR_HORA:
            raise MuitosCodigos(f"no máximo {CODIGOS_POR_HORA} códigos por hora — confira a caixa de entrada e o spam, "
                                "ou espere um pouco")
        c.execute("INSERT INTO tentativas (chave, quando) VALUES (?, ?)", (chave, agora))
        codigo = f"{secrets.randbelow(10**6):06d}"
        c.execute("UPDATE alertas_email_pref SET codigo_hash = ?, codigo_expira = ?, codigo_tentativas = 0 WHERE usuario_id = ?",
                  (_hash_codigo(uid, codigo), agora + CODIGO_MIN * 60, uid))
    return codigo, u["email"]


def esquecer_codigo(uid: str) -> None:
    """O código não pôde ser enviado: não fica valendo um código que ninguém recebeu."""
    with banco.transacao() as c:
        c.execute("UPDATE alertas_email_pref SET codigo_hash = NULL, codigo_expira = NULL WHERE usuario_id = ?", (uid,))


def confirmar(uid: str, codigo: str, ip: str = "") -> dict:
    codigo = "".join(ch for ch in (codigo or "") if ch in "0123456789")
    agora = _agora()
    erro = None
    with banco.transacao() as c:
        u = _email_da_conta(c, uid)
        r = _linha(c, uid)
        if r is None or not r["codigo_hash"] or (r["codigo_expira"] or 0) <= agora:
            raise ValueError("nenhum código valendo — peça um código novo")
        if r["codigo_tentativas"] >= CODIGO_TENTATIVAS:
            raise ValueError("muitas tentativas com este código — peça um código novo")
        if len(codigo) != 6 or not hmac.compare_digest(r["codigo_hash"], _hash_codigo(uid, codigo)):
            # a tentativa errada PRECISA ficar gravada: o erro sobe só depois do COMMIT (raise aqui dentro = ROLLBACK)
            c.execute("UPDATE alertas_email_pref SET codigo_tentativas = codigo_tentativas + 1 WHERE usuario_id = ?", (uid,))
            restam = CODIGO_TENTATIVAS - r["codigo_tentativas"] - 1
            erro = (f"código errado — {restam} tentativa(s) com este código" if restam > 0
                    else "código errado — peça um código novo")
        else:
            c.execute("UPDATE alertas_email_pref SET email_hash = ?, confirmado_em = ?, desde = ?, codigo_hash = NULL, "
                      "codigo_expira = NULL, codigo_tentativas = 0, falhas = 0, ultimo_erro = NULL, atualizado_em = ? "
                      "WHERE usuario_id = ?", (_hash_email(u["email"]), _iso(agora), _iso(agora), _iso(agora), uid))
            auditoria.registrar("alertas_email_confirmado", uid, ip=ip, con=c)
            resultado = _publico(_linha(c, uid), u, agora)
    if erro:
        raise ValueError(erro)
    return resultado


# ------------------------------------------------------------------ para o envio (analisegrafica/alertas_email.py)
def tipos_de(uid: str) -> list[str]:
    """Os tipos escolhidos (padrão: todos). Usado também para o administrador."""
    with banco.conexao() as c:
        r = _linha(c, uid)
    return list(CATEGORIAS) if r is None else _tipos(r["tipos"])


def clientes_para_envio(agora: float | None = None) -> list[dict]:
    """Clientes ATIVOS que ligaram, confirmaram o endereço da conta de agora e não passaram do limite do dia."""
    agora = _agora() if agora is None else agora
    dia = hoje(agora)
    out = []
    with banco.conexao() as c:
        for r in c.execute("SELECT p.*, u.email FROM alertas_email_pref p JOIN usuarios u ON u.id = p.usuario_id "
                           "WHERE u.papel = 'cliente' AND u.ativo = 1 AND p.ligado = 1 AND p.desde IS NOT NULL"):
            if not r["email_hash"] or not hmac.compare_digest(r["email_hash"], _hash_email(r["email"])):
                continue
            envios = r["n_envios"] if r["dia_envios"] == dia else 0
            if envios >= LIMITE_DIA or not _tipos(r["tipos"]):
                continue
            out.append({"uid": r["usuario_id"], "email": r["email"], "tipos": _tipos(r["tipos"]), "desde": r["desde"]})
    return out


def ha_clientes_ligados() -> bool:
    with banco.conexao() as c:
        return c.execute("SELECT 1 FROM alertas_email_pref p JOIN usuarios u ON u.id = p.usuario_id WHERE u.papel = 'cliente' "
                         "AND u.ativo = 1 AND p.ligado = 1 AND p.desde IS NOT NULL LIMIT 1").fetchone() is not None


def anotar_envio(uid: str, agora: float | None = None) -> None:
    dia = hoje(agora)
    with banco.transacao() as c:
        c.execute("UPDATE alertas_email_pref SET n_envios = CASE WHEN dia_envios = ? THEN n_envios + 1 ELSE 1 END, "
                  "dia_envios = ?, falhas = 0, ultimo_erro = NULL WHERE usuario_id = ?", (dia, dia, uid))


def anotar_recusa(uid: str, erro: str) -> bool:
    """O servidor de e-mail recusou o endereço desta pessoa. Na FALHAS_DESLIGA-ésima seguida, desliga (a tela mostra o
    motivo). Devolve True se desligou."""
    with banco.transacao() as c:
        c.execute("UPDATE alertas_email_pref SET falhas = falhas + 1, ultimo_erro = ? WHERE usuario_id = ?", (erro[:200], uid))
        r = _linha(c, uid)
        if r is not None and r["falhas"] >= FALHAS_DESLIGA:
            c.execute("UPDATE alertas_email_pref SET ligado = 0, desde = NULL WHERE usuario_id = ?", (uid,))
            auditoria.registrar("alertas_email_desligado", uid, detalhe="o servidor de e-mail recusou o endereço", con=c)
            return True
    return False


def exportar(c: sqlite3.Connection, uid: str) -> dict:
    """Para a exportação LGPD (recebe a conexão aberta de contas.meus_dados)."""
    r = _linha(c, uid)
    if r is None:
        return {"ligado": False}
    return {"ligado": bool(r["ligado"]), "tipos": [CATEGORIAS[t] for t in _tipos(r["tipos"])],
            "endereco_confirmado_em": r["confirmado_em"], "consentimento_desde": r["desde"],
            "envios_no_dia": {"dia": r["dia_envios"], "quantos": r["n_envios"]} if r["dia_envios"] else None,
            "ultimo_erro": r["ultimo_erro"],
            "observacao": "do endereço confirmado guardamos só um resumo (hash), não o endereço; o código de confirmação "
                          "também só como hash e vale 30 minutos"}
