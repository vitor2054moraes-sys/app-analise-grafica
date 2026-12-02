# Abre o app Análise Gráfica no navegador (http://127.0.0.1:8765). Ctrl+C encerra.
# Uso:  powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
$py = Join-Path $env:USERPROFILE ".venvs\analise-grafica\Scripts\python.exe"
Set-Location $PSScriptRoot
if (-not (Test-Path (Join-Path $PSScriptRoot "web\dist\index.html"))) {
    Write-Host "Frontend não compilado: rodando npm run build em web\ ..."
    Push-Location web; npm install --no-audit --no-fund; npm run build; Pop-Location
}
& $py -m analisegrafica app
