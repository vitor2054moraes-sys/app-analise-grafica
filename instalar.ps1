# Análise Gráfica — instalação (Windows / PowerShell)
#
# O ambiente virtual fica num caminho CURTO (C:\Users\<você>\.venvs\analise-grafica)
# porque, numa pasta muito funda, o Windows estoura o limite de 260 caracteres
# de caminho e algumas bibliotecas (ruptures) falham ao carregar DLLs.
#
# Uso:  powershell -ExecutionPolicy Bypass -File .\instalar.ps1

$venv = Join-Path $env:USERPROFILE ".venvs\analise-grafica"
if (-not (Test-Path $venv)) {
    Write-Host "Criando ambiente virtual em $venv ..."
    py -3.12 -m venv $venv
}
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")

# frontend (React + Vite): precisa do Node.js 18+
$web = Join-Path $PSScriptRoot "web"
Push-Location $web
npm install --no-audit --no-fund
npm run build
Pop-Location

# guarda de privacidade em todo commit (regra: nunca dados privados no git)
git -C $PSScriptRoot config core.hooksPath .githooks 2>$null

# Dados deste computador (contas, .env, backups, logs) ficam em %LOCALAPPDATA%\AnaliseGrafica: fora do git
# e fora do OneDrive. A identificacao da SEC e as chaves sao informadas pelo app (Seguranca ->
# Configuracao deste computador), nao num arquivo da pasta do projeto.
# atalho na Area de Trabalho e no Menu Iniciar (abre sem janela de terminal)
& (Join-Path $PSScriptRoot "criar_atalho.ps1")

Write-Host ""
Write-Host "Pronto. Para abrir o app: atalho na Area de Trabalho, ou .\iniciar.ps1 (com o log no terminal)"
Write-Host "Linha de comando:          & '$py' -m analisegrafica analisar NVDA  |  varrer  |  validar"
Write-Host "Testes:                    & '$py' -m pytest -q"
