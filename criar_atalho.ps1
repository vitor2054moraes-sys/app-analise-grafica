# Analise Grafica - atalhos neste computador (Area de Trabalho e Menu Iniciar).
#
# O atalho abre o app SEM janela de terminal (pythonw) e o navegador em
# http://127.0.0.1:8765. Clicar de novo com o app aberto so reabre o navegador.
# Log do servidor: %LOCALAPPDATA%\AnaliseGrafica\logs\servidor.log (com rotacao). Nada disso vai para o git.
#
# Uso:     powershell -ExecutionPolicy Bypass -File .\criar_atalho.ps1
# Remover: powershell -ExecutionPolicy Bypass -File .\criar_atalho.ps1 -Remover

param([switch]$Remover)

$nome = "An$([char]0x00E1)lise Gr$([char]0x00E1)fica.lnk"   # "Análise Gráfica" com acento, sem depender da codificacao do arquivo
$pyw = Join-Path $env:USERPROFILE ".venvs\analise-grafica\Scripts\pythonw.exe"
$icone = Join-Path $PSScriptRoot "analisegrafica\recursos\analisegrafica.ico"
$pastas = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))

if (-not $Remover -and -not (Test-Path $pyw)) {
    Write-Host "Ambiente virtual nao encontrado em $pyw - rode .\instalar.ps1 antes."
    exit 1
}

$shell = New-Object -ComObject WScript.Shell
foreach ($pasta in $pastas) {
    $lnk = Join-Path $pasta $nome
    if ($Remover) {
        if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk; Write-Host "Removido: $lnk" }
        continue
    }
    $a = $shell.CreateShortcut($lnk)
    $a.TargetPath = $pyw
    $a.Arguments = "-m analisegrafica app"
    $a.WorkingDirectory = $PSScriptRoot
    $a.Description = "Analise Grafica - rastreador de capital (http://127.0.0.1:8765)"
    if (Test-Path $icone) { $a.IconLocation = "$icone,0" }
    $a.Save()
    Write-Host "Atalho criado: $lnk"
}
