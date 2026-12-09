# Cria a tarefa do Windows que roda o robo no logon e repete a cada 30 minutos.
# Botao direito no arquivo -> "Executar com PowerShell".
# Para outro intervalo, rode antes: $env:ROTA_INTERVALO_MIN = 15
# Para remover depois: Unregister-ScheduledTask -TaskName "Robo Base Diaria" -Confirm:$false
$ErrorActionPreference = "Stop"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pythonw) { $pythonw = (Get-Command python).Source }
$intervalo = if ($env:ROTA_INTERVALO_MIN) { [int]$env:ROTA_INTERVALO_MIN } else { 30 }
$argumento = '"' + (Join-Path $pasta 'robo.py') + '"'
$acao = New-ScheduledTaskAction -Execute $pythonw -Argument $argumento -WorkingDirectory $pasta
$logon = New-ScheduledTaskTrigger -AtLogOn
$repeticao = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $intervalo)
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName "Robo Base Diaria" -Action $acao -Trigger @($logon, $repeticao) `
    -Settings $config -Description "Copia a Base Diaria mais recente do OneDrive para o painel" -Force | Out-Null
Write-Host "Tarefa 'Robo Base Diaria' criada: roda no logon e a cada $intervalo minutos."
Write-Host "Log: $pasta\data\base_diaria\robo_base_diaria.log"
