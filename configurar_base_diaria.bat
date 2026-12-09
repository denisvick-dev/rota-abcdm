@echo off
chcp 65001 >nul
setlocal
REM ==========================================================================
REM  Robo da Base Diaria - configuracao em um clique
REM
REM  Pasta configurada:
REM    C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária
REM
REM  O que faz:
REM    1. confere se a pasta existe e copia a planilha mais recente;
REM    2. grava a configuracao do painel (secrets.toml);
REM    3. cria a tarefa "Robo Base Diaria" no Agendador do Windows.
REM
REM  Uso: duplo clique neste arquivo.
REM       Para trocar a pasta/intervalo, use configurar_windows.ps1 -Pasta ...
REM ==========================================================================
set "PASTA=C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária"
cd /d "%~dp0"

echo ==========================================================
echo   Robo da Base Diaria
echo   Pasta: %PASTA%
echo ==========================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo ERRO: Python nao encontrado no PATH.
    echo Instale em https://python.org e marque "Add python.exe ao PATH".
    pause
    exit /b 1
)

if not exist "%PASTA%" (
    echo ERRO: a pasta nao foi encontrada:
    echo   %PASTA%
    echo Confira no Explorer se o OneDrive esta sincronizado.
    echo Se o caminho for outro, rode:
    echo   powershell -ExecutionPolicy Bypass -File configurar_windows.ps1 -Pasta "SEU CAMINHO"
    pause
    exit /b 1
)

echo [1/3] Copiando a planilha mais recente...
python robo.py --configurar --pasta "%PASTA%" --intervalo-painel 60
if errorlevel 1 (
    echo ERRO: o robo nao conseguiu copiar a base. Veja a mensagem acima.
    pause
    exit /b 1
)

echo.
echo [2/3] Criando a tarefa do Windows (roda no logon e a cada 30 minutos)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_tarefa_windows.ps1"
if errorlevel 1 (
    echo AVISO: nao foi possivel criar a tarefa automatica.
    echo O painel ainda puxa a base sozinho enquanto estiver aberto.
)

echo.
echo [3/3] Abrindo o painel...
echo A configuracao fica gravada em: %~dp0.streamlit\secrets.toml
echo Log do robo: %~dp0data\base_diaria\robo_base_diaria.log
echo.
start "" python -m streamlit run main.py
endlocal
pause
