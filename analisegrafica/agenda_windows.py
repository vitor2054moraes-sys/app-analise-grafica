"""Agendador de Tarefas do Windows: roda a agenda da análise gráfica com o app FECHADO.

Opcional e sob comando do usuário (botão na aba Agenda). Registra UMA tarefa,
`\\AnaliseGrafica\\Analise grafica`, que a cada 30 min chama
`pythonw -m analisegrafica agenda executar` (sem janela). Quem decide o que roda e
quando continua sendo `agenda.executar_pendentes` — a tarefa só "acorda" o
app. Roda como o usuário atual, só com ele conectado, sem privilégio de
administrador. `remover()` desfaz tudo.

O script do PowerShell vai por -EncodedCommand (UTF-16): o caminho do projeto
tem espaços e "Á", que quebrariam aspas comuns.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

from .config import RAIZ

NOME = "Analise grafica"
CAMINHO = "\\AnaliseGrafica\\"
INTERVALO_MIN = 30


def disponivel() -> bool:
    return os.name == "nt"


def _q(s: str) -> str:
    """Aspas simples do PowerShell (literal). O PowerShell também trata ‘ ’ ‚ ‛ como aspas simples: dobra todas."""
    s = str(s)
    for aspa in "'\u2018\u2019\u201a\u201b":
        s = s.replace(aspa, aspa * 2)
    return "'" + s + "'"


def _powershell() -> str:
    """Caminho ABSOLUTO: só o nome faria o Windows procurar primeiro na pasta de trabalho (a do projeto, no OneDrive)."""
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def _executavel() -> Path:
    exe = Path(sys.executable)
    sem_janela = exe.with_name("pythonw.exe")
    return sem_janela if sem_janela.exists() else exe


def script_instalar(python: Path | None = None, raiz: Path | None = None) -> str:
    python, raiz = python or _executavel(), raiz or RAIZ
    return "\n".join([
        "$ErrorActionPreference = 'Stop'",
        f"$acao = New-ScheduledTaskAction -Execute {_q(python)} -Argument '-m analisegrafica agenda executar' "
        f"-WorkingDirectory {_q(raiz)}",
        f"$gatilho = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) "
        f"-RepetitionInterval (New-TimeSpan -Minutes {INTERVALO_MIN})",
        "$cfg = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries "
        "-DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 45)",
        f"Register-ScheduledTask -TaskName {_q(NOME)} -TaskPath {_q(CAMINHO)} -Action $acao -Trigger $gatilho "
        "-Settings $cfg -Description 'Análise Gráfica: confere a agenda da análise gráfica (criado pelo app)' -Force | Out-Null",
        "'ok'",
    ])


def _ps(script: str, timeout: int = 60) -> subprocess.CompletedProcess:
    cod = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.run([_powershell(), "-NoProfile", "-NonInteractive", "-EncodedCommand", cod],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def estado() -> dict:
    if not disponivel():
        return {"disponivel": False, "instalado": False}
    r = _ps("\n".join([
        f"$t = Get-ScheduledTask -TaskName {_q(NOME)} -TaskPath {_q(CAMINHO)} -ErrorAction SilentlyContinue",
        "if (-not $t) { '{\"instalado\":false}'; exit }",
        "$i = $t | Get-ScheduledTaskInfo",
        "$o = [ordered]@{instalado=$true; estado=[string]$t.State; resultado=$i.LastTaskResult;",
        "  ultima= if ($i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { $i.LastRunTime.ToString('o') } else { $null };",
        "  proxima= if ($i.NextRunTime) { $i.NextRunTime.ToString('o') } else { $null } }",
        "$o | ConvertTo-Json -Compress",
    ]))
    try:
        return {"disponivel": True, **json.loads(r.stdout.strip().splitlines()[-1])}
    except (ValueError, IndexError):
        return {"disponivel": True, "instalado": False, "erro": (r.stderr or r.stdout).strip()[:300]}


def instalar() -> dict:
    if not disponivel():
        raise RuntimeError("o Agendador de Tarefas só existe no Windows")
    r = _ps(script_instalar())
    if r.returncode != 0 or "ok" not in r.stdout:
        raise RuntimeError(f"não foi possível registrar a tarefa: {(r.stderr or r.stdout).strip()[:300]}")
    return estado()


def remover() -> dict:
    if not disponivel():
        return {"disponivel": False, "instalado": False}
    _ps(f"Unregister-ScheduledTask -TaskName {_q(NOME)} -TaskPath {_q(CAMINHO)} -Confirm:$false "
        "-ErrorAction SilentlyContinue; 'ok'")
    return estado()
