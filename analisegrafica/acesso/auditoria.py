"""Registro de auditoria (ISO 27002 8.15 — registro de eventos; 8.16 — monitoramento).

- Só eventos de segurança e de administração; nunca senha, token ou e-mail no detalhe
  (LGPD: minimização). O usuário aparece pelo id aleatório da conta.
- Encadeado e ASSINADO (HMAC-SHA256, desde 17/11/2026): cada linha guarda a assinatura da anterior.
  A chave fica FORA do banco (`chave-auditoria.dpapi`, cifrada pelo DPAPI do Windows): quem copiar ou
  editar só o banco não consegue refazer a cadeia — alterar, apagar ou inserir uma linha aparece em
  `verificar_cadeia()`. Limite honesto: um programa rodando como o próprio usuário do Windows consegue
  pedir a chave ao DPAPI; para isso a âncora (`cabeca`) pode ser anotada fora do computador.
- Retenção: 180 dias (`purgar`), depois some — a cadeia continua verificável a partir da
  linha mais antiga que restou.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from . import banco, cofre

RETENCAO_DIAS = 180
GENESE = "0" * 64
FORMATO = "hmac-sha256-v1"
_chaves: dict[str, bytes] = {}

EVENTOS = {
    "primeiro_acesso": "conta de administrador criada no primeiro acesso",
    "login_ok": "entrou", "login_falha": "senha ou código errado", "login_bloqueado": "tentativa com a conta bloqueada",
    "conta_bloqueada": "conta bloqueada por tentativas erradas", "login_sem_conta": "tentativa com e-mail sem conta",
    "login_conta_inativa": "tentativa com conta desativada", "limite_ip": "muitas tentativas do mesmo endereço",
    "logout": "saiu", "senha_trocada": "trocou a senha", "aviso_aceito": "ciência do aviso de privacidade",
    "perfil_alterado": "alterou o próprio nome", "dados_exportados": "exportou os próprios dados (LGPD)",
    "conta_excluida": "excluiu a própria conta (LGPD)", "totp_ativado": "ativou o segundo fator",
    "totp_desativado": "desativou o segundo fator",
    "totp_trocado": "trocou o segundo fator (celular novo)", "totp_zerado": "segundo fator zerado (cadastra de novo)",
    "codigo_recuperacao_usado": "entrou com um código de recuperação", "codigos_recuperacao_novos": "gerou novos códigos de recuperação", "usuario_criado": "admin criou uma conta",
    "usuario_alterado": "admin alterou uma conta", "senha_redefinida": "admin redefiniu a senha de uma conta",
    "usuario_excluido": "admin excluiu uma conta", "sessoes_encerradas": "admin encerrou as sessões de uma conta",
    "acesso_negado": "tentou abrir área sem permissão", "config_alterada": "admin alterou a configuração local",
    "varredura_codigo": "admin rodou a varredura de segurança do código",
    "backup_feito": "cópia de segurança do banco de contas", "backup_restaurado": "banco de contas restaurado de uma cópia",
    "email_enviado": "relatório ou alertas enviados por e-mail (sem o endereço)", "email_falhou": "envio de e-mail falhou",
    # sessão 27: cada pessoa escolhe receber os próprios alertas por e-mail (consentimento, LGPD art. 8º)
    "alertas_email_ligado": "ligou o envio dos próprios alertas por e-mail",
    "alertas_email_desligado": "desligou o envio dos próprios alertas por e-mail",
    "alertas_email_confirmado": "confirmou o e-mail da conta com o código (alertas por e-mail)",
}


def _agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def arquivo_chave() -> Path:
    return banco.CAMINHO.parent / "chave-auditoria.dpapi"


def _chave() -> bytes:
    """32 bytes aleatórios, gravados cifrados pelo DPAPI ao lado do banco (fora dele)."""
    arq = arquivo_chave()
    if str(arq) not in _chaves:
        if arq.exists():
            _chaves[str(arq)] = cofre.abrir(arq.read_bytes())
        else:
            chave = secrets.token_bytes(32)
            arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = arq.with_name(arq.name + ".tmp")
            tmp.write_bytes(cofre.proteger(chave))
            tmp.replace(arq)
            _chaves[str(arq)] = chave
    return _chaves[str(arq)]


def _corpo(anterior: str, linha: dict) -> bytes:
    return json.dumps([anterior, linha["quando"], linha["evento"], linha["usuario_id"], linha["alvo_id"],
                       linha["ip"], linha["detalhe"]], ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _hash(anterior: str, linha: dict) -> str:
    return hmac.new(_chave(), _corpo(anterior, linha), hashlib.sha256).hexdigest()


def _hash_legado(anterior: str, linha: dict) -> str:
    """Formato até 17/11/2026 (SHA-256 sem chave): só para conferir e migrar."""
    return hashlib.sha256(_corpo(anterior, linha)).hexdigest()


def _conferir(linhas: list[dict], funcao) -> dict:
    anterior = linhas[0]["hash_anterior"] if linhas else GENESE
    for ln in linhas:
        if ln["hash_anterior"] != anterior or not hmac.compare_digest(funcao(anterior, ln), ln["hash"]):
            return {"integra": False, "linhas": len(linhas), "quebra_em": ln["id"], "cabeca": None}
        anterior = ln["hash"]
    return {"integra": True, "linhas": len(linhas), "quebra_em": None, "cabeca": anterior[:16] if linhas else None}


def garantir_formato(c) -> None:
    """Migra a cadeia antiga (sem chave) para a assinada — SÓ se a antiga estiver íntegra. Quebrada, fica
    como está e a verificação acusa (reassinar apagaria a evidência)."""
    f = c.execute("SELECT valor FROM meta WHERE chave = 'auditoria_formato'").fetchone()
    if f and f[0] == FORMATO:
        return
    linhas = [dict(r) for r in c.execute("SELECT * FROM auditoria ORDER BY id")]
    if linhas and _conferir(linhas, _hash_legado)["integra"]:
        anterior = linhas[0]["hash_anterior"]
        for ln in linhas:
            novo = _hash(anterior, ln)
            c.execute("UPDATE auditoria SET hash_anterior = ?, hash = ? WHERE id = ?", (anterior, novo, ln["id"]))
            anterior = novo
    c.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES ('auditoria_formato', ?)", (FORMATO,))


def registrar(evento: str, usuario_id: str | None = None, alvo_id: str | None = None, ip: str | None = None,
              detalhe: str = "", con=None) -> None:
    if evento not in EVENTOS:
        raise ValueError(f"evento de auditoria desconhecido: {evento}")
    linha = {"quando": _agora_iso(), "evento": evento, "usuario_id": usuario_id, "alvo_id": alvo_id,
             "ip": ip, "detalhe": detalhe[:300]}

    def gravar(c):
        garantir_formato(c)
        ult = c.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
        anterior = ult["hash"] if ult else GENESE
        c.execute("INSERT INTO auditoria (quando, evento, usuario_id, alvo_id, ip, detalhe, hash_anterior, hash) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  (linha["quando"], evento, usuario_id, alvo_id, ip, linha["detalhe"], anterior, _hash(anterior, linha)))

    if con is not None:
        gravar(con)
    else:
        with banco.transacao() as c:
            gravar(c)


def listar(limite: int = 200, usuario_id: str | None = None, evento: str | None = None) -> list[dict]:
    sql, args = "SELECT id, quando, evento, usuario_id, alvo_id, ip, detalhe FROM auditoria WHERE 1=1", []
    if usuario_id:
        sql += " AND (usuario_id = ? OR alvo_id = ?)"
        args += [usuario_id, usuario_id]
    if evento:
        sql += " AND evento = ?"
        args.append(evento)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(max(1, min(int(limite), 2000)))
    with banco.conexao() as c:
        return [dict(r) | {"descricao": EVENTOS.get(r["evento"], "")} for r in c.execute(sql, args)]


def verificar_cadeia() -> dict:
    """`cabeca` = início da última assinatura: anotada fora do computador, prova depois que nada antes dela
    foi reescrito (nem por quem tem a chave)."""
    with banco.transacao() as c:
        garantir_formato(c)
        linhas = [dict(r) for r in c.execute("SELECT * FROM auditoria ORDER BY id")]
    return _conferir(linhas, _hash) | {"formato": FORMATO}


def purgar(dias: int = RETENCAO_DIAS) -> int:
    limite = datetime.fromtimestamp(time.time() - dias * 86400, timezone.utc).isoformat(timespec="seconds")
    with banco.transacao() as c:
        return c.execute("DELETE FROM auditoria WHERE quando < ?", (limite,)).rowcount
