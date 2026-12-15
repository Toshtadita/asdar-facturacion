@echo off
chcp 65001 >nul
title ASDAR Facturación - DEMOSTRACIÓN (datos inventados)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecute instalar.bat
  pause & exit /b 1
)
rem Usa la base de demostración y otro puerto, para no tocar la base real
set DB_NOMBRE=asdar_demo
set PUERTO=8001
rem Carpeta propia para fotos, logo y QR de la demo (la de la oficina es datos\)
set CARPETA_DATOS=%~dp0datos_demo
echo.
echo   MODO DEMOSTRACION: base asdar_demo, datos inventados, archivos en datos_demo\.
echo   Usuario: admin   Contraseña: asdar2026
echo   Oficina: oficina   Lectores del celular: lector1, lector2 (misma contraseña)
echo.
".venv\Scripts\python.exe" iniciar.py %*
