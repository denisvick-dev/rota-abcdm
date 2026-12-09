@echo off
REM Deixa o robo rodando em segundo plano: confere a pasta a cada 5 minutos
REM e copia a base assim que aparecer uma planilha mais nova.
REM Para iniciar com o Windows, use criar_atalho_inicializacao.ps1.
cd /d "%~dp0"
if not exist "data\base_diaria" mkdir "data\base_diaria"
start "Robo Base Diaria" /min pythonw robo.py --automatico --intervalo 300
