# Cria a tarefa do Windows que roda o robo no logon e repete a cada 30 minutos.
# Aceita -Python "C:\caminho\pythonw.exe" quando o Python não está no PATH.
# Botao direito no arquivo -> "Executar com PowerShell".
# Para outro intervalo, rode antes: $env:ROTA_INTERVALO_MIN = 15
# Para remover depois: Unregister-ScheduledTask -TaskName "Robô Base Diária" -Confirm:$false
param([string]$Python = "")
$ErrorActionPreference = "Stop"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($Python -and (Test-Path $Python)) {
    # Usa o mesmo Python que o robô encontrou, com pythonw para rodar sem janela.
    $pythonw = Join-Path (Split-Path -Parent $Python) "pythonw.exe"
    if (-not (Test-Path $pythonw)) { $pythonw = $Python }
} else {
    $pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
    if (-not $pythonw) { $pythonw = (Get-Command python -ErrorAction SilentlyContinue).Source }
}
if (-not $pythonw) {
    Write-Host "ERRO: Python nao encontrado. Rode configurar_base_diaria.bat ou passe -Python." -ForegroundColor Red
    exit 1
}
$intervalo = if ($env:ROTA_INTERVALO_MIN) { [int]$env:ROTA_INTERVALO_MIN } else { 30 }
$argumento = '"' + (Join-Path $pasta 'robo.py') + '"'
$acao = New-ScheduledTaskAction -Execute $pythonw -Argument $argumento -WorkingDirectory $pasta
$logon = New-ScheduledTaskTrigger -AtLogOn
$repeticao = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $intervalo)
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName "Robô Base Diária" -Action $acao -Trigger @($logon, $repeticao) `
    -Settings $config -Description "Copia a Base Diaria mais recente do OneDrive para o painel" -Force | Out-Null
Write-Host "Tarefa 'Robô Base Diária' criada: roda no logon e a cada $intervalo minutos."
Write-Host "Log: $pasta\data\base_diaria\robo_base_diaria.log"
