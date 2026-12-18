@echo off
setlocal
cd /d "%~dp0\.."

echo ==================================================
echo   IRIS-IQ-STUDIO - GLYPH-2040 UF2 Flash & Check
echo ==================================================
backend\.venv\Scripts\python.exe -c "from app.firmware_manager import flash_rp2040_uf2; res = flash_rp2040_uf2(log_cb=print); print(res.model_dump_json(indent=2)); raise SystemExit(0 if res.ok else 1)"
if errorlevel 1 exit /b 1

timeout /t 2 /nobreak >nul
backend\.venv\Scripts\python.exe -c "from serial.tools import list_ports; print('Detected COM ports:', [(p.device, p.description, hex(p.vid) if p.vid else None, hex(p.pid) if p.pid else None) for p in list_ports.comports()])"
endlocal
