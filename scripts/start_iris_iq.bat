@echo off
setlocal
cd /d "%~dp0\.."

echo ==================================================
echo   IRIS-IQ-STUDIO - Local Startup
echo ==================================================

if not exist "backend\.venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment missing at backend\.venv
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [ERROR] Frontend dependencies missing in frontend\node_modules
    pause
    exit /b 1
)

echo Starting IRIS-IQ-STUDIO Backend (FastAPI + USB Bridge on http://127.0.0.1:8000)...
start "IRIS-IQ-Backend" cmd /k "cd /d "%cd%\backend" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

timeout /t 2 /nobreak >nul

echo Starting IRIS-IQ-STUDIO Frontend (Vite on http://127.0.0.1:5173)...
start "IRIS-IQ-Frontend" cmd /k "cd /d "%cd%\frontend" && npm run dev"

timeout /t 3 /nobreak >nul

echo Opening IRIS-IQ-STUDIO in default browser...
start "" "http://127.0.0.1:5173"

echo.
echo Use scripts\stop_iris_iq.bat to stop both services.
endlocal
