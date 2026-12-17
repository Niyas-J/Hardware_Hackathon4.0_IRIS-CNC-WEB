@echo off
setlocal
cd /d "%~dp0\.."

echo ==================================================
echo   SHEETIQ Studio - Local Offline Startup (Stage 1)
echo ==================================================

if not exist "backend\.venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at backend\.venv
    echo Please run setup commands in README.md first.
    pause
    exit /b 1
)

if not exist "frontend\node_modules" (
    echo [ERROR] Frontend dependencies not found in frontend\node_modules
    echo Please run: cd frontend ^&^& npm install
    pause
    exit /b 1
)

echo Starting SHEETIQ Backend (FastAPI on http://127.0.0.1:8000)...
start "SHEETIQ-Backend" cmd /k "cd /d "%cd%\backend" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

timeout /t 2 /nobreak >nul

echo Starting SHEETIQ Studio Frontend (Vite on http://127.0.0.1:5173)...
start "SHEETIQ-Frontend" cmd /k "cd /d "%cd%\frontend" && npm run dev"

timeout /t 3 /nobreak >nul

echo Opening SHEETIQ Studio in default browser...
start "" "http://127.0.0.1:5173"

echo.
echo Both services are starting. Use scripts\stop.bat to stop them.
endlocal
