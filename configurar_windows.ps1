# Configura o robô na máquina Windows de uma vez:
#   1. encontra o Python;
#   2. localiza a pasta real da Base Diária no OneDrive (ou usa -Pasta);
#   3. copia a planilha mais recente e grava a seção [robo] da secrets.toml;
#   4. cria a tarefa "Robô Base Diária" no Agendador do Windows.
#
# Uso (PowerShell):
#   .\configurar_windows.ps1
#   .\configurar_windows.ps1 -Pasta "D:\Base Diária" -IntervaloMinutos 15
#   .\configurar_windows.ps1 -SemTarefa        # só copia e configura o painel
#
# Se o Windows bloquear a execução de scripts:
#   powershell -ExecutionPolicy Bypass -File .\configurar_windows.ps1
param(
    [string]$Pasta = "",
    [string]$Destino = "",
    [int]$IntervaloMinutos = 30,
    [int]$IntervaloPainel = 60,
    [switch]$SemTarefa,
    [switch]$SemCopiar
)

$ErrorActionPreference = "Stop"
$pastaProjeto = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $pastaProjeto

function Escrever($texto, $cor = "White") { Write-Host $texto -ForegroundColor $cor }

# ---- 1. Python -----------------------------------------------------------------
$python = $null
foreach ($comando in @("python", "py", "python3")) {
    $encontrado = Get-Command $comando -ErrorAction SilentlyContinue
    if ($encontrado) {
        $candidato = $encontrado.Source
        try {
            & $candidato -c "import sys; print(sys.version_info[0])" *> $null
            if ($LASTEXITCODE -eq 0) { $python = $candidato; break }
        } catch { }
    }
}
if (-not $python) {
    # Instalações que costumam ficar fora do PATH.
    $candidatos = @(
        (Join-Path $LocalAppData "Programs\Python"),
        (Join-Path $env:ProgramFiles "Python"),
        (Join-Path $env:USERPROFILE "anaconda3"),
        (Join-Path $env:USERPROFILE "miniconda3"),
        (Join-Path $pastaProjeto ".venv\Scripts"),
        (Join-Path $pastaProjeto "venv\Scripts")
    )
    foreach ($base in $candidatos) {
        if ($python) { break }
        if (-not (Test-Path $base)) { continue }
        $exe = Join-Path $base "python.exe"
        if (Test-Path $exe) { $python = $exe; break }
        $achado = Get-ChildItem -Path $base -Directory -ErrorAction SilentlyContinue |
            Sort-Object Name -Descending |
            ForEach-Object { Join-Path $_.FullName "python.exe" } |
            Where-Object { Test-Path $_ } | Select-Object -First 1
        if ($achado) { $python = $achado }
    }
}
if (-not $python) {
    Escrever "ERRO: Python 3 não encontrado." "Red"
    Escrever "Instale em um comando:  winget install -e --id Python.Python.3.12" "Yellow"
    Escrever 'Ou em https://python.org marcando "Add python.exe ao PATH".' "Yellow"
    exit 1
}
$pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }
Escrever "Python: $python"

# ---- 2. Encontra a pasta da Base Diária -----------------------------------------
if (-not $Pasta) {
    $candidatos = @(
        "C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária",
        (Join-Path $env:USERPROFILE "OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária"),
        (Join-Path $env:USERPROFILE "OneDrive - TOTALE TECNOLOGIA\Desktop\Base Diária")
    )
    $pastaPadrao = $candidatos | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($pastaPadrao) {
        $Pasta = $pastaPadrao
    } else {
        Escrever "Nenhuma das pastas conhecidas existe; procurando no perfil..." "Yellow"
        Escrever "Procurando 'Base Diária' no perfil do usuário..." "Yellow"
        $achado = Get-ChildItem -Path $env:USERPROFILE -Directory -Recurse -Depth 4 -Filter "Base Diária" `
            -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($achado) { $Pasta = $achado.FullName }
    }
}
if (-not $Pasta -or -not (Test-Path $Pasta)) {
    Escrever "ERRO: não encontrei a pasta da Base Diária." "Red"
    Escrever 'Rode de novo informando o caminho real, por exemplo:' "Yellow"
    Escrever '  .\configurar_windows.ps1 -Pasta "C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária"' "Yellow"
    exit 1
}
Escrever "Pasta da Base Diária: $Pasta" "Green"

$planilhas = Get-ChildItem -Path $Pasta -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Extension -in ".csv", ".xlsx" -and -not $_.Name.StartsWith("~`$") }
if (-not $planilhas -and -not $SemCopiar) {
    Escrever "AVISO: a pasta não tem CSV/XLSX agora. A configuração será gravada mesmo assim." "Yellow"
}

# ---- 3. Copia e grava a configuração do painel ----------------------------------
$argumentos = @("robo.py", "--configurar", "--pasta", $Pasta, "--intervalo-painel", "$IntervaloPainel")
if ($Destino) { $argumentos += @("--destino", $Destino) }
if ($SemCopiar) { $argumentos += "--sem-copiar" }
Escrever "Configurando o robô e o painel..." "Cyan"
& $python @argumentos
if ($LASTEXITCODE -ne 0) {
    Escrever "ERRO: o robô não conseguiu configurar a pasta. Veja a mensagem acima." "Red"
    exit $LASTEXITCODE
}

# ---- 4. Tarefa agendada ---------------------------------------------------------
if (-not $SemTarefa) {
    $nomeTarefa = "Robô Base Diária"
    $argumentoTarefa = '"' + (Join-Path $pastaProjeto "robo.py") + '"'
    $acao = New-ScheduledTaskAction -Execute $pythonw -Argument $argumentoTarefa -WorkingDirectory $pastaProjeto
    $gatilhoLogon = New-ScheduledTaskTrigger -AtLogOn
    $gatilhoRepeticao = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes $IntervaloMinutos)
    $config = New-ScheduledTaskSettingsSet -StartWhenAvailable `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    Register-ScheduledTask -TaskName $nomeTarefa -Action $acao `
        -Trigger @($gatilhoLogon, $gatilhoRepeticao) -Settings $config `
        -Description "Copia a Base Diária mais recente do OneDrive para o painel" -Force | Out-Null
    Escrever "Tarefa '$nomeTarefa' criada: roda no logon e a cada $IntervaloMinutos minutos." "Green"
    Escrever "Para testar agora: Start-ScheduledTask -TaskName '$nomeTarefa'" "Gray"
    Escrever 'Para remover: Unregister-ScheduledTask -TaskName "Robô Base Diária" -Confirm:$false' "Gray"
}

Escrever ""
Escrever "Pronto. O painel agora carrega sozinho a base mais recente." "Green"
Escrever "Log do robô: $(Join-Path $pastaProjeto 'data\base_diaria\robo_base_diaria.log')" "Gray"
Escrever "Abra o painel com: python -m streamlit run main.py" "Gray"
