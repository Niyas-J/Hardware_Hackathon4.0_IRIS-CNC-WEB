@echo off
setlocal
cd /d "%~dp0\.."

set "CLI=C:\Users\anees\AppData\Local\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
set "CFG=C:\Users\anees\.arduinoIDE\arduino-cli.yaml"
set "SKETCH=firmware\rp2040\iris_iq_rp2040"
set "OUT=firmware\rp2040\bin"
set "FQBN=rp2040:rp2040:pcbcupid_glyph_2040"

echo ==================================================
echo   IRIS-IQ-STUDIO - GLYPH-2040 (RP2040) Build
echo ==================================================

if not exist "%CLI%" (
    echo [ERROR] arduino-cli.exe not found at "%CLI%".
    exit /b 1
)

if not exist "%SKETCH%\iris_iq_rp2040.ino" (
    echo [ERROR] Sketch not found at "%SKETCH%\iris_iq_rp2040.ino".
    exit /b 1
)

if not exist "%OUT%" mkdir "%OUT%"

echo Compiling %SKETCH% for %FQBN%...
"%CLI%" --config-file "%CFG%" compile --fqbn "%FQBN%" --output-dir "%OUT%" "%SKETCH%"
if errorlevel 1 (
    echo [ERROR] RP2040 build failed.
    exit /b 1
)

echo.
echo [OK] Build artifacts in %OUT%:
dir /b "%OUT%"
endlocal
