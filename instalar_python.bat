@echo off
chcp 65001 >nul
setlocal EnableExtensions
REM ==========================================================================
REM  Instala o Python 3 nesta maquina (sem precisar do site).
REM
REM  Usa o winget, que ja vem no Windows 10/11. Se o winget nao existir,
REM  abre a pagina de download oficial do Python.
REM ==========================================================================
echo ==========================================================
echo   Instalando o Python 3 para o painel ABCDM
echo ==========================================================
echo.

where winget >nul 2>nul
if errorlevel 1 (
    echo O winget nao esta disponivel nesta maquina.
    echo Vou abrir a pagina oficial de download do Python.
    echo Na instalacao, MARQUE a opcao "Add python.exe to PATH".
    start "" https://www.python.org/downloads/
    pause
    exit /b 1
)

echo Baixando e instalando o Python 3.12 ^(pode levar alguns minutos^)...
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements --silent
if errorlevel 1 (
    echo.
    echo Nao foi possivel instalar pelo winget.
    echo Baixe manualmente em https://www.python.org/downloads/
    echo e marque "Add python.exe to PATH" na primeira tela.
    start "" https://www.python.org/downloads/
    pause
    exit /b 1
)

echo.
echo Python instalado. Fechando esta janela para o PATH ser atualizado.
echo Abra o Explorer e de duplo clique em configurar_base_diaria.bat.
echo.
pause
endlocal
