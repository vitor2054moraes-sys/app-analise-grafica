"""Tempo de uso do app (sessão 14) — SÓ se a pessoa ligar (opt-in), só ela vê, apagado em RETER_DIAS.

A tela manda um "pulso" a cada minuto ATIVO (aba visível e uso real nos últimos 2 min); aqui somamos por dia (fuso de
Brasília) e por área (Ativo, Mercado, Carteiras, Sistema). Os alertas (limite por dia e por sessão contínua) são
configurados pela pessoa e avisados na tela. Dado pessoal → no aviso de privacidade, na exportação e apagado junto
com a conta (ON DELETE CASCADE).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import banco

FUSO = ZoneInfo("America/Sao_Paulo")
AREAS = ("ativo", "mercado", "carteiras", "sistema")
RETER_DIAS = 90
PULSO_MAX_S = 120          # um pulso vale no máximo 2 min (o normal é 60 s)
LIMITE_MIN, LIMITE_MAX = 5, 24 * 60


def _hoje(agora: datetime | None = None) -> date:
    return (agora or datetime.now(timezone.utc)).astimezone(FUSO).date()


def _limite(x, nome: str) -> int | None:
    if x in (None, "", 0):
        return None
    try:
        v = int(x)
    except (TypeError, ValueError):
        raise ValueError(f"{nome}: informe minutos") from None
    if not LIMITE_MIN <= v <= LIMITE_MAX:
        raise ValueError(f"{nome}: entre {LIMITE_MIN} e {LIMITE_MAX} minutos")
    return v


def config(uid: str) -> dict:
    with banco.conexao() as c:
        r = c.execute("SELECT ligado, limite_dia_min, limite_sessao_min FROM uso_config WHERE usuario_id = ?", (uid,)).fetchone()
    if r is None:
        return {"ligado": False, "limite_dia_min": None, "limite_sessao_min": None}
    return {"ligado": bool(r["ligado"]), "limite_dia_min": r["limite_dia_min"], "limite_sessao_min": r["limite_sessao_min"]}


def definir(uid: str, ligado: bool, limite_dia_min=None, limite_sessao_min=None) -> dict:
    dia, sessao = _limite(limite_dia_min, "limite por dia"), _limite(limite_sessao_min, "limite por sessão")
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with banco.transacao() as c:
        c.execute("INSERT INTO uso_config (usuario_id, ligado, limite_dia_min, limite_sessao_min, atualizado_em) "
                  "VALUES (?, ?, ?, ?, ?) ON CONFLICT(usuario_id) DO UPDATE SET ligado = excluded.ligado, "
                  "limite_dia_min = excluded.limite_dia_min, limite_sessao_min = excluded.limite_sessao_min, "
                  "atualizado_em = excluded.atualizado_em", (uid, int(bool(ligado)), dia, sessao, agora))
    return config(uid)


def registrar(uid: str, area: str, segundos: int, agora: datetime | None = None) -> bool:
    """Soma um pulso. Devolve False (e não guarda nada) se a pessoa não ligou o registro."""
    if area not in AREAS:
        raise ValueError(f"área inválida: {area!r}")
    if not isinstance(segundos, int) or not 1 <= segundos <= PULSO_MAX_S:
        raise ValueError(f"pulso de 1 a {PULSO_MAX_S} segundos")
    if not config(uid)["ligado"]:
        return False
    dia = _hoje(agora)
    with banco.transacao() as c:
        c.execute("INSERT INTO uso_tempo (usuario_id, dia, area, segundos) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT(usuario_id, dia, area) DO UPDATE SET segundos = segundos + excluded.segundos",
                  (uid, dia.isoformat(), area, segundos))
        c.execute("DELETE FROM uso_tempo WHERE usuario_id = ? AND dia < ?", (uid, (dia - timedelta(days=RETER_DIAS)).isoformat()))
    return True


def resumo(uid: str, dias: int = 30, agora: datetime | None = None) -> dict:
    """Os últimos `dias` (com os dias sem uso em zero), por área; hoje; média dos últimos 7 dias; configuração."""
    hoje = _hoje(agora)
    inicio = hoje - timedelta(days=dias - 1)
    with banco.conexao() as c:
        linhas = c.execute("SELECT dia, area, segundos FROM uso_tempo WHERE usuario_id = ? AND dia >= ?",
                           (uid, inicio.isoformat())).fetchall()
    por_dia: dict[str, dict[str, int]] = {}
    for r in linhas:
        por_dia.setdefault(r["dia"], {})[r["area"]] = r["segundos"]
    serie = []
    for k in range(dias):
        d = (inicio + timedelta(days=k)).isoformat()
        areas = {a: por_dia.get(d, {}).get(a, 0) for a in AREAS}
        serie.append({"dia": d, "segundos": sum(areas.values()), "por_area": areas})
    ultimos7 = serie[-7:]
    soma7 = {a: sum(x["por_area"][a] for x in ultimos7) for a in AREAS}
    return {"config": config(uid), "dias": serie, "hoje_segundos": serie[-1]["segundos"],
            "media_7d_segundos": sum(x["segundos"] for x in ultimos7) / 7, "por_area_7d": soma7,
            "reter_dias": RETER_DIAS}


def apagar_historico(uid: str) -> int:
    with banco.transacao() as c:
        return c.execute("DELETE FROM uso_tempo WHERE usuario_id = ?", (uid,)).rowcount


def exportar(c, uid: str) -> dict:
    """Para a exportação LGPD (recebe a conexão aberta de contas.meus_dados)."""
    r = c.execute("SELECT ligado, limite_dia_min, limite_sessao_min FROM uso_config WHERE usuario_id = ?", (uid,)).fetchone()
    return {"ligado": bool(r["ligado"]) if r else False,
            "limite_dia_min": r["limite_dia_min"] if r else None, "limite_sessao_min": r["limite_sessao_min"] if r else None,
            "dias": [{"dia": x["dia"], "area": x["area"], "segundos": x["segundos"]} for x in c.execute(
                "SELECT dia, area, segundos FROM uso_tempo WHERE usuario_id = ? ORDER BY dia, area", (uid,))]}
