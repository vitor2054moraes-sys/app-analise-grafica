"""Alertas dos ativos da carteira — regras e avisos disparados.

- Sessão 16, média móvel: "alertas quando chega a determinadas médias, como 200, 56, 21". `tipo` = 'simples' ou
  'exponencial'; `periodo` = dias da média.
- Sessão 17, região de liquidez: "faça a 1" (regiões pelo volume negociado em cada faixa de preço). `tipo` = 'regiao';
  `periodo` = janela do perfil em MESES (3, 6 ou 12). O aviso guarda a faixa tocada (`faixa_de`/`faixa_ate`).
- Sessão 25, suporte e resistência: "no alerta, pontos de suporte e resistência". `tipo` = 'sr'; `periodo` = janela dos
  pivôs em MESES (3, 6 ou 12). O aviso guarda o nível tocado em `media` (o papel sai do `como`: veio de cima = suporte).
- Sessão 27, preço-alvo: "como exemplo, valor de um ativo chegou x". `tipo` = 'preco'; `valor` = o alvo em US$;
  `direcao` = 'sobe' (avisar quando subir até o alvo) ou 'cai'; `periodo` = NÚMERO do alvo (1, 2, 3… por pessoa e
  ativo; a tabela exige um número único por carteira, ativo e tipo). Avisa UMA vez e se desliga (`disparado_em`); ligar
  de novo dá um número novo (um aviso por número e dia). Só conta o que o preço fez DEPOIS de o alerta ser ligado
  (`obs_*` = a faixa do pregão vista na conferência anterior; ver `analise/alertas_media.alvo_atingido`).
  REPETIR ("repetir quando o ativo chegar x mais que uma vez"): com `repetir` = 1 o alerta continua ligado e avisa TODA
  vez que o preço chegar ao alvo — depois de cada aviso fica desarmado (`armado` = 0) até o preço voltar para o OUTRO
  lado do alvo (`alvo_rearmado`), e no máximo um aviso por pregão (`disparado_dia`; o número do alvo fica o mesmo, e o
  aviso é único por número e dia). Assim o preço oscilando em cima do alvo não vira um aviso a cada 5 minutos.
  (A tabela continua `alertas_media` por compatibilidade com os bancos da sessão 16.)
- Sessão 36, medo × ganância: "adicione um alerta para essa escala no medo extremo ou ganância extrema". `tipo` = 'medo';
  `periodo` = 1 (uma regra por ativo, ou '*', por carteira); `direcao` = quais extremos: 'ambos', 'medo' (só medo
  extremo) ou 'ganancia' (só ganância extrema). Avisa quando o índice diário ENTRA no extremo (no dia anterior não
  estava); ficar lá por semanas é UM aviso, sair e voltar é outro. O aviso guarda o lado em `periodo` (25 = medo
  extremo, 76 = ganância extrema — as bordas da faixa), o índice em `media` e o fechamento em `preco`.

Cada regra é de UMA carteira, vale para um ativo dela ou para todos ('*') e tem uma margem (0 = só ao tocar).
O aviso descreve uma CONDIÇÃO ("chegou à MM200 vindo de cima"); não é recomendação de compra ou venda.

Dado pessoal (LGPD): entra na exportação, sai com a carteira (regras) e com a conta (tudo); avisos ficam RETER_DIAS.
TODA operação confere o dono: a regra de outra pessoa responde "não encontrada".
"""
from __future__ import annotations

import math
import secrets
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone

from . import banco
from .carteira import CarteiraNaoEncontrada

TIPOS = ("simples", "exponencial", "regiao", "sr", "preco", "medo")
LADOS_MEDO = ("ambos", "medo", "ganancia")   # medo × ganância: quais extremos avisam
DIRECOES = ("sobe", "cai")   # preço-alvo: avisar quando SUBIR até o alvo ou quando CAIR até ele
VALOR_MAX = 10_000_000.0     # na moeda do ativo (US$, ou R$ na B3) — teto do preço-alvo (só contra erro de digitação)
EM_MESES = ("regiao", "sr")   # nesses, `periodo` é a janela em meses (não os dias de uma média)
PERIODO_MIN, PERIODO_MAX = 2, 400
JANELAS_REGIAO = (3, 6, 12)  # meses — as mesmas de analise/regioes_liquidez.JANELAS (o teste confere)
MARGEM_MAX = 5.0            # % — "avisar quando estiver a até X% da média"
MAX_REGRAS = 60             # por usuário
MAX_PERIODOS_POR_PEDIDO = 6
RETER_DIAS = 90
COMO = ("tocou_de_cima", "tocou_de_baixo", "cruzou_para_cima", "cruzou_para_baixo", "perto_de_cima", "perto_de_baixo",
        "entrou_de_cima", "entrou_de_baixo", "atravessou_para_cima", "atravessou_para_baixo",
        "subiu_ate", "caiu_ate",   # sessão 27: preço-alvo
        "entrou_medo_extremo", "entrou_ganancia_extrema")   # sessão 36: medo × ganância


class AlertaNaoEncontrado(LookupError):
    pass


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dona(c: sqlite3.Connection, uid: str, cid: str) -> None:
    if not c.execute("SELECT 1 FROM carteiras WHERE id = ? AND usuario_id = ?", (cid, uid)).fetchone():
        raise CarteiraNaoEncontrada("carteira não encontrada")


def _regra(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "carteira_id": r["carteira_id"], "ticker": None if r["ticker"] == "*" else r["ticker"],
            "periodo": r["periodo"], "tipo": r["tipo"], "margem": r["margem"], "ligado": bool(r["ligado"]),
            "criado_em": r["criado_em"], "valor": r["valor"], "direcao": r["direcao"], "disparado_em": r["disparado_em"],
            "repetir": bool(r["repetir"]), "armado": bool(r["armado"])}


def validar(periodos, tipo: str, margem) -> tuple[list[int], str, float]:
    if tipo not in TIPOS:
        raise ValueError("tipo do alerta: 'simples', 'exponencial' (médias), 'regiao' (região de liquidez), 'sr' "
                         "(suporte e resistência) ou 'preco' (preço-alvo)")
    if tipo == "preco":
        raise ValueError("o alerta de preço-alvo é criado com o valor e a direção (criar_preco)")
    if tipo == "medo":
        raise ValueError("o alerta de medo × ganância é criado com os extremos que avisam (criar_medo)")
    try:
        ps = sorted({int(p) for p in periodos}, reverse=True)
        m = float(margem or 0)
    except (TypeError, ValueError):
        raise ValueError("informe as médias em dias (números inteiros)") from None
    if not ps or len(ps) > MAX_PERIODOS_POR_PEDIDO:
        raise ValueError(f"escolha de 1 a {MAX_PERIODOS_POR_PEDIDO} médias")
    if tipo in EM_MESES:
        if any(p not in JANELAS_REGIAO for p in ps):
            nome = "da região" if tipo == "regiao" else "dos pivôs de suporte e resistência"
            raise ValueError(f"janela {nome}: {', '.join(str(j) for j in JANELAS_REGIAO)} meses")
    elif any(not PERIODO_MIN <= p <= PERIODO_MAX for p in ps):
        raise ValueError(f"cada média deve ter de {PERIODO_MIN} a {PERIODO_MAX} dias")
    if not 0 <= m <= MARGEM_MAX:
        raise ValueError(f"margem de 0 a {MARGEM_MAX:g}%")
    return ps, tipo, m


def criar(uid: str, cid: str, periodos, tipo: str = "simples", ticker: str | None = None, margem=0) -> dict:
    """Cria uma regra por média (as que já existem ficam como estão). `ticker` None = todos os ativos da carteira."""
    ps, tipo, m = validar(periodos, tipo, margem)
    with banco.transacao() as c:
        _dona(c, uid, cid)
        alvo = "*"
        if ticker:
            alvo = ticker.strip().upper()
            if not c.execute("SELECT 1 FROM carteira_itens WHERE carteira_id = ? AND ticker = ?", (cid, alvo)).fetchone():
                raise ValueError(f"{alvo} não está nesta carteira")
        existentes = c.execute("SELECT COUNT(*) FROM alertas_media WHERE usuario_id = ?", (uid,)).fetchone()[0]
        novas = [p for p in ps if not c.execute(
            "SELECT 1 FROM alertas_media WHERE carteira_id = ? AND ticker = ? AND periodo = ? AND tipo = ?",
            (cid, alvo, p, tipo)).fetchone()]
        if existentes + len(novas) > MAX_REGRAS:
            raise ValueError(f"limite de {MAX_REGRAS} alertas por pessoa")
        agora = _agora()
        for p in novas:
            c.execute("INSERT INTO alertas_media (id, usuario_id, carteira_id, ticker, periodo, tipo, margem, ligado, criado_em) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)", (secrets.token_hex(8), uid, cid, alvo, p, tipo, m, agora))
    return {"criadas": len(novas), "ja_existiam": len(ps) - len(novas), "regras": da_carteira(uid, cid)}


def validar_alvo(valor, direcao: str) -> tuple[float, str]:
    try:
        v = float(valor)
    except (TypeError, ValueError):
        raise ValueError("informe o preço-alvo (um número, na moeda do ativo)") from None
    if not math.isfinite(v) or not 0 < v <= VALOR_MAX:
        raise ValueError("preço-alvo: maior que zero e até 10.000.000")
    if direcao not in DIRECOES:
        raise ValueError("direção: 'sobe' (avisar quando subir até o alvo) ou 'cai' (quando cair até ele)")
    return v, direcao


def _proximo_numero(c: sqlite3.Connection, uid: str, ticker: str) -> int:
    """Número do alvo, crescente por pessoa e ativo — olha também os avisos (ficam 90 dias), para um alvo novo não
    repetir no mesmo dia o número de um que já avisou (o aviso é único por pessoa, ativo, número e dia)."""
    a = c.execute("SELECT COALESCE(MAX(periodo), 0) FROM alertas_media WHERE usuario_id = ? AND ticker = ? AND tipo = 'preco'",
                  (uid, ticker)).fetchone()[0]
    b = c.execute("SELECT COALESCE(MAX(periodo), 0) FROM alertas_disparos WHERE usuario_id = ? AND ticker = ? AND tipo = 'preco'",
                  (uid, ticker)).fetchone()[0]
    return int(max(a, b)) + 1


def criar_preco(uid: str, cid: str, ticker: str, valor, direcao: str, repetir: bool = False) -> dict:
    """Alerta de preço-alvo para UM ativo da carteira: avisa quando o preço subir (ou cair) até `valor` — uma vez, ou
    toda vez que chegar (`repetir`; no máximo uma por pregão, depois de o preço voltar para o outro lado)."""
    v, d = validar_alvo(valor, direcao)
    alvo = (ticker or "").strip().upper()
    if not alvo:
        raise ValueError("escolha o ativo do alerta de preço")
    with banco.transacao() as c:
        _dona(c, uid, cid)
        if not c.execute("SELECT 1 FROM carteira_itens WHERE carteira_id = ? AND ticker = ?", (cid, alvo)).fetchone():
            raise ValueError(f"{alvo} não está nesta carteira")
        igual = c.execute("SELECT 1 FROM alertas_media WHERE carteira_id = ? AND ticker = ? AND tipo = 'preco' AND valor = ? "
                          "AND direcao = ? AND ligado = 1", (cid, alvo, v, d)).fetchone()
        if igual:
            return {"criadas": 0, "ja_existiam": 1}
        if c.execute("SELECT COUNT(*) FROM alertas_media WHERE usuario_id = ?", (uid,)).fetchone()[0] >= MAX_REGRAS:
            raise ValueError(f"limite de {MAX_REGRAS} alertas por pessoa")
        c.execute("INSERT INTO alertas_media (id, usuario_id, carteira_id, ticker, periodo, tipo, margem, ligado, criado_em, "
                  "valor, direcao, repetir, armado) VALUES (?, ?, ?, ?, ?, 'preco', 0, 1, ?, ?, ?, ?, 1)",
                  (secrets.token_hex(8), uid, cid, alvo, _proximo_numero(c, uid, alvo), _agora(), v, d, int(bool(repetir))))
    return {"criadas": 1, "ja_existiam": 0}


def observar_preco(aid: str, numero: int, dia: str, minima: float | None, maxima: float | None) -> None:
    """Guarda a faixa do pregão vista agora (a próxima conferência só conta máxima/mínima NOVA). Só se o alerta continua
    ligado com o mesmo número (a pessoa pode ter desligado/religado no meio)."""
    with banco.transacao() as c:
        c.execute("UPDATE alertas_media SET obs_dia = ?, obs_min = ?, obs_max = ? WHERE id = ? AND periodo = ? AND ligado = 1",
                  (dia, minima, maxima, aid, int(numero)))


def rearmar_preco(aid: str, numero: int, dia: str, minima: float | None, maxima: float | None) -> None:
    """Repetir: o preço voltou para o outro lado do alvo — arma de novo. A faixa vista AGORA vira a referência: só o que o
    preço fizer daqui em diante conta para o próximo aviso."""
    with banco.transacao() as c:
        c.execute("UPDATE alertas_media SET armado = 1, obs_dia = ?, obs_min = ?, obs_max = ? "
                  "WHERE id = ? AND periodo = ? AND ligado = 1 AND armado = 0", (dia, minima, maxima, aid, int(numero)))


def disparar_preco(regra: dict, ticker: str, dia: str, preco: float, como: str,
                   minima: float | None = None, maxima: float | None = None) -> bool:
    """O preço chegou ao alvo: grava o aviso e, numa transação só, DESLIGA o alerta (uma vez) ou o DESARMA (repetir: a
    faixa do pregão vista agora fica como referência para saber quando o preço voltou para o outro lado). False se o
    alerta já não estava ligado e armado com esse número (desligado/religado/apagado no meio) ou se o aviso já existia."""
    if como not in ("subiu_ate", "caiu_ate"):
        raise ValueError(f"como inválido para preço-alvo: {como!r}")
    with banco.transacao() as c:
        if regra.get("repetir"):
            mudou = c.execute("UPDATE alertas_media SET armado = 0, disparado_em = ?, disparado_dia = ?, obs_dia = ?, "
                              "obs_min = ?, obs_max = ? WHERE id = ? AND periodo = ? AND ligado = 1 AND armado = 1",
                              (_agora(), dia, dia, minima, maxima, regra["id"], int(regra["periodo"]))).rowcount
        else:
            mudou = c.execute("UPDATE alertas_media SET ligado = 0, disparado_em = ?, disparado_dia = ?, obs_dia = NULL, "
                              "obs_min = NULL, obs_max = NULL WHERE id = ? AND periodo = ? AND ligado = 1",
                              (_agora(), dia, regra["id"], int(regra["periodo"]))).rowcount
        if not mudou:
            return False
        n = c.execute("INSERT OR IGNORE INTO alertas_disparos (usuario_id, alerta_id, carteira_id, ticker, dia, ts, periodo, "
                      "tipo, media, preco, como) VALUES (?, ?, ?, ?, ?, ?, ?, 'preco', ?, ?, ?)",
                      (regra["usuario_id"], regra["id"], regra["carteira_id"], ticker, dia, int(time.time() * 1000),
                       int(regra["periodo"]), float(regra["valor"]), float(preco), como)).rowcount
    return n == 1


def criar_medo(uid: str, cid: str, ticker: str | None = None, lados: str = "ambos") -> dict:
    """Sessão 36: avisar quando o medo × ganância do ativo (ou de todos da carteira) ENTRAR no extremo. Uma regra por
    ativo e carteira: pedir de novo só troca os lados."""
    if lados not in LADOS_MEDO:
        raise ValueError("extremos: 'ambos', 'medo' (só medo extremo) ou 'ganancia' (só ganância extrema)")
    with banco.transacao() as c:
        _dona(c, uid, cid)
        alvo = "*"
        if ticker:
            alvo = ticker.strip().upper()
            if not c.execute("SELECT 1 FROM carteira_itens WHERE carteira_id = ? AND ticker = ?", (cid, alvo)).fetchone():
                raise ValueError(f"{alvo} não está nesta carteira")
        ja = c.execute("SELECT id FROM alertas_media WHERE carteira_id = ? AND ticker = ? AND tipo = 'medo'", (cid, alvo)).fetchone()
        if ja:
            c.execute("UPDATE alertas_media SET direcao = ?, ligado = 1 WHERE id = ?", (lados, ja["id"]))
            return {"criadas": 0, "ja_existiam": 1, "regras": None}
        if c.execute("SELECT COUNT(*) FROM alertas_media WHERE usuario_id = ?", (uid,)).fetchone()[0] >= MAX_REGRAS:
            raise ValueError(f"limite de {MAX_REGRAS} alertas por pessoa")
        c.execute("INSERT INTO alertas_media (id, usuario_id, carteira_id, ticker, periodo, tipo, margem, ligado, criado_em, "
                  "direcao) VALUES (?, ?, ?, ?, 1, 'medo', 0, 1, ?, ?)", (secrets.token_hex(8), uid, cid, alvo, _agora(), lados))
    return {"criadas": 1, "ja_existiam": 0, "regras": None}


def da_carteira(uid: str, cid: str) -> list[dict]:
    with banco.conexao() as c:
        _dona(c, uid, cid)
        return [_regra(r) for r in c.execute(
            "SELECT * FROM alertas_media WHERE carteira_id = ? ORDER BY ticker, tipo, periodo DESC", (cid,))]


def _minha(c: sqlite3.Connection, uid: str, aid: str) -> sqlite3.Row:
    r = c.execute("SELECT * FROM alertas_media WHERE id = ? AND usuario_id = ?", (aid, uid)).fetchone()
    if r is None:
        raise AlertaNaoEncontrado("alerta não encontrado")
    return r


def alterar(uid: str, aid: str, ligado: bool | None = None, margem=None, repetir: bool | None = None,
            lados: str | None = None) -> dict:
    with banco.transacao() as c:
        r = _minha(c, uid, aid)
        lig = r["ligado"] if ligado is None else int(bool(ligado))
        if r["tipo"] == "medo":    # sessão 36: liga/desliga e troca os extremos; sem margem nem repetir
            if margem or repetir is not None:
                raise ValueError("o alerta de medo × ganância não tem margem nem repetição (avisa a cada ENTRADA no extremo)")
            if lados is not None and lados not in LADOS_MEDO:
                raise ValueError("extremos: 'ambos', 'medo' ou 'ganancia'")
            c.execute("UPDATE alertas_media SET ligado = ?, direcao = ? WHERE id = ?", (lig, lados or r["direcao"], aid))
            return _regra(_minha(c, uid, aid))
        if lados is not None:
            raise ValueError("só o alerta de medo × ganância escolhe os extremos")
        if r["tipo"] != "preco" and repetir is not None:
            raise ValueError("só o alerta de preço-alvo escolhe repetir (os outros já avisam de novo em cada pregão)")
        if r["tipo"] == "preco":   # sem margem; religar = alvo armado de novo, com número novo e sem a faixa vista antes
            if margem:
                raise ValueError("o alerta de preço-alvo não tem margem")
            if repetir is not None and bool(repetir) != bool(r["repetir"]):
                c.execute("UPDATE alertas_media SET repetir = ? WHERE id = ?", (int(bool(repetir)), aid))
                if not repetir and r["ligado"] and not r["armado"] and ligado is None:
                    lig = 0       # já avisou e esperava o preço voltar: "uma vez" = já foi (ligue de novo para outro aviso)
            if lig and not r["ligado"]:
                c.execute("UPDATE alertas_media SET ligado = 1, armado = 1, periodo = ?, disparado_dia = NULL, obs_dia = NULL, "
                          "obs_min = NULL, obs_max = NULL WHERE id = ?", (_proximo_numero(c, uid, r["ticker"]), aid))
            elif not lig:
                c.execute("UPDATE alertas_media SET ligado = 0, obs_dia = NULL, obs_min = NULL, obs_max = NULL WHERE id = ?", (aid,))
            return _regra(_minha(c, uid, aid))
        m = r["margem"] if margem is None else validar([r["periodo"]], r["tipo"], margem)[2]
        c.execute("UPDATE alertas_media SET ligado = ?, margem = ? WHERE id = ?", (lig, m, aid))
        return _regra(_minha(c, uid, aid))


def apagar(uid: str, aid: str) -> None:
    with banco.transacao() as c:
        _minha(c, uid, aid)
        c.execute("DELETE FROM alertas_media WHERE id = ?", (aid,))


def ativo_saiu(uid: str, cid: str, ticker: str) -> int:
    """O ativo saiu da carteira: as regras SÓ dele saem junto (as de '*' continuam valendo para os outros)."""
    with banco.transacao() as c:
        return c.execute("DELETE FROM alertas_media WHERE usuario_id = ? AND carteira_id = ? AND ticker = ?",
                         (uid, cid, ticker.strip().upper())).rowcount


def para_avaliar() -> list[dict]:
    """Regras LIGADAS de todo mundo, já com os ativos a que valem (as de '*' viram os ativos da carteira agora).
    Só para o avaliador do servidor; nunca sai numa resposta."""
    with banco.conexao() as c:
        itens: dict[str, list[str]] = {}
        for r in c.execute("SELECT carteira_id, ticker FROM carteira_itens"):
            itens.setdefault(r["carteira_id"], []).append(r["ticker"])
        out = []
        for r in c.execute("SELECT * FROM alertas_media WHERE ligado = 1"):
            tickers = itens.get(r["carteira_id"], []) if r["ticker"] == "*" else (
                [r["ticker"]] if r["ticker"] in itens.get(r["carteira_id"], []) else [])
            if tickers:
                out.append({**_regra(r), "usuario_id": r["usuario_id"], "tickers": tickers,
                            "obs_dia": r["obs_dia"], "obs_min": r["obs_min"], "obs_max": r["obs_max"],
                            "disparado_dia": r["disparado_dia"]})
        return out


def registrar_disparo(uid: str, regra: dict, ticker: str, dia: str, media: float, preco: float, como: str,
                      ts_ms: int | None = None, faixa: tuple[float, float] | None = None) -> bool:
    """Um aviso por pessoa, ativo, média (ou janela da região) e dia — duas regras iguais em carteiras diferentes não
    avisam duas vezes. `media` = o nível tocado; `faixa` = (de, até) da região, só nos alertas de região.
    Devolve True se é novo."""
    if como not in COMO:
        raise ValueError(f"como inválido: {como!r}")
    ts = int(ts_ms if ts_ms is not None else time.time() * 1000)
    de, ate = (float(faixa[0]), float(faixa[1])) if faixa else (None, None)
    with banco.transacao() as c:
        n = c.execute("INSERT OR IGNORE INTO alertas_disparos (usuario_id, alerta_id, carteira_id, ticker, dia, ts, periodo, "
                      "tipo, media, preco, como, faixa_de, faixa_ate) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (uid, regra["id"], regra["carteira_id"], ticker, dia, ts, regra["periodo"], regra["tipo"],
                       float(media), float(preco), como, de, ate)).rowcount
        limite = (date.fromisoformat(dia) - timedelta(days=RETER_DIAS)).isoformat()
        c.execute("DELETE FROM alertas_disparos WHERE usuario_id = ? AND dia < ?", (uid, limite))
    return n == 1


def disparos(uid: str, limite: int = 100, carteira_id: str | None = None) -> dict:
    with banco.conexao() as c:
        filtro, args = ("AND d.carteira_id = ?", (uid, carteira_id)) if carteira_id else ("", (uid,))
        linhas = c.execute(
            "SELECT d.*, k.nome AS carteira FROM alertas_disparos d LEFT JOIN carteiras k ON k.id = d.carteira_id "
            f"WHERE d.usuario_id = ? {filtro} ORDER BY d.ts DESC, d.id DESC LIMIT ?", (*args, int(limite))).fetchall()
        nao_vistos = c.execute("SELECT COUNT(*) FROM alertas_disparos WHERE usuario_id = ? AND visto = 0", (uid,)).fetchone()[0]
    return {"disparos": [{"id": r["id"], "ticker": r["ticker"], "dia": r["dia"], "ts": r["ts"], "periodo": r["periodo"],
                          "tipo": r["tipo"], "media": r["media"], "preco": r["preco"], "como": r["como"],
                          "visto": bool(r["visto"]), "carteira": r["carteira"], "carteira_id": r["carteira_id"],
                          "faixa_de": r["faixa_de"], "faixa_ate": r["faixa_ate"]}
                         for r in linhas], "nao_vistos": nao_vistos, "reter_dias": RETER_DIAS}


def marcar_vistos(uid: str, ate_id: int | None = None) -> int:
    with banco.transacao() as c:
        if ate_id is None:
            return c.execute("UPDATE alertas_disparos SET visto = 1 WHERE usuario_id = ? AND visto = 0", (uid,)).rowcount
        return c.execute("UPDATE alertas_disparos SET visto = 1 WHERE usuario_id = ? AND visto = 0 AND id <= ?",
                         (uid, int(ate_id))).rowcount


def exportar(c: sqlite3.Connection, uid: str) -> dict:
    """Para a exportação LGPD (recebe a conexão aberta de contas.meus_dados)."""
    def _qual(r):
        if r["tipo"] == "preco":
            return {"alvo_numero": r["periodo"]}
        if r["tipo"] == "medo":
            return {}
        return ({"janela_meses": r["periodo"]} if r["tipo"] in EM_MESES else {"media_dias": r["periodo"]})

    def _alvo(r):
        return ({"alvo_usd": r["valor"], "direcao": r["direcao"], "avisou_em": r["disparado_em"],
                 "avisa": "toda vez que chegar (no máximo uma por pregão)" if r["repetir"] else "uma vez"}
                if r["tipo"] == "preco" else {})

    regras = [{"carteira": r["nome"], "ativo": "todos da carteira" if r["ticker"] == "*" else r["ticker"],
               **_qual(r), **_alvo(r), **({"extremos": r["direcao"]} if r["tipo"] == "medo" else {}), "tipo": r["tipo"], "margem_pct": r["margem"], "ligado": bool(r["ligado"]),
               "criado_em": r["criado_em"]}
              for r in c.execute("SELECT a.*, k.nome FROM alertas_media a JOIN carteiras k ON k.id = a.carteira_id "
                                 "WHERE a.usuario_id = ? ORDER BY a.criado_em", (uid,))]
    avisos = [{"ativo": r["ticker"], "dia": r["dia"], **_qual(r), "tipo": r["tipo"], "nivel": r["media"],
               "preco": r["preco"], "como": r["como"], "visto": bool(r["visto"]),
               **({"faixa": [r["faixa_de"], r["faixa_ate"]]} if r["faixa_de"] is not None else {})}
              for r in c.execute("SELECT * FROM alertas_disparos WHERE usuario_id = ? ORDER BY ts", (uid,))]
    return {"regras": regras, "avisos": avisos}
