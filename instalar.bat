@echo off
chcp 65001 >nul
title Instalar ASDAR Facturación
cd /d "%~dp0"
echo ============================================================
echo   Instalación de ASDAR Facturación
echo ============================================================

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] No se encontró Python. Instálelo desde python.org marcando "Add python.exe to PATH".
  pause & exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno virtual...
  python -m venv .venv || (echo [ERROR] No se pudo crear el entorno virtual & pause & exit /b 1)
)

echo Instalando librerías (puede tardar unos minutos)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo [ERROR] Falló la instalación de librerías & pause & exit /b 1)

if not exist ".env" (
  ".venv\Scripts\python.exe" scripts\configurar_env.py
  echo.
  echo  Escriba la clave del usuario asdar_app en DB_CLAVE, guarde y cierre el Bloc de notas.
  notepad .env
)

echo Aplicando migraciones de la base de datos...
".venv\Scripts\python.exe" scripts\migrar.py || (echo [ERROR] Revise los datos de la base en .env & pause & exit /b 1)

echo Creando acceso directo en el escritorio...
powershell -NoProfile -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\ASDAR Facturación.lnk');" ^
  "$s.TargetPath='%~dp0iniciar.bat'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%SystemRoot%\System32\shell32.dll,43'; $s.Save()"

echo.
echo ============================================================
echo   Listo. Abra "ASDAR Facturación" desde el escritorio.
echo ============================================================
pause
