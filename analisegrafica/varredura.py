"""Varredura de segurança do código com três ferramentas abertas do GitHub
(ISO 27002 8.8 vulnerabilidades técnicas, 8.25–8.29 desenvolvimento e testes seguros):

- gitleaks (github.com/gitleaks/gitleaks) — segredos no histórico do git e nos arquivos;
- Semgrep   (github.com/semgrep/semgrep)   — análise estática (Python, TypeScript/React, OWASP Top 10);
- Trivy     (github.com/aquasecurity/trivy) — dependências vulneráveis (Python e npm), segredos, configuração.

As ferramentas ficam FORA do projeto e do git (`%USERPROFILE%\\.ferramentas-seguranca`, venv
próprio para o Semgrep), em versões FIXAS e com SHA-256 conferido na instalação — nada é baixado
"na última versão" (lição do ataque à cadeia de suprimentos do Trivy em 2026). Nenhum código do
projeto é enviado: o Semgrep roda com `--metrics=off` e só baixa as regras; o Trivy só baixa a base
de vulnerabilidades; o gitleaks é local e mascara o que achar (`--redact`).

    python -m analisegrafica varredura            # instala o que faltar, roda as três, grava o relatório
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from .config import RAIZ

# caminhos FIXOS: uma variável de ambiente não pode redirecionar qual executável roda
PASTA = Path.home() / ".ferramentas-seguranca"
BINARIOS = {
    # nome: (versão, arquivo, sha256 conferido em 16/11/2026, url base)
    "gitleaks": ("8.30.1", "gitleaks_8.30.1_windows_x64.zip",
                 "d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e",
                 "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1"),
    "trivy": ("0.76.1", "trivy_0.76.1_windows-64bit.zip",
              "1051f49cb22d5284f43425f72aad9cda63ca12ceb92e7caa06903490c82dc9bf",
              "https://github.com/aquasecurity/trivy/releases/download/v0.76.1"),
}
SEMGREP_VERSAO = "1.182.1"
SEMGREP_VENV = Path.home() / ".venvs" / "semgrep"
SEMGREP_REGRAS = ("p/python", "p/typescript", "p/react", "p/owasp-top-ten", "p/secrets")
FORA = ("web/node_modules", "web/dist", "referencias", "dados_cache", "dados_app", "saida",
        "graphify-out")  # cache do graphify: hashes de arquivo que o gitleaks confunde com chave (sessão 12)
ULTIMO = RAIZ / "saida" / "varredura_codigo.json"


def executavel(nome: str) -> Path:
    if nome == "semgrep":
        return SEMGREP_VENV / "Scripts" / "semgrep.exe"
    versao = BINARIOS[nome][0]
    return PASTA / f"{nome}-{versao}" / "bin" / f"{nome}.exe"


def instalar(log=print) -> None:
    for nome, (versao, arquivo, sha, base) in BINARIOS.items():
        if executavel(nome).exists():
            continue
        destino = PASTA / f"{nome}-{versao}"
        (destino / "download").mkdir(parents=True, exist_ok=True)
        zipado = destino / "download" / arquivo
        log(f"baixando {nome} {versao}…")
        urllib.request.urlretrieve(f"{base}/{arquivo}", zipado)  # nosemgrep: dynamic-urllib-use-detected
        obtido = hashlib.sha256(zipado.read_bytes()).hexdigest()
        if obtido != sha:
            zipado.unlink()
            raise RuntimeError(f"{nome}: SHA-256 não confere ({obtido}) — download recusado")
        with zipfile.ZipFile(zipado) as z:
            z.extractall(destino / "bin")
    if not executavel("semgrep").exists():
        log(f"instalando Semgrep {SEMGREP_VERSAO} num ambiente próprio…")
        subprocess.run([sys.executable, "-m", "venv", str(SEMGREP_VENV)], check=True)
        subprocess.run([str(SEMGREP_VENV / "Scripts" / "python.exe"), "-m", "pip", "install", "-q",
                        f"semgrep=={SEMGREP_VERSAO}"], check=True)


def _rodar(cmd: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    amb = dict(os.environ, PYTHONUTF8="1", SEMGREP_SEND_METRICS="off")
    return subprocess.run(cmd, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=amb)


def _gitleaks(tmp: Path) -> dict:
    exe = executavel("gitleaks")
    achados = []
    for modo in ("git", "dir"):
        saida = tmp / f"gitleaks_{modo}.json"
        _rodar([str(exe), modo, ".", "--redact", "--no-banner", "--exit-code", "0", "--report-format", "json",
                "--report-path", str(saida)])
        for x in json.loads(saida.read_text(encoding="utf-8") or "[]") if saida.exists() else []:
            if modo == "dir" and x.get("File", "").replace("\\", "/").startswith(FORA):
                continue
            achados.append({"severidade": "ALTA", "regra": x.get("RuleID"), "arquivo": x.get("File"),
                            "linha": x.get("StartLine"), "onde": "histórico" if modo == "git" else "arquivos",
                            "commit": (x.get("Commit") or "")[:8], "descricao": x.get("Description", "")})
    return {"versao": BINARIOS["gitleaks"][0], "achados": achados}


def _semgrep(tmp: Path) -> dict:
    saida = tmp / "semgrep.json"
    cmd = [str(executavel("semgrep")), "scan", "--metrics=off", "--quiet", "--json", "--output", str(saida)]
    for r in SEMGREP_REGRAS:
        cmd += ["--config", r]
    for f in FORA:
        cmd += ["--exclude", f]
    _rodar(cmd + ["."])
    d = json.loads(saida.read_text(encoding="utf-8")) if saida.exists() else {"results": [], "errors": []}
    mapa = {"ERROR": "ALTA", "WARNING": "MÉDIA", "INFO": "BAIXA"}
    achados = [{"severidade": mapa.get(x["extra"].get("severity"), "BAIXA"), "regra": x["check_id"].split(".")[-1],
                "arquivo": x["path"], "linha": x["start"]["line"], "descricao": x["extra"].get("message", "")[:300]}
               for x in d.get("results", [])]
    erros = [e for e in d.get("errors", []) if e.get("level") == "error"]
    return {"versao": SEMGREP_VERSAO, "regras": list(SEMGREP_REGRAS), "achados": achados, "erros": len(erros)}


def _trivy(tmp: Path) -> dict:
    saida = tmp / "trivy.json"
    cmd = [str(executavel("trivy")), "fs", "--quiet", "--scanners", "vuln,secret,misconfig",
           "--file-patterns", r"pip:requirements.*\.txt", "--format", "json", "--output", str(saida)]
    for f in FORA:
        cmd += ["--skip-dirs", f]
    _rodar(cmd + ["."])
    d = json.loads(saida.read_text(encoding="utf-8")) if saida.exists() else {}
    mapa = {"CRITICAL": "CRÍTICA", "HIGH": "ALTA", "MEDIUM": "MÉDIA", "LOW": "BAIXA", "UNKNOWN": "BAIXA"}
    achados, alvos = [], []
    for r in d.get("Results", []):
        alvos.append(r["Target"])
        for v in r.get("Vulnerabilities") or []:
            achados.append({"severidade": mapa.get(v["Severity"], "BAIXA"), "regra": v["VulnerabilityID"],
                            "arquivo": r["Target"], "pacote": f"{v['PkgName']} {v['InstalledVersion']}",
                            "correcao": v.get("FixedVersion"), "descricao": (v.get("Title") or "")[:200]})
        for s in r.get("Secrets") or []:
            achados.append({"severidade": "ALTA", "regra": s["RuleID"], "arquivo": r["Target"],
                            "linha": s.get("StartLine"), "descricao": "segredo no arquivo"})
        for m in r.get("Misconfigurations") or []:
            if m.get("Status") == "FAIL":
                achados.append({"severidade": mapa.get(m["Severity"], "BAIXA"), "regra": m["ID"],
                                "arquivo": r["Target"], "descricao": m.get("Title", "")})
    return {"versao": BINARIOS["trivy"][0], "alvos": alvos, "achados": achados}


def rodar(log=print) -> dict:
    instalar(log)
    inicio = datetime.now()
    resultado: dict = {"quando": inicio.isoformat(timespec="seconds"), "ferramentas": {}}
    with tempfile.TemporaryDirectory(prefix="analisegrafica-varredura-") as t:
        for nome, f in (("gitleaks", _gitleaks), ("semgrep", _semgrep), ("trivy", _trivy)):
            log(f"rodando {nome}…")
            try:
                resultado["ferramentas"][nome] = {"ok": True, **f(Path(t))}
            except Exception as e:  # noqa: BLE001 — uma ferramenta fora não derruba as outras
                resultado["ferramentas"][nome] = {"ok": False, "erro": f"{type(e).__name__}: {e}"[:300], "achados": []}
    todos = [a for f in resultado["ferramentas"].values() for a in f["achados"]]
    resultado["resumo"] = {s: sum(a["severidade"] == s for a in todos) for s in ("CRÍTICA", "ALTA", "MÉDIA", "BAIXA")}
    resultado["duracao_s"] = round((datetime.now() - inicio).total_seconds())
    ULTIMO.parent.mkdir(exist_ok=True)
    ULTIMO.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    relatorio(resultado)
    return resultado


def relatorio(r: dict) -> Path:
    dia = r["quando"][:10]
    linhas = [f"# Varredura de segurança do código — {dia}", "",
              "Ferramentas: " + ", ".join(f"{n} {f.get('versao', '')}" for n, f in r["ferramentas"].items()), "",
              "| Severidade | Quantidade |", "|---|---|"]
    linhas += [f"| {s} | {n} |" for s, n in r["resumo"].items()]
    for nome, f in r["ferramentas"].items():
        linhas += ["", f"## {nome}", ""]
        if not f.get("ok"):
            linhas.append(f"Não rodou: {f.get('erro')}")
            continue
        if not f["achados"]:
            linhas.append("Nenhum achado.")
        for a in f["achados"]:
            onde = f"{a.get('arquivo', '')}{':' + str(a['linha']) if a.get('linha') else ''}"
            extra = f" — {a['pacote']} → {a.get('correcao') or 'sem correção'}" if a.get("pacote") else ""
            linhas.append(f"- **{a['severidade']}** `{a['regra']}` {onde}{extra}: {a.get('descricao', '')}")
    destino = RAIZ / "saida" / f"varredura_codigo_{dia}.md"
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return destino


def ultimo() -> dict | None:
    return json.loads(ULTIMO.read_text(encoding="utf-8")) if ULTIMO.exists() else None


class _Tarefa:
    """Roda em segundo plano para a tela do administrador (uma de cada vez)."""

    def __init__(self) -> None:
        self.trava = threading.Lock()
        self.estado = {"status": "parado", "etapa": "", "erro": None}

    def iniciar(self) -> dict:
        if not self.trava.acquire(blocking=False):
            return dict(self.estado)

        def trabalho():
            try:
                self.estado.update(status="rodando", erro=None)
                rodar(log=lambda m: self.estado.update(etapa=m))
                self.estado.update(status="pronto", etapa="")
            except Exception as e:  # noqa: BLE001
                self.estado.update(status="erro", erro=f"{type(e).__name__}: {e}"[:300])
            finally:
                self.trava.release()

        self.estado.update(status="rodando", etapa="começando…")
        threading.Thread(target=trabalho, daemon=True, name="varredura").start()
        return dict(self.estado)


TAREFA = _Tarefa()


def disponivel() -> dict:
    return {n: executavel(n).exists() for n in ("gitleaks", "semgrep", "trivy")} | {
        "pasta": "%USERPROFILE%\\.ferramentas-seguranca", "git": shutil.which("git") is not None}
