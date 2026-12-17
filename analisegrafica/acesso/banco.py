"""Banco de contas do app: SQLite em `%LOCALAPPDATA%\\AnaliseGrafica\\acesso.db` — fora do git E fora
do OneDrive (ver `analisegrafica/locais.py`).

Guarda o mínimo (LGPD art. 6º, III): nome, e-mail, papel, hash da senha, estado da conta,
sessões (só o HASH do token) e o registro de auditoria. Uma conexão por operação.
"""
from __future__ import annotations

import logging
import os
import secrets
import shutil
import sqlite3
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .. import locais

log = logging.getLogger("analisegrafica")
PASTA = locais.PASTA
CAMINHO: Path = PASTA / "acesso.db"
ACOMPANHANTES = ("primeiro-acesso.txt", "chave-auditoria.dpapi", "chave-recuperacao.dpapi")
VERSAO = 1

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nome TEXT NOT NULL,
    papel TEXT NOT NULL CHECK (papel IN ('admin', 'cliente')),
    senha_hash TEXT NOT NULL,
    ativo INTEGER NOT NULL DEFAULT 1,
    trocar_senha INTEGER NOT NULL DEFAULT 0,
    falhas INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate REAL,
    totp_segredo TEXT,
    totp_pendente TEXT,
    totp_ultimo_passo INTEGER,
    aviso_versao TEXT,
    aviso_em TEXT,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    ultimo_login TEXT
);
CREATE TABLE IF NOT EXISTS sessoes (
    token_hash TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criada_em REAL NOT NULL,
    ultimo_uso REAL NOT NULL,
    expira_em REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sessoes_usuario ON sessoes(usuario_id);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quando TEXT NOT NULL,
    evento TEXT NOT NULL,
    usuario_id TEXT,
    alvo_id TEXT,
    ip TEXT,
    detalhe TEXT NOT NULL DEFAULT '',
    hash_anterior TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tentativas (
    chave TEXT NOT NULL,
    quando REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS tentativas_chave ON tentativas(chave, quando);
CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS primeiro_acesso (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    codigo_hash TEXT NOT NULL,
    expira_em REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS carteiras (
    id TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome TEXT NOT NULL COLLATE NOCASE,
    criado_em TEXT NOT NULL,
    UNIQUE (usuario_id, nome)
);
CREATE INDEX IF NOT EXISTS carteiras_usuario ON carteiras(usuario_id);
CREATE TABLE IF NOT EXISTS carteira_itens (
    carteira_id TEXT NOT NULL REFERENCES carteiras(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    PRIMARY KEY (carteira_id, ticker)
);
-- tempo de uso (sessão 14): só se a pessoa ligar; apagado em 90 dias e junto com a conta
CREATE TABLE IF NOT EXISTS uso_config (
    usuario_id TEXT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
    ligado INTEGER NOT NULL DEFAULT 0,
    limite_dia_min INTEGER,
    limite_sessao_min INTEGER,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS uso_tempo (
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    dia TEXT NOT NULL,
    area TEXT NOT NULL,
    segundos INTEGER NOT NULL,
    PRIMARY KEY (usuario_id, dia, area)
);
-- alertas de média móvel (sessão 16) e de região de liquidez (sessão 17, tipo 'regiao', periodo = janela em meses):
-- regras por carteira ('*' = todos os ativos dela) e os avisos disparados (faixa_de/faixa_ate = a região tocada);
-- regras saem com a carteira; avisos ficam 90 dias; tudo sai com a conta
CREATE TABLE IF NOT EXISTS alertas_media (
    id TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    carteira_id TEXT NOT NULL REFERENCES carteiras(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL DEFAULT '*',
    periodo INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    margem REAL NOT NULL DEFAULT 0,
    ligado INTEGER NOT NULL DEFAULT 1,
    criado_em TEXT NOT NULL,
    valor REAL,
    direcao TEXT,
    obs_dia TEXT,
    obs_min REAL,
    obs_max REAL,
    disparado_em TEXT,
    repetir INTEGER NOT NULL DEFAULT 0,
    armado INTEGER NOT NULL DEFAULT 1,
    disparado_dia TEXT,
    UNIQUE (carteira_id, ticker, periodo, tipo)
);
-- (sessão 27) alerta de PREÇO-ALVO (tipo 'preco'): valor = o alvo em US$, direcao = 'sobe' | 'cai', periodo = número
-- do alvo (1, 2, 3… por pessoa e ativo — a tabela exige um número único); obs_* = a faixa do pregão vista na última
-- conferência (só conta o que o preço fez DEPOIS de o alerta ser ligado); avisa UMA vez e desliga (disparado_em) ou, com
-- repetir = 1, avisa TODA vez que chegar: depois do aviso fica desarmado (armado = 0) até o preço voltar para o outro lado
-- do alvo, e no máximo um aviso por pregão (disparado_dia)
CREATE INDEX IF NOT EXISTS alertas_media_usuario ON alertas_media(usuario_id);
CREATE TABLE IF NOT EXISTS alertas_disparos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    alerta_id TEXT REFERENCES alertas_media(id) ON DELETE SET NULL,
    carteira_id TEXT REFERENCES carteiras(id) ON DELETE SET NULL,
    ticker TEXT NOT NULL,
    dia TEXT NOT NULL,
    ts INTEGER NOT NULL,
    periodo INTEGER NOT NULL,
    tipo TEXT NOT NULL,
    media REAL NOT NULL,
    preco REAL NOT NULL,
    como TEXT NOT NULL,
    visto INTEGER NOT NULL DEFAULT 0,
    faixa_de REAL,
    faixa_ate REAL,
    email_em TEXT,
    UNIQUE (usuario_id, ticker, periodo, tipo, dia)
);
-- (sessão 26) email_em: quando o aviso foi por e-mail (só os do administrador, com a opção ligada)
-- rastreadores salvos (sessão 23): a fórmula do Rastreador com "avisar"; um aviso por ativo e barra em que a condição
-- COMEÇOU; o de uma carteira sai com ela; avisos ficam 90 dias; tudo sai com a conta
CREATE TABLE IF NOT EXISTS rastreadores (
    id TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    formula TEXT NOT NULL,
    universo TEXT NOT NULL,
    carteira_id TEXT REFERENCES carteiras(id) ON DELETE CASCADE,
    intervalo TEXT NOT NULL,
    avisar INTEGER NOT NULL DEFAULT 1,
    avaliado_em TEXT,
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rastreadores_usuario ON rastreadores(usuario_id);
CREATE TABLE IF NOT EXISTS rastreador_avisos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    rastreador_id TEXT REFERENCES rastreadores(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    ticker TEXT NOT NULL,
    barra TEXT NOT NULL,
    ts INTEGER NOT NULL,
    preco REAL,
    visto INTEGER NOT NULL DEFAULT 0,
    email_em TEXT,
    UNIQUE (rastreador_id, ticker, barra)
);
CREATE INDEX IF NOT EXISTS rastreador_avisos_usuario ON rastreador_avisos(usuario_id);
-- alertas por e-mail, a escolha de cada pessoa (sessão 27, acesso/preferencias_email.py): ligado (consentimento, desligado
-- por padrão), tipos, hash do endereço confirmado por código, `desde` (só avisos depois do consentimento), contagem do dia
CREATE TABLE IF NOT EXISTS alertas_email_pref (
    usuario_id TEXT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
    ligado INTEGER NOT NULL DEFAULT 0,
    tipos TEXT NOT NULL,
    email_hash TEXT,
    confirmado_em TEXT,
    desde TEXT,
    codigo_hash TEXT,
    codigo_expira REAL,
    codigo_tentativas INTEGER NOT NULL DEFAULT 0,
    dia_envios TEXT,
    n_envios INTEGER NOT NULL DEFAULT 0,
    falhas INTEGER NOT NULL DEFAULT 0,
    ultimo_erro TEXT,
    atualizado_em TEXT NOT NULL
);
-- códigos de recuperação do segundo fator (sessão 40, acesso/recuperacao.py): só o HMAC com chave, uso único
CREATE TABLE IF NOT EXISTS codigos_recuperacao (
    codigo_hmac TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criado_em TEXT NOT NULL,
    usado_em TEXT
);
CREATE INDEX IF NOT EXISTS codigos_recuperacao_usuario ON codigos_recuperacao(usuario_id);
"""


@contextmanager
def conexao():
    CAMINHO.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(CAMINHO, timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(ESQUEMA)
        _migrar_carteira_unica(con)
        _migrar_faixa_dos_avisos(con)
        _migrar_email_dos_avisos(con)
        _garantir_colunas(con, "alertas_media", COLUNAS_ALVO)
        _garantir_colunas(con, "usuarios", COLUNAS_USUARIO)
        yield con
    finally:
        con.close()


def _migrar_carteira_unica(con: sqlite3.Connection) -> None:
    """Até 19/11/2026 cada usuário tinha UMA carteira (tabela `carteira`). Agora são várias: os ativos
    viram a carteira "Minha carteira" de cada um, na mesma ordem. Roda uma vez, numa transação; no fim a
    tabela antiga some. Nada se perde: se falhar, volta tudo (ROLLBACK)."""
    existe = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'carteira'"
    if not con.execute(existe).fetchone():
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        if con.execute(existe).fetchone():  # outra conexão pode ter migrado enquanto esperávamos a trava
            agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for (uid,) in con.execute("SELECT DISTINCT usuario_id FROM carteira").fetchall():
                cid = secrets.token_hex(8)
                con.execute("INSERT INTO carteiras (id, usuario_id, nome, criado_em) VALUES (?, ?, 'Minha carteira', ?)",
                            (cid, uid, agora))
                con.execute("INSERT INTO carteira_itens (carteira_id, ticker, criado_em) "
                            "SELECT ?, ticker, criado_em FROM carteira WHERE usuario_id = ? ORDER BY criado_em, rowid", (cid, uid))
            con.execute("DROP TABLE carteira")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def _migrar_faixa_dos_avisos(con: sqlite3.Connection) -> None:
    """Sessão 17: avisos de REGIÃO guardam a faixa tocada. Bancos da sessão 16 ganham as duas colunas (vazias nos
    avisos de média). ADD COLUMN é atômico no SQLite; duas conexões ao mesmo tempo → a segunda vê a coluna e passa."""
    colunas = {r[1] for r in con.execute("PRAGMA table_info(alertas_disparos)")}
    for nome in ("faixa_de", "faixa_ate"):
        if nome not in colunas:
            try:
                con.execute(f"ALTER TABLE alertas_disparos ADD COLUMN {nome} REAL")  # noqa: S608 — nome fixo
            except sqlite3.OperationalError as e:
                if "duplicate column" not in str(e):
                    raise


def _migrar_email_dos_avisos(con: sqlite3.Connection) -> None:
    """Sessão 26: avisos que vão por e-mail guardam quando foram (`email_em`; NULL = ainda não; 'enviando:…' = reservado
    por um envio em andamento). Bancos antigos ganham a coluna vazia."""
    for tabela in ("alertas_disparos", "rastreador_avisos"):
        if "email_em" in {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}:  # noqa: S608 — nome fixo
            continue
        try:
            con.execute(f"ALTER TABLE {tabela} ADD COLUMN email_em TEXT")  # noqa: S608 — nome fixo
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e):
                raise


# sessão 27: alerta de preço-alvo (ver o comentário da tabela alertas_media)
COLUNAS_ALVO = {"valor": "REAL", "direcao": "TEXT", "obs_dia": "TEXT", "obs_min": "REAL", "obs_max": "REAL",
                "disparado_em": "TEXT",
                # "repetir quando o ativo chegar x mais que uma vez" (pedido do usuário, sessão 27)
                "repetir": "INTEGER NOT NULL DEFAULT 0", "armado": "INTEGER NOT NULL DEFAULT 1", "disparado_dia": "TEXT"}


# sessão 40: o guia de primeiro acesso fica guardado por conta (antes: no navegador)
COLUNAS_USUARIO = {"guia_visto_em": "TEXT"}


def _garantir_colunas(con: sqlite3.Connection, tabela: str, colunas: dict[str, str]) -> None:
    """Bancos antigos ganham as colunas novas (vazias). ADD COLUMN é atômico; duas conexões ao mesmo tempo → a segunda
    vê a coluna (ou recebe 'duplicate column') e passa."""
    existentes = {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}  # noqa: S608 — nome fixo
    for nome, tipo in colunas.items():
        if nome in existentes:
            continue
        try:
            con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")  # noqa: S608 — nomes fixos
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e):
                raise


def copia_verificada(origem: Path, destino: Path) -> dict:
    """Cópia CONSISTENTE (API de backup do SQLite, segura com o banco em uso) + integridade conferida."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(destino.name + ".parcial")
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(origem)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
        integro = dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        tabelas = {t: (src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0],  # noqa: S608 — nomes fixos
                       dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
                   for t in ("usuarios", "sessoes", "auditoria")
                   if src.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (t,)).fetchone()}
    finally:
        src.close()
        dst.close()
    if not integro or any(a != b for a, b in tabelas.values()):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"cópia do banco não conferiu (íntegra={integro}, contagens={tabelas})")
    tmp.replace(destino)
    return {"integra": True, "linhas": {t: a for t, (a, _) in tabelas.items()}}


def migrar_da_pasta_antiga(antiga: Path | None = None) -> dict | None:
    """Move o banco de `dados_app/` (dentro do OneDrive) para a pasta local. Só roda com o app PARADO
    (o lançador chama antes de subir o servidor). Apaga a cópia antiga só depois de conferir a nova."""
    antiga = antiga or locais.ANTIGA
    velho = antiga / "acesso.db"
    if not velho.exists():
        return None
    if CAMINHO.exists():
        log.warning("há banco nas duas pastas; mantenho o local (%s) e não toco no antigo", CAMINHO)
        return {"conflito": True}
    r = copia_verificada(velho, CAMINHO)
    # arquivos que andam junto com o banco (sem a chave, a auditoria migrada não poderia ser conferida)
    for nome in ACOMPANHANTES:
        if (antiga / nome).exists():
            shutil.move(str(antiga / nome), str(CAMINHO.parent / nome))
    for sufixo in ("", "-wal", "-shm"):
        (antiga / f"acesso.db{sufixo}").unlink(missing_ok=True)
    try:
        os.chmod(antiga, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)  # o OneDrive marca pastas como somente leitura
        antiga.rmdir()
    except OSError:
        log.warning("não consegui remover a pasta antiga vazia %s", antiga)
    return {"migrado": True, **r}


# ------------------------------------------------------------------ backup (ISO 27002 8.13)
MANTER_BACKUPS = 14


def pasta_backups() -> Path:
    return CAMINHO.parent / "backups"


def _copiar_acompanhantes(origem: Path, destino: Path) -> None:
    for nome in ACOMPANHANTES:
        if nome != "primeiro-acesso.txt" and (origem / nome).exists():
            shutil.copy2(origem / nome, destino / nome)


def fazer_backup() -> dict:
    """Cópia consistente e conferida do banco + a chave da auditoria, numa pasta datada."""
    from datetime import datetime

    if not CAMINHO.exists():
        return {"feito": False, "motivo": "ainda não há banco"}
    nome = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    destino = pasta_backups() / nome
    n = 1
    while destino.exists():
        n += 1
        destino = pasta_backups() / f"{nome}-{n}"
    r = copia_verificada(CAMINHO, destino / "acesso.db")
    _copiar_acompanhantes(CAMINHO.parent, destino)
    removidos = _podar()
    return {"feito": True, "nome": destino.name, "removidos": removidos, **r}


def listar_backups() -> list[dict]:
    pasta = pasta_backups()
    if not pasta.exists():
        return []
    saida = []
    for d in sorted((p for p in pasta.iterdir() if p.is_dir() and (p / "acesso.db").exists()), reverse=True):
        saida.append({"nome": d.name, "bytes": (d / "acesso.db").stat().st_size,
                      "quando": (d / "acesso.db").stat().st_mtime, "com_chave": (d / "chave-auditoria.dpapi").exists()})
    return saida


def _podar() -> int:
    pastas = [p for p in sorted(pasta_backups().iterdir(), reverse=True) if p.is_dir()]
    velhas = pastas[MANTER_BACKUPS:]
    for p in velhas:
        if p.parent == pasta_backups():  # nunca apaga fora da pasta de backups
            shutil.rmtree(p)
    return len(velhas)


def restaurar(pasta: Path) -> dict:
    """Volta um backup (COM O APP PARADO). O banco atual é guardado antes, também conferido."""
    from datetime import datetime

    origem = Path(pasta) / "acesso.db"
    if not origem.exists():
        raise FileNotFoundError(f"não há acesso.db em {pasta}")
    guardado = None
    if CAMINHO.exists():
        guardado = CAMINHO.with_name(f"acesso.antes-da-restauracao-{datetime.now():%Y%m%d-%H%M%S}.db")
        copia_verificada(CAMINHO, guardado)
        for sufixo in ("", "-wal", "-shm"):
            Path(f"{CAMINHO}{sufixo}").unlink(missing_ok=True)
    r = copia_verificada(origem, CAMINHO)
    _copiar_acompanhantes(Path(pasta), CAMINHO.parent)
    return {"restaurado": True, "anterior_guardado_em": str(guardado) if guardado else None, **r}


@contextmanager
def transacao():
    """BEGIN IMMEDIATE: escrita exclusiva (a cadeia de auditoria não pode intercalar)."""
    with conexao() as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
