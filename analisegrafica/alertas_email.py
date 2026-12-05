"""Alertas por e-mail (sessões 26 e 27).

Pedidos do usuário: "Faça o que precisa para irem por e-mail" (sessão 26) — os alertas da carteira (média móvel, região de
liquidez, suporte e resistência) e os avisos dos rastreadores salvos — e "o cliente escolhe se quer ou não receber e o que
receber, como exemplo valor de um ativo chegou x" (sessão 27: preço-alvo e a escolha de cada pessoa).

Quem recebe o quê — cada pessoa é um destinatário, com os SEUS avisos e os tipos que ela escolheu
(`acesso/preferencias_email.py`: preço-alvo, médias, regiões, suporte/resistência, rastreadores):
- ADMINISTRADOR: com `EMAIL_ALERTAS=1` (Configurações deste computador → E-mail), no destinatário configurado lá.
- CLIENTE: só se o administrador liberou (`EMAIL_CLIENTES=1`, mesma tela) E o próprio cliente ligou e CONFIRMOU o e-mail
  da conta com o código. Vai para o e-mail da conta DELE (nunca para o do administrador: seria mostrar a carteira de outra
  pessoa), só avisos de depois do consentimento e no máximo `preferencias_email.LIMITE_DIA` e-mails por dia; somando
  todos os clientes, no máximo LIMITE_DIA_CLIENTES por dia (o Gmail limita os envios de uma conta pessoal).
- UM e-mail por pessoa por rodada com todos os avisos novos (não um por aviso), e só os das últimas JANELA_H horas: ligar
  a opção não despeja de uma vez 90 dias de avisos antigos.
- Cada aviso vai UMA vez. A linha é reservada (`email_em = 'enviando:<instante>:<token>'`) numa transação
  BEGIN IMMEDIATE antes de enviar — o app aberto e a tarefa do Windows rodando juntos não mandam o mesmo aviso duas
  vezes. Enviou → `email_em` = data do envio. Falhou → o aviso volta para a fila e a próxima tentativa espera
  ESPERA_FALHA_MIN (senha errada não vira uma tentativa a cada 5 minutos). Reserva de um processo que morreu no meio
  vence em RESERVA_VENCE_S e volta para a fila.
- O servidor recusou SÓ o endereço de um cliente → os outros continuam; depois de algumas recusas seguidas o envio
  daquela pessoa desliga (`preferencias_email.anotar_recusa`) e a tela mostra o motivo.
- Auditoria e log só com "alertas: N" — nunca endereço, senha ou o conteúdo.
"""
from __future__ import annotations

import logging
import math
import secrets
import time
from datetime import datetime, timezone

from . import ambiente, config, email_envio
from .ativos import casas_preco
from .acesso import auditoria, banco
from .acesso import preferencias_email as pe

log = logging.getLogger(__name__)
CHAVE = "EMAIL_ALERTAS"
CHAVE_CLIENTES = "EMAIL_CLIENTES"
LIMITE_DIA_CLIENTES = 300          # e-mails de alerta a clientes por dia, somando todos (Gmail pessoal: ~500/dia no total)
META_CLIENTES_DIA = "alertas_email_clientes_dia"
JANELA_H = 24
ESPERA_FALHA_MIN = 30
RESERVA_VENCE_S = 15 * 60
MAX_ITENS = 200                    # por tabela e por e-mail; o resto vai na rodada seguinte
# tabela -> unidade do `ts` (os alertas gravam em MILISSEGUNDOS, os rastreadores em SEGUNDOS — sessões 16 e 23)
TABELAS = {"alertas_disparos": 1000, "rastreador_avisos": 1}
META_FALHA = "alertas_email_falhou_em"

# as mesmas frases da tela (web/src/funcionalidades/alertas/AlertasMedia.tsx e rastreador/Salvos.tsx)
_FRASE = {
    "tocou_de_cima": "chegou à {m} vindo de cima", "tocou_de_baixo": "chegou à {m} vindo de baixo",
    "cruzou_para_cima": "cruzou a {m} para cima", "cruzou_para_baixo": "cruzou a {m} para baixo",
    "perto_de_cima": "chegou perto da {m}, por cima", "perto_de_baixo": "chegou perto da {m}, por baixo",
    "entrou_de_cima": "chegou à {m} vindo de cima", "entrou_de_baixo": "chegou à {m} vindo de baixo",
    "atravessou_para_cima": "atravessou a {m} para cima", "atravessou_para_baixo": "atravessou a {m} para baixo",
}
_FRASE_SR = {
    "tocou_de_cima": "chegou ao suporte vindo de cima", "cruzou_para_baixo": "rompeu o suporte para baixo",
    "perto_de_cima": "chegou perto do suporte, por cima", "tocou_de_baixo": "chegou à resistência vindo de baixo",
    "cruzou_para_cima": "rompeu a resistência para cima", "perto_de_baixo": "chegou perto da resistência, por baixo",
}
_JANELA = {3: "3 meses", 6: "6 meses", 12: "1 ano"}


def ligado() -> bool:
    """Os alertas do ADMINISTRADOR: a opção está ligada E há conta de e-mail configurada."""
    return (ambiente.ler(CHAVE) or "").strip() == "1" and email_envio.configuracao() is not None


def clientes_liberados() -> bool:
    """O administrador liberou o envio aos clientes (cada um ainda precisa ligar e confirmar) E há conta configurada."""
    return (ambiente.ler(CHAVE_CLIENTES) or "").strip() == "1" and email_envio.configuracao() is not None


def algum_destino() -> bool:
    """Há alguém para receber? (a tarefa do Windows só confere os alertas se houver)"""
    return ligado() or (clientes_liberados() and pe.ha_clientes_ligados())


def estado(uid: str) -> dict:
    """Para a tela "Receber por e-mail" de quem está logado. Nunca devolve endereço de ninguém."""
    p = pe.ver(uid)
    if p["admin"]:   # liga/desliga e o destinatário do administrador ficam em Configurações deste computador
        return p | {"ligado": ligado(), "confirmado": True, "liberado": email_envio.configuracao() is not None}
    return p | {"liberado": clientes_liberados()}


def enviar_codigo(uid: str) -> dict:
    """Manda o código de confirmação para o e-mail da conta (confirmação dupla). Erro do servidor vira mensagem genérica:
    o cliente não precisa saber da conta nem da senha de app do administrador."""
    if not clientes_liberados():
        raise ValueError("o envio de alertas por e-mail está desligado pelo administrador")
    codigo, para = pe.novo_codigo(uid)
    texto = (f"Seu código para receber os alertas do Análise Gráfica por e-mail: {codigo}\n\n"
             f"Digite o código em Alertas → Receber por e-mail. Ele vale {pe.CODIGO_MIN} minutos.\n\n"
             "Se não foi você que pediu, ignore esta mensagem: sem o código, nenhum alerta é enviado.")
    try:
        email_envio.enviar("app — código para receber os alertas por e-mail", texto, para=para)
    except email_envio.ErroEmail:
        pe.esquecer_codigo(uid)
        auditoria.registrar("email_falhou", uid, detalhe="código de confirmação dos alertas")
        raise email_envio.ErroEmail("não foi possível mandar o código agora — tente mais tarde ou avise o administrador") from None
    except Exception:
        pe.esquecer_codigo(uid)
        raise
    auditoria.registrar("email_enviado", uid, detalhe="código de confirmação dos alertas")
    return estado(uid)


# ---------------------------------------------------------------- texto (puro)
def preco(v: float | None, ticker: str = "") -> str:
    """Como na tela: 2 casas (6 abaixo de 1, para cripto barata); câmbio com 4 (sessão 30); vírgula decimal."""
    if v is None:
        return "—"
    casas = casas_preco(ticker, v)
    return f"{v:,.{casas}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def _nome_media(periodo: int, tipo: str) -> str:
    janela = "1 ano" if periodo == 12 else f"{periodo}m"
    if tipo == "regiao":
        return f"região de liquidez ({janela})"
    if tipo == "sr":
        return f"suporte/resistência ({janela})"
    return f"{'MM' if tipo == 'simples' else 'MME'}{periodo}"


def _moeda(a: dict) -> str:
    m = config.moeda(a.get("ticker") or "")
    return m if m else "pts"


def frase_alerta(a: dict) -> str:
    como, periodo, tipo = a["como"], int(a["periodo"]), a["tipo"]
    if tipo == "medo":    # sessão 36: medo × ganância (media = o índice; periodo = 25/76; dia = o fechamento em que entrou)
        lado = "MEDO EXTREMO" if como == "entrou_medo_extremo" else "GANÂNCIA EXTREMA"
        dia = "/".join(reversed(str(a.get("dia", "")).split("-")))
        # truncado, como na tela: 24,6 é medo extremo (< 25) e sai "24", nunca "25"
        return (f"{a['ticker']} entrou em {lado} no medo × ganância ({math.floor(float(a['media']))} de 100 no fechamento de {dia};"
                f" preço {_moeda(a)} {preco(a['preco'], a['ticker'])})")
    if tipo == "preco":   # sessão 27: preço-alvo (media = o alvo)
        verbo = "subiu até" if como == "subiu_ate" else "caiu até"
        return f"{a['ticker']} {verbo} o seu preço-alvo de {_moeda(a)} {preco(a['media'], a['ticker'])} (preço {_moeda(a)} {preco(a['preco'], a['ticker'])})"
    if tipo == "sr":
        frase = _FRASE_SR.get(como) or _FRASE.get(como, como).format(m="nível")
        return (f"{a['ticker']} {frase} (pivôs de {_JANELA.get(periodo, f'{periodo} meses')}; nível {_moeda(a)} {preco(a['media'], a['ticker'])};"
                f" preço {_moeda(a)} {preco(a['preco'], a['ticker'])})")
    frase = _FRASE.get(como, como).format(m=_nome_media(periodo, tipo))
    if tipo == "regiao" and a.get("faixa_de") is not None:
        return (f"{a['ticker']} {frase} (região {_moeda(a)} {preco(a['faixa_de'], a['ticker'])} – {preco(a['faixa_ate'], a['ticker'])};"
                f" preço {_moeda(a)} {preco(a['preco'], a['ticker'])})")
    return f"{a['ticker']} {frase} (média {_moeda(a)} {preco(a['media'], a['ticker'])}; preço {_moeda(a)} {preco(a['preco'], a['ticker'])})"


def frase_rastreador(a: dict) -> str:
    extra = f"; preço {_moeda(a)} {preco(a['preco'], a['ticker'])}" if a.get("preco") is not None else ""
    return f"{a['ticker']} começou a passar em “{a['nome']}” (barra {a['barra']}{extra})"


def montar(alertas: list[dict], rastreadores: list[dict], cliente: bool = False) -> tuple[str, str]:
    """(assunto, corpo). Agrupa os alertas por carteira; o rodapé "não é recomendação" vem do email_envio."""
    n = len(alertas) + len(rastreadores)
    tickers = list(dict.fromkeys([a["ticker"] for a in alertas] + [a["ticker"] for a in rastreadores]))
    assunto = f"app — {n} alerta{'s' if n != 1 else ''}: {', '.join(tickers[:6])}{'…' if len(tickers) > 6 else ''}"
    linhas = [f"Análise Gráfica — {n} alerta{'s' if n != 1 else ''} novo{'s' if n != 1 else ''}", ""]
    por_carteira: dict[str, list[dict]] = {}
    for a in alertas:
        por_carteira.setdefault(a.get("carteira") or "(carteira apagada)", []).append(a)
    for carteira, itens in por_carteira.items():
        linhas.append(f"Carteira “{carteira}”:")
        linhas += [f"- {frase_alerta(a)} — pregão de {a['dia']}" for a in itens]
        linhas.append("")
    if rastreadores:
        linhas.append("Rastreadores salvos:")
        linhas += [f"- {frase_rastreador(a)}" for a in rastreadores]
        linhas.append("")
    linhas.append("O aviso descreve onde o preço chegou; não diz o que fazer.")
    if cliente:
        linhas += ["Você recebe este e-mail porque ligou “Receber os meus alertas por e-mail” no Análise Gráfica.",
                   "Para parar ou escolher o que receber: Alertas → Receber por e-mail."]
    else:
        linhas += ["Para escolher o que receber: Alertas → Receber por e-mail. Para não receber mais: Configurações deste "
                   "computador → E-mail → desmarque “Enviar também os meus alertas”."]
    return assunto, "\n".join(linhas)


# ---------------------------------------------------------------- fila (banco)
def _reservar(agora: float, uid: str, categorias: list[str], desde: float | None = None,
              ) -> tuple[str, list[dict], list[dict]]:
    """Reserva (numa transação exclusiva) os avisos novos de UMA pessoa, só dos tipos que ela escolheu e só de depois de
    `desde` (o consentimento, para clientes), e devolve as linhas reservadas."""
    token = f"enviando:{int(agora)}:{secrets.token_hex(6)}"
    vencida = f"enviando:{int(agora - RESERVA_VENCE_S)}"     # mesmo número de dígitos até o ano 2286: compara como texto
    tipos = [t for t, cat in pe.TIPO_CATEGORIA.items() if cat in categorias]
    with banco.transacao() as c:
        for t, escala in TABELAS.items():
            c.execute(f"UPDATE {t} SET email_em = NULL WHERE email_em LIKE 'enviando:%' AND email_em < ?",  # noqa: S608
                      (vencida,))
            if t == "alertas_disparos" and not tipos or t == "rastreador_avisos" and "rastreador" not in categorias:
                continue
            limite = int(max(agora - JANELA_H * 3600, desde or 0) * escala)
            filtro, args = "", ()
            if t == "alertas_disparos":
                filtro, args = f" AND x.tipo IN ({','.join('?' * len(tipos))})", tuple(tipos)
            ids = [r[0] for r in c.execute(
                f"SELECT x.id FROM {t} x WHERE x.usuario_id = ? AND x.email_em IS NULL AND x.ts >= ?{filtro} "  # noqa: S608
                "ORDER BY x.id LIMIT ?", (uid, limite, *args, MAX_ITENS))]
            if ids:
                marcas = ",".join("?" * len(ids))
                c.execute(f"UPDATE {t} SET email_em = ? WHERE id IN ({marcas})", (token, *ids))  # noqa: S608
        alertas = [dict(r) for r in c.execute(
            "SELECT d.*, k.nome AS carteira FROM alertas_disparos d LEFT JOIN carteiras k ON k.id = d.carteira_id "
            "WHERE d.email_em = ? ORDER BY k.nome, d.ticker, d.id", (token,))]
        rastreadores = [dict(r) for r in c.execute(
            "SELECT * FROM rastreador_avisos WHERE email_em = ? ORDER BY nome, ticker, id", (token,))]
    return token, alertas, rastreadores


def _concluir(token: str, valor: str | None) -> None:
    with banco.transacao() as c:
        for t in TABELAS:
            c.execute(f"UPDATE {t} SET email_em = ? WHERE email_em = ?", (valor, token))  # noqa: S608


def _falhou_ha_pouco(agora: float) -> bool:
    with banco.conexao() as c:
        r = c.execute("SELECT valor FROM meta WHERE chave = ?", (META_FALHA,)).fetchone()
    try:
        return r is not None and agora - float(r["valor"]) < ESPERA_FALHA_MIN * 60
    except ValueError:
        return False


def _anotar_falha(agora: float | None) -> None:
    with banco.transacao() as c:
        if agora is None:
            c.execute("DELETE FROM meta WHERE chave = ?", (META_FALHA,))
        else:
            c.execute("INSERT INTO meta (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                      (META_FALHA, str(agora)))


def _cota_clientes(agora: float, somar: bool = False) -> int:
    """Quantos e-mails a clientes ainda cabem hoje (somando todos). `somar` = conta mais um."""
    dia = pe.hoje(agora)
    with banco.transacao() as c:
        r = c.execute("SELECT valor FROM meta WHERE chave = ?", (META_CLIENTES_DIA,)).fetchone()
        d, _, n = (r["valor"] if r else "").partition(":")
        feitos = int(n) if d == dia and n.isdigit() else 0
        if somar:
            feitos += 1
            c.execute("INSERT INTO meta (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                      (META_CLIENTES_DIA, f"{dia}:{feitos}"))
    return LIMITE_DIA_CLIENTES - feitos


def _admins() -> list[str]:
    with banco.conexao() as c:
        return [r["id"] for r in c.execute("SELECT id FROM usuarios WHERE papel = 'admin' AND ativo = 1 ORDER BY criado_em")]


def _destinos(agora: float) -> list[dict]:
    """Quem recebe nesta rodada: os administradores (no destinatário configurado) e os clientes que ligaram e confirmaram."""
    out = []
    if ligado():
        out += [{"uid": u, "para": None, "tipos": pe.tipos_de(u), "desde": None, "cliente": False} for u in _admins()]
    if clientes_liberados():
        out += [{"uid": d["uid"], "para": d["email"], "tipos": d["tipos"], "cliente": True,
                 "desde": datetime.fromisoformat(d["desde"]).timestamp()} for d in pe.clientes_para_envio(agora)]
    return out


def enviar_pendentes(agora: float | None = None) -> dict:
    """Uma rodada: um e-mail por pessoa com os avisos novos dela. Seguro para chamar de dois processos ao mesmo tempo."""
    agora = time.time() if agora is None else agora
    destinos = _destinos(agora)
    if not destinos:
        return {"enviados": 0, "motivo": "desligado"}
    if _falhou_ha_pouco(agora):
        return {"enviados": 0, "motivo": f"o último envio falhou; nova tentativa em até {ESPERA_FALHA_MIN} min"}
    enviados = 0
    for d in destinos:
        if d["cliente"] and _cota_clientes(agora) <= 0:
            log.warning("alertas por e-mail: limite diário de envios a clientes atingido (%d)", LIMITE_DIA_CLIENTES)
            break
        token, alertas, rastreadores = _reservar(agora, d["uid"], d["tipos"], d["desde"])
        n = len(alertas) + len(rastreadores)
        if not n:
            continue
        quem = d["uid"] if d["cliente"] else None
        assunto, corpo = montar(alertas, rastreadores, cliente=d["cliente"])
        try:
            email_envio.enviar(assunto, corpo, para=d["para"])
        except email_envio.ErroDestinatario as e:
            _concluir(token, None)          # só este endereço: os outros continuam
            if d["cliente"]:
                pe.anotar_recusa(d["uid"], str(e))
            auditoria.registrar("email_falhou", quem, detalhe=f"alertas: {n} — {str(e)[:150]}")
            continue
        except email_envio.ErroEmail as e:
            _concluir(token, None)          # volta para a fila
            _anotar_falha(agora)
            auditoria.registrar("email_falhou", quem, detalhe=f"alertas: {n} — {str(e)[:150]}")
            log.warning("alertas por e-mail: envio falhou (%d na fila)", n)
            return {"enviados": enviados, "motivo": str(e)}
        except Exception:
            _concluir(token, None)          # erro inesperado: nada fica preso como "enviando"
            raise
        _concluir(token, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        enviados += n
        if d["cliente"]:
            pe.anotar_envio(d["uid"], agora)
            _cota_clientes(agora, somar=True)
        auditoria.registrar("email_enviado", quem, detalhe=f"alertas: {n}")
    if not enviados:
        return {"enviados": 0, "motivo": "nada novo"}
    _anotar_falha(None)
    return {"enviados": enviados}
