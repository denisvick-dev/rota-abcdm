# Coloca o robo para rodar sozinho no login do Windows (modo automatico).
# Botao direito no arquivo -> "Executar com PowerShell".
$ErrorActionPreference = "Stop"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = (Get-Command python).Source }
$atalho = (New-Object -ComObject WScript.Shell).CreateShortcut(
    (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\Robo Base Diaria.lnk")
)
$atalho.TargetPath = $python
$atalho.Arguments = '"' + (Join-Path $pasta "robo.py") + '" --automatico --intervalo 300'
$atalho.WorkingDirectory = $pasta
$atalho.Description = "Copia a Base Diaria mais recente do OneDrive para o painel"
$atalho.Save()
Write-Host "Atalho criado em $($atalho.FullName)"
Write-Host "O robo confere a pasta a cada 5 minutos a partir do login do Windows."
Write-Host "Log: $pasta\data\base_diaria\robo_base_diaria.log"
