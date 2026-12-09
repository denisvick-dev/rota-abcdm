@echo off
REM Copia a planilha mais recente da pasta Base Diaria do OneDrive.
REM Agende este arquivo no Agendador de Tarefas do Windows.
cd /d "%~dp0"
python robo.py %*
if errorlevel 1 pause
