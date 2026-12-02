"""Envio dos relatórios por e-mail (sessão 20).

Pedido do usuário: "os relatórios diários eu gostaria que fossem enviados por email".

- O app envia pela CONTA DE E-MAIL DO PRÓPRIO USUÁRIO (SMTP), para ele mesmo (ou para o endereço que ele escolher).
  Servidor, porta, usuário, SENHA DE APP e destinatário ficam SÓ no `.env` deste computador (fora do git e do OneDrive),
  gravados por ele na tela "Configuração deste computador"; a API nunca devolve esses valores.
- Sempre com criptografia: porta 465 = SSL direto; as outras = STARTTLS obrigatório, com o certificado conferido
  (`ssl.create_default_context`). Se o servidor não oferecer STARTTLS, o app NÃO envia.
- Sem dependência nova: `smtplib` e `email` da biblioteca padrão. O corpo é o relatório em texto (Markdown) e vai
  também como anexo `.md`.
- Mensagens de erro nunca levam a senha nem o endereço.
"""
from __future__ import annotations

import ipaddress
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from . import ambiente
from .acesso import cofre

CHAVES = ("SMTP_SERVIDOR", "SMTP_PORTA", "SMTP_USUARIO", "SMTP_SENHA", "EMAIL_PARA", "EMAIL_ALERTAS", "EMAIL_CLIENTES")
SERVIDOR_PADRAO, PORTA_PADRAO = "smtp.gmail.com", 587
TEMPO_S = 30
MAX_TEXTO = 2_000_000
RODAPE = ("\n\n---\nEnviado pelo Análise Gráfica deste computador. Descreve condições e o que aconteceu no passado; não é "
          "recomendação de compra ou venda.\n")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}$")
_SERVIDOR = re.compile(r"^(?=.{4,253}$)[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})+$")
_SENHA_GOOGLE = re.compile(r"^[a-z]{4}( [a-z]{4}){3}$")   # o Google mostra a senha de app em 4 grupos de 4 letras


class ErroEmail(RuntimeError):
    """Falha ao enviar — a mensagem pode ir para a tela (não leva senha nem endereço)."""


class ErroDestinatario(ErroEmail):
    """Sessão 27: o servidor recusou SÓ o destinatário (o resto do envio funciona — os outros continuam recebendo)."""


def configuracao() -> dict | None:
    """Os dados de envio do `.env` (None se faltar usuário ou senha)."""
    usuario = (ambiente.ler("SMTP_USUARIO") or "").strip()
    try:   # sessão 22: a senha de app fica cifrada pelo DPAPI do Windows (aceita o texto puro antigo)
        senha = cofre.abrir_texto(ambiente.ler("SMTP_SENHA")) or ""
    except Exception:  # noqa: BLE001 — outra conta do Windows/outro computador: não decifra → como não configurado
        senha = ""
    if not usuario or not senha:
        return None
    try:
        porta = int(ambiente.ler("SMTP_PORTA") or PORTA_PADRAO)
    except ValueError:
        porta = PORTA_PADRAO
    return {"servidor": (ambiente.ler("SMTP_SERVIDOR") or SERVIDOR_PADRAO).strip(), "porta": porta,
            "usuario": usuario, "senha": senha, "para": (ambiente.ler("EMAIL_PARA") or usuario).strip()}


def estado() -> dict:
    """Para a tela: configurado ou não, servidor e porta (não são dados pessoais). Nunca usuário, senha ou destino."""
    c = configuracao()
    return {"configurado": c is not None, "servidor": c["servidor"] if c else SERVIDOR_PADRAO,
            "porta": c["porta"] if c else PORTA_PADRAO, "para_outro": bool(c and c["para"] != c["usuario"]),
            # sessão 26: os alertas do administrador também vão por e-mail (analisegrafica/alertas_email.py)
            "alertas": (ambiente.ler("EMAIL_ALERTAS") or "").strip() == "1",
            # sessão 27: os clientes podem receber os alertas DELES, cada um no e-mail da própria conta (se escolherem)
            "clientes": (ambiente.ler("EMAIL_CLIENTES") or "").strip() == "1"}


def validar(dados: dict) -> dict[str, str | None]:
    """Campos da tela → valores do `.env` (só os que vieram). ValueError com a explicação se algo não serve."""
    out: dict[str, str | None] = {}
    muda_destino = any(dados.get(k) is not None for k in ("smtp_servidor", "smtp_porta", "smtp_usuario", "email_para"))
    if muda_destino and dados.get("smtp_senha") is None and configuracao() is not None:
        # revisão ECC (sessão 22): sem isto, quem tivesse a sessão do admin apontava o servidor para um seu e recebia a
        # senha de app (que abre a caixa de e-mail inteira), ou desviava os relatórios — quem sabe a senha é o dono
        raise ValueError("para mudar servidor, porta, conta ou destinatário, digite a senha de app de novo junto")
    if dados.get("smtp_servidor") is not None:
        v = dados["smtp_servidor"].strip().lower()
        eh_ip = True
        try:
            ipaddress.ip_address(v)
        except ValueError:
            eh_ip = False
        if v and (eh_ip or not _SERVIDOR.match(v) or not re.search(r"\.[a-z]{2,24}$", v)):
            raise ValueError("servidor de e-mail inválido: use o nome do servidor (ex.: smtp.gmail.com), não um IP")
        out["SMTP_SERVIDOR"] = v or None
    if dados.get("smtp_porta") is not None:
        p = int(dados["smtp_porta"])
        if not 1 <= p <= 65535:
            raise ValueError("porta de 1 a 65535 (Gmail: 587)")
        out["SMTP_PORTA"] = str(p)
    for campo, chave in (("smtp_usuario", "SMTP_USUARIO"), ("email_para", "EMAIL_PARA")):
        if dados.get(campo) is not None:
            v = dados[campo].strip()
            if v and not _EMAIL.match(v):
                raise ValueError("e-mail inválido" + (" (conta que envia)" if campo == "smtp_usuario" else " (destinatário)"))
            out[chave] = v or None
    if dados.get("email_alertas") is not None:      # sessão 26: liga/desliga os alertas por e-mail (não é destino)
        out["EMAIL_ALERTAS"] = "1" if dados["email_alertas"] else None
    if dados.get("email_clientes") is not None:     # sessão 27: libera o envio aos clientes que escolherem receber
        out["EMAIL_CLIENTES"] = "1" if dados["email_clientes"] else None
    if dados.get("smtp_senha") is not None:
        v = dados["smtp_senha"].strip()
        if _SENHA_GOOGLE.match(v):
            v = v.replace(" ", "")
        if v and (len(v) > 100 or not v.isprintable()):
            raise ValueError("senha de app com formato inesperado")
        out["SMTP_SENHA"] = cofre.proteger_texto(v) if v else None
    return out


def montar(assunto: str, texto: str, anexos: list[tuple[str, str]], c: dict) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = re.sub(r"[\r\n]+", " ", assunto)[:200]
    msg["From"] = c["usuario"]
    msg["To"] = c["para"]
    msg["Auto-Submitted"] = "auto-generated"     # RFC 3834: mensagem automática (respostas de férias não voltam)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="analise-grafica.invalid")
    msg.set_content((texto[:MAX_TEXTO] + RODAPE), charset="utf-8")
    for nome, conteudo in anexos:
        nome = re.sub(r"[^\w.\-]", "_", nome)[:80] or "relatorio.md"
        msg.add_attachment(conteudo[:MAX_TEXTO].encode("utf-8"), maintype="text", subtype="markdown", filename=nome)
    return msg


def enviar(assunto: str, texto: str, anexos: list[tuple[str, str]] | None = None, para: str | None = None) -> None:
    """Envia pela conta configurada. `para` = outro destinatário (sessão 27: o e-mail da conta de um cliente); sem ele, vai
    para o destinatário configurado. Levanta ErroEmail com uma explicação para a tela."""
    c = configuracao()
    if c is None:
        raise ErroEmail("e-mail não configurado: em Configurações deste computador, informe a conta e a senha de app")
    if para is not None:
        if not _EMAIL.match(para.strip()):
            raise ErroDestinatario("endereço de destino inválido")
        c = {**c, "para": para.strip()}
    msg = montar(assunto, texto, list(anexos or []), c)
    contexto = ssl.create_default_context()
    try:
        if c["porta"] == 465:
            with smtplib.SMTP_SSL(c["servidor"], 465, timeout=TEMPO_S, context=contexto) as s:
                s.login(c["usuario"], c["senha"])
                s.send_message(msg)
        else:
            with smtplib.SMTP(c["servidor"], c["porta"], timeout=TEMPO_S) as s:
                s.ehlo()
                s.starttls(context=contexto)       # sem STARTTLS → SMTPNotSupportedError: não envia em texto aberto
                s.ehlo()
                s.login(c["usuario"], c["senha"])
                s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ErroEmail("o servidor recusou a conta ou a senha — no Gmail, use uma SENHA DE APP (não a senha da conta), "
                        "com a verificação em duas etapas ligada") from None
    except smtplib.SMTPRecipientsRefused:
        raise ErroDestinatario("o servidor de e-mail recusou o endereço de destino") from None
    except smtplib.SMTPNotSupportedError:
        raise ErroEmail("o servidor não ofereceu conexão protegida (STARTTLS) nessa porta — o app não envia sem "
                        "criptografia; use a porta 587 (STARTTLS) ou 465 (SSL)") from None
    except ssl.SSLError:
        raise ErroEmail("o certificado do servidor de e-mail não pôde ser conferido — envio cancelado") from None
    except (smtplib.SMTPException, OSError) as e:
        raise ErroEmail(f"não foi possível enviar agora ({type(e).__name__}) — confira servidor, porta e a internet") from None
