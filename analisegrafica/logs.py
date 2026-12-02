"""Log do servidor com rotação, na pasta local (fora do git e do OneDrive).

Sem console (atalho → pythonw), stdout e stderr viram este arquivo. Ao passar de 1 MB ele roda:
servidor.log → servidor.log.1 → … → servidor.log.3 (a mais antiga some). Pode conter endereço IP
local e mensagens de erro — por isso fica em `%LOCALAPPDATA%\\AnaliseGrafica\\logs`, não no projeto.
"""
from __future__ import annotations

import io
import shutil
import threading
from pathlib import Path

from . import locais

MAX_BYTES = 1_000_000
COPIAS = 3


class LogRotativo(io.TextIOBase):
    def __init__(self, caminho: Path, max_bytes: int = MAX_BYTES, copias: int = COPIAS) -> None:
        self.caminho, self.max_bytes, self.copias = Path(caminho), max_bytes, copias
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self._trava = threading.Lock()
        self._f = open(self.caminho, "a", encoding="utf-8")  # noqa: SIM115 — fica aberto durante a vida do app

    def _rodar(self) -> None:
        self._f.close()
        for i in range(self.copias - 1, 0, -1):
            velho = self.caminho.with_name(f"{self.caminho.name}.{i}")
            if velho.exists():
                velho.replace(self.caminho.with_name(f"{self.caminho.name}.{i + 1}"))
        self.caminho.replace(self.caminho.with_name(f"{self.caminho.name}.1"))
        self._f = open(self.caminho, "a", encoding="utf-8")  # noqa: SIM115

    def write(self, s: str) -> int:
        with self._trava:
            if self._f.tell() + len(s.encode("utf-8")) > self.max_bytes and self._f.tell() > 0:
                self._rodar()
            n = self._f.write(s)
            self._f.flush()
            return n

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False


def abrir_log_do_servidor() -> LogRotativo:
    """Também traz o log antigo da pasta do projeto (saida/servidor.log), se existir."""
    destino = locais.LOGS / "servidor.log"
    antigo = locais.RAIZ / "saida" / "servidor.log"
    if antigo.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(antigo), str(destino.with_name("servidor-antigo.log")))
    return LogRotativo(destino)
