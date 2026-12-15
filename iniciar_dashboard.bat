@echo off
chcp 65001 >nul
cd /d "%~dp0"
set STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

echo ========================================================================
echo   Observatorio Presupuestario CUECH (2025-2026 y Proyeccion 2027)
echo ========================================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] No se encontro Python en este equipo.
    echo Instala Python 3.10 o superior desde https://www.python.org/downloads/
    echo (marca la casilla "Add python.exe to PATH") y vuelve a abrir este archivo.
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Primera ejecucion: creando entorno virtual y descargando librerias...
    python -m venv .venv
    if errorlevel 1 (
        echo [AVISO] No se pudo crear .venv; intentando instalar en el Python del sistema...
        python -m pip install -r requirements.txt
        python -m streamlit run 05_dashboard/app.py
        pause
        exit /b 0
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Fallo la instalacion de dependencias. Revisa tu conexion a internet.
        pause
        exit /b 1
    )
)

echo [2/2] Iniciando dashboard en http://localhost:8501 ...
echo       (Cierra esta ventana cuando termines de usarlo.)
echo.
".venv\Scripts\python.exe" -m streamlit run 05_dashboard/app.py
pause
