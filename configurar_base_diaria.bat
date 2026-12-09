@echo off
chcp 65001 >nul
setlocal EnableExtensions
REM ==========================================================================
REM  Robo da Base Diaria - configuracao em um clique
REM
REM  Pasta configurada:
REM    C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária
REM
REM  O que faz:
REM    1. localiza o Python (PATH, launcher py, pasta do usuario, Anaconda, venv);
REM    2. confere a pasta e copia a planilha mais recente;
REM    3. grava a configuracao do painel (secrets.toml);
REM    4. cria a tarefa "Robo Base Diaria" no Agendador do Windows.
REM
REM  Uso: duplo clique neste arquivo.
REM       Se o Python estiver em outro lugar: configurar_base_diaria.bat "C:\caminho\python.exe"
REM ==========================================================================
set "PASTA=C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária"
cd /d "%~dp0"

echo ==========================================================
echo   Robo da Base Diaria
echo   Pasta: %PASTA%
echo ==========================================================
echo.

REM ---- 1. Encontra o Python --------------------------------------------------
set "PY="
if not "%~1"=="" if exist "%~1" set "PY=%~1"

if not defined PY (
    REM 1a. python do PATH - testando de verdade (a Store cria um python falso)
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PY (
            "%%P" -c "import sys" >nul 2>nul && set "PY=%%P"
        )
    )
    if defined PY echo Python encontrado no PATH: %PY%
)

if not defined PY (
    REM 1b. launcher oficial "py"
    for /f "delims=" %%P in ('where py 2^>nul') do (
        if not defined PY (
            "%%P" -3 -c "import sys" >nul 2>nul && set "PY=%%P"
        )
    )
    if defined PY echo Python encontrado pelo launcher: %PY%
)

if not defined PY (
    REM 1c. instalacoes comuns no perfil do usuario e em Program Files
    for %%V in (313 312 311 310 39) do (
        if not defined PY (
            if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
                set "PY=%LocalAppData%\Programs\Python\Python%%V\python.exe"
            )
        )
        if not defined PY (
            if exist "%ProgramFiles%\Python%%V\python.exe" (
                set "PY=%ProgramFiles%\Python%%V\python.exe"
            )
        )
    )
    if defined PY echo Python encontrado na instalacao: %PY%
)

if not defined PY (
    REM 1d. Anaconda / Miniconda
    for %%C in (
        "%USERPROFILE%\anaconda3\python.exe"
        "%USERPROFILE%\miniconda3\python.exe"
        "%ProgramData%\anaconda3\python.exe"
        "%ProgramData%\miniconda3\python.exe"
    ) do (
        if not defined PY if exist %%C set "PY=%%C"
    )
    if defined PY echo Python encontrado no Anaconda: %PY%
)

if not defined PY (
    REM 1e. ambiente virtual do proprio projeto (.venv\Scripts\python.exe)
    if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
    if not defined PY if exist "%~dp0venv\Scripts\python.exe" set "PY=%~dp0venv\Scripts\python.exe"
    if defined PY echo Python encontrado no ambiente virtual: %PY%
)

if not defined PY (
    echo ==========================================================
    echo   ERRO: Python nao encontrado nesta maquina.
    echo ==========================================================
    echo.
    echo Opcao 1 - instalar em 1 comando ^(recomendado^):
    echo    winget install -e --id Python.Python.3.12
    echo    Feche e abra o Prompt/Explorer de novo e rode este .bat outra vez.
    echo.
    echo Opcao 2 - instalar pelo site:
    echo    https://www.python.org/downloads/
    echo    Na primeira tela marque "Add python.exe to PATH" antes de "Install Now".
    echo.
    echo Opcao 3 - se o Python ja esta instalado em outro lugar:
    echo    configurar_base_diaria.bat "C:\caminho\python.exe"
    echo.
    pause
    exit /b 1
)

REM Instalar as bibliotecas do painel, se faltarem.
"%PY%" -c "import streamlit, pandas, pydeck, openpyxl" >nul 2>nul
if errorlevel 1 (
    echo.
    echo [0/3] Instalando as bibliotecas do painel ^(pode levar alguns minutos^)...
    "%PY%" -m pip install --upgrade pip >nul 2>nul
    "%PY%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo ERRO: nao foi possivel instalar as bibliotecas do painel.
        echo Rode manualmente:  "%PY%" -m pip install -r requirements.txt
        pause
        exit /b 1
    )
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

echo.
echo [1/3] Copiando a planilha mais recente...
"%PY%" robo.py --configurar --pasta "%PASTA%" --intervalo-painel 60
if errorlevel 1 (
    echo ERRO: o robo nao conseguiu copiar a base. Veja a mensagem acima.
    pause
    exit /b 1
)

echo.
echo [2/3] Criando a tarefa do Windows (roda no logon e a cada 30 minutos)...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "& { $p = '%PY%'; $proj = '%~dp0'; $script = Join-Path $proj 'instalar_tarefa_windows.ps1'; & $script -Python $p }"
if errorlevel 1 (
    echo AVISO: nao foi possivel criar a tarefa automatica.
    echo O painel ainda puxa a base sozinho enquanto estiver aberto.
)

echo.
echo [3/3] Abrindo o painel...
echo A configuracao fica gravada em: %~dp0.streamlit\secrets.toml
echo Log do robo: %~dp0data\base_diaria\robo_base_diaria.log
echo.
start "" "%PY%" -m streamlit run main.py
endlocal
pause
