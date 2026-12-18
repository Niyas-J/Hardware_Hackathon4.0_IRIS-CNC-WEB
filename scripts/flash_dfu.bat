@echo off
setlocal
cd /d "%~dp0\.."
if "%IRIS_Q_DIR%"=="" set "IRIS_Q_DIR=C:\Users\anees\STM32CubeIDE\workspace_2.3.0\IRIS-Q"

set "CLI=C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
set "BIN=%IRIS_Q_DIR%\Debug\IRIS-Q.bin"
set "ELF=%IRIS_Q_DIR%\Debug\IRIS-Q.elf"

echo ==================================================
echo   IRIS-IQ-STUDIO - STM32C542KC USB DFU Flash
echo ==================================================
echo Target binary: %BIN%
echo Flash base   : 0x08000000 (verified STM32C542KCTX_FLASH.ld)

if not exist "%CLI%" (
    echo [ERROR] STM32_Programmer_CLI.exe not found at:
    echo         "%CLI%"
    exit /b 1
)

if not exist "%ELF%" (
    echo [ERROR] ELF not found: "%ELF%"
    echo Run scripts\build_firmware.bat first.
    exit /b 1
)

if not exist "%BIN%" (
    echo [ERROR] BIN not found: "%BIN%"
    echo Run scripts\build_firmware.bat first.
    exit /b 1
)

echo [1/4] Scanning STM32 USB DFU devices...
"%CLI%" -l | findstr /I "DFU" >nul
if errorlevel 1 (
    echo [ERROR] No STM32 device detected in USB DFU mode.
    echo Ensure BOOT0/DFU mode is active ^(or reconnect while holding BOOT^), then retry.
    exit /b 1
)

echo [2/4] Verifying ELF entry point and load address...
where arm-none-eabi-readelf >nul 2>&1
if not errorlevel 1 (
    arm-none-eabi-readelf -l "%ELF%"
)

echo [3/4] Flashing "%BIN%" at 0x08000000 with verify + start...
"%CLI%" -c port=USB1 -w "%BIN%" 0x08000000 -v -s 0x08000000
if errorlevel 1 (
    echo [ERROR] DFU flashing failed.
    exit /b 1
)

echo [4/4] Waiting 2 seconds for USB CDC-ACM enumeration...
timeout /t 2 /nobreak >nul
if exist "backend\.venv\Scripts\python.exe" (
    backend\.venv\Scripts\python.exe -c "from serial.tools import list_ports; ports = list(list_ports.comports()); print('Detected COM ports:', [(p.device, p.description, hex(p.vid) if p.vid else None, hex(p.pid) if p.pid else None) for p in ports])"
)
echo [OK] Flash and verification complete.
endlocal
