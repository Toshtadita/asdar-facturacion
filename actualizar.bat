@echo off
chcp 65001 >nul
title Actualizar ASDAR Facturación
cd /d "%~dp0"
echo ============================================================
echo   Actualizar ASDAR Facturación
echo   Antes de seguir, CIERRE la ventana negra del programa.
echo ============================================================
pause

if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecute instalar.bat
  pause & exit /b 1
)
where git >nul 2>nul
if errorlevel 1 (
  echo [ERROR] No se encontró Git. Instálelo desde git-scm.com.
  pause & exit /b 1
)

echo 1/4 Copia de seguridad antes de actualizar...
".venv\Scripts\python.exe" scripts\respaldo.py || (echo [ERROR] No se pudo sacar el respaldo: no se actualizó nada. & pause & exit /b 1)

echo 2/4 Bajando la versión nueva...
git pull --ff-only || (echo [ERROR] No se pudo bajar la versión nueva. Tome una foto y envíela a soporte. & pause & exit /b 1)

echo 3/4 Instalando librerías nuevas (si hay)...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || (echo [ERROR] Falló la instalación de librerías & pause & exit /b 1)

echo 4/4 Actualizando la base de datos...
".venv\Scripts\python.exe" scripts\migrar.py || (echo [ERROR] Falló la actualización de la base. El respaldo quedó en datos\respaldos. & pause & exit /b 1)

echo.
echo ============================================================
echo   Listo. Abra "ASDAR Facturación" desde el escritorio.
echo ============================================================
pause
