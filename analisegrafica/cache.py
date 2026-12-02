r"""Cache simples em disco (pickle) com validade em horas.

Também guarda séries que "crescem" a cada execução (intraday de 1 min, fotos
da cadeia de opções), porque o Yahoo só entrega os últimos dias de 1 min.

Desde a sessão 14 o cache fica em %LOCALAPPDATA%\AnaliseGrafica\cache, FORA do OneDrive: a sincronização
travava o disco a cada gravação. Na primeira vez, o cache antigo (`dados_cache/` na pasta do projeto) é COPIADO
para lá com as datas preservadas (a validade continua certa) — inclusive as séries que crescem com o uso, que não
dá para baixar de novo. A pasta antiga fica até o usuário apagar.

Sessão 24 (revisão do ECC, achado 4.1 — "cache em disco sem trava e com .tmp compartilhado; histórico intradiário
sobrescrito"):
- `.tmp` ÚNICO por gravação (antes era um por chave: duas gravações simultâneas escreviam no mesmo arquivo);
- `memo` calcula UMA vez por chave (quem chega junto espera e reaproveita — menos pedidos ao Yahoo);
- `acumular_serie` lê-junta-grava sob trava por chave (no processo) e `.lock` (entre processos: o app e a tarefa do
  Windows/linha de comando) e NUNCA troca o histórico pelo pedaço novo porque uma leitura falhou;
- leitura que esbarra num arquivo preso (o Windows recusa abrir no instante da troca) tenta de novo;
- gravar é melhor-esforço: falha vira aviso no log, não erro para quem pediu o dado.
"""
from __future__ import annotations

import contextlib
import logging
import os
import pickle
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from .config import CACHE as CACHE_ANTIGO
from .locais import PASTA

CACHE = PASTA / "cache"
_CACHE_PADRAO = CACHE   # a migração só vale para a pasta de verdade (os testes trocam CACHE por uma temporária)
_MARCA = ".migrado_do_onedrive"
_migracao = threading.Lock()
_migrado = False
log = logging.getLogger(__name__)

_travas: dict[str, threading.RLock] = {}
_travas_geral = threading.Lock()
TENTATIVAS_LEITURA = 3
TENTATIVAS_TROCA = 10
LOCK_VELHO_S = 60          # .lock mais velho que isso = sobra de um processo que morreu
LOCK_ESPERA_S = 15


class CacheIlegivel(RuntimeError):
    """O arquivo existe mas não deu para ler (preso por outro processo ou corrompido)."""

    def __init__(self, msg: str, preso: bool):
        super().__init__(msg)
        self.preso = preso


def migrar(origem: Path | None = None, destino: Path | None = None) -> int:
    """Uma vez: copia o cache antigo (dentro do OneDrive) para a pasta local, preservando as datas. Devolve quantos."""
    global _migrado
    origem, destino = origem or CACHE_ANTIGO, destino or CACHE
    with _migracao:
        if (destino / _MARCA).exists() or not origem.exists():
            _migrado = True
            return 0
        destino.mkdir(parents=True, exist_ok=True)
        n = 0
        for arq in origem.glob("*.pkl"):
            alvo = destino / arq.name
            if not alvo.exists():
                shutil.copy2(arq, alvo)  # copy2 mantém a data de modificação → a validade continua a mesma
                n += 1
        (destino / _MARCA).write_text(f"copiados {n} arquivos de {origem.name}", encoding="utf-8")
        _migrado = True
        return n


def _arquivo(chave: str) -> Path:
    if not _migrado and CACHE == _CACHE_PADRAO:
        migrar()
    nome = re.sub(r"[^A-Za-z0-9_.-]", "_", chave)
    return CACHE / f"{nome}.pkl"


def _trava(chave: str) -> threading.RLock:
    with _travas_geral:
        return _travas.setdefault(chave, threading.RLock())


@contextlib.contextmanager
def _trava_arquivo(arq: Path):
    """Exclusão entre processos por um `.lock` criado com O_EXCL. Sem conseguir em LOCK_ESPERA_S: TimeoutError."""
    lock = arq.with_name(arq.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    fim = time.monotonic() + LOCK_ESPERA_S
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_VELHO_S:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > fim:
                raise TimeoutError(f"cache ocupado por outro processo: {arq.name}") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _ler_arquivo(arq: Path) -> Any:
    """Lê o pickle. Ausente → FileNotFoundError; preso ou corrompido depois das tentativas → CacheIlegivel."""
    erro: Exception | None = None
    for i in range(TENTATIVAS_LEITURA):
        try:
            with open(arq, "rb") as f:
                return pickle.load(f)
        except FileNotFoundError:
            raise
        except Exception as e:  # noqa: BLE001 — PermissionError (preso no instante da troca) ou pickle quebrado
            erro = e
            time.sleep(0.1 * (i + 1))
    raise CacheIlegivel(f"{arq.name}: {type(erro).__name__}: {erro}", preso=isinstance(erro, PermissionError))


def ler(chave: str, validade_horas: float | None = None) -> Any | None:
    """O valor guardado, ou None (ausente, vencido ou ilegível — este último também vai para o log). Quem não pode
    confundir "ausente" com "ilegível" (o histórico que cresce) usa `acumular_serie`."""
    arq = _arquivo(chave)
    try:
        if validade_horas is not None and (time.time() - arq.stat().st_mtime) > validade_horas * 3600:
            return None
        return _ler_arquivo(arq)
    except FileNotFoundError:
        return None
    except CacheIlegivel as e:
        log.warning("cache ilegível (tratado como ausente): %s", e)
        return None


def idade_horas(chave: str) -> float | None:
    arq = _arquivo(chave)
    return (time.time() - arq.stat().st_mtime) / 3600 if arq.exists() else None


def gravar(chave: str, obj: Any) -> bool:
    """Grava num `.tmp` ÚNICO e troca de uma vez (leitura em paralelo nunca pega o arquivo pela metade). O Windows
    recusa a troca enquanto alguém lê o arquivo: tenta de novo por ~2 s. Melhor-esforço: falhando, avisa no log e
    devolve False (quem chamou continua com o valor na mão)."""
    arq = _arquivo(chave)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(f"{arq.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "wb") as f:
            pickle.dump(obj, f)
        for i in range(TENTATIVAS_TROCA):
            try:
                tmp.replace(arq)
                return True
            except PermissionError:
                time.sleep(0.04 * (i + 1))
        log.warning("cache não gravado (arquivo preso): %s", arq.name)
        return False
    except OSError as e:
        log.warning("cache não gravado: %s (%s)", arq.name, e)
        return False
    finally:
        tmp.unlink(missing_ok=True)


def memo(chave: str, validade_horas: float, func: Callable[[], Any]) -> Any:
    """Valor guardado ainda válido, ou calcula UMA vez por chave (quem chega junto espera e reaproveita).
    Não guarda None (o próximo pedido tenta de novo)."""
    obj = ler(chave, validade_horas)
    if obj is not None:
        return obj
    with _trava(chave):
        obj = ler(chave, validade_horas)       # outro fio pode ter calculado enquanto este esperava
        if obj is None:
            obj = func()
            if obj is not None:
                gravar(chave, obj)
    return obj


def _juntar(antigo: Any, novo: pd.DataFrame) -> pd.DataFrame:
    if isinstance(antigo, pd.DataFrame) and len(antigo):
        junto = pd.concat([antigo, novo])
        return junto[~junto.index.duplicated(keep="last")].sort_index()
    return novo.sort_index()


def acumular_serie(chave: str, novo: pd.DataFrame) -> pd.DataFrame:
    """Junta `novo` ao histórico salvo (sem duplicar índice) e grava — sem NUNCA trocar o histórico pelo pedaço novo
    por causa de uma leitura que falhou.
    - Arquivo preso, ou outro processo segurando o `.lock`: devolve a junção na memória e NÃO grava desta vez.
    - Arquivo corrompido (pickle quebrado): vai para `<chave>.corrompido-<data>.pkl` (para conferir) e recomeça."""
    arq = _arquivo(chave)
    with _trava(chave):
        try:
            with _trava_arquivo(arq):
                try:
                    antigo = _ler_arquivo(arq)
                except FileNotFoundError:
                    antigo = None
                except CacheIlegivel as e:
                    if e.preso:
                        log.warning("histórico preso, o pedaço novo não foi gravado agora: %s", e)
                        return novo.sort_index()
                    destino = arq.with_name(f"{arq.stem}.corrompido-{time.strftime('%Y%m%d-%H%M%S')}.pkl")
                    with contextlib.suppress(OSError):
                        arq.replace(destino)
                    log.error("histórico corrompido guardado em %s: %s", destino.name, e)
                    antigo = None
                junto = _juntar(antigo, novo)
                gravar(chave, junto)
                return junto
        except TimeoutError as e:
            log.warning("%s — o pedaço novo fica só na memória desta vez", e)
            return _juntar(ler(chave), novo)
