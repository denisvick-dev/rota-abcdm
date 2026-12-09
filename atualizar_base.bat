@echo off
REM Copia a planilha mais recente da pasta Base Diaria do OneDrive.
REM Sem janela: agende este arquivo no Agendador de Tarefas do Windows
REM (ou use instalar_tarefa_windows.ps1 para criar a tarefa automaticamente).
cd /d "%~dp0"
pythonw robo.py
if errorlevel 1 python robo.py
