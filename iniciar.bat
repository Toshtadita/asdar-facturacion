@echo off
chcp 65001 >nul
title ASDAR Facturación - no cierre esta ventana
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecute instalar.bat
  pause & exit /b 1
)
".venv\Scripts\python.exe" iniciar.py %*
