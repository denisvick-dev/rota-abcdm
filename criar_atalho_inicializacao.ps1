# Cria o atalho do robo na pasta Iniciar do Windows.
# Assim ele roda sozinho sempre que o usuario entrar no computador.
$ErrorActionPreference = "Stop"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = (Get-Command python).Source }
$atalho = (New-Object -ComObject WScript.Shell).CreateShortcut(
    (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\Robo Base Diaria.lnk")
)
$atalho.TargetPath = $python
$atalho.Arguments = '"' + (Join-Path $pasta "robo.py") + '"'
$atalho.WorkingDirectory = $pasta
$atalho.Description = "Copia a Base Diaria mais recente do OneDrive para o painel"
$atalho.Save()
Write-Host "Atalho criado em $($atalho.FullName)"
Write-Host "O robo roda automaticamente a cada login do Windows."
