@echo off
setlocal
cd /d "%~dp0\.."
if "%IRIS_Q_DIR%"=="" set "IRIS_Q_DIR=C:\Users\anees\STM32CubeIDE\workspace_2.3.0\IRIS-Q"

set "CLI=C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
set "ELF=%IRIS_Q_DIR%\Debug\IRIS-Q.elf"
set "BIN=%IRIS_Q_DIR%\Debug\IRIS-Q.bin"

echo ==================================================
echo   IRIS-IQ-STUDIO - STM32C5 Firmware ^& USB Verify
echo ==================================================

echo [1/3] Checking built ELF/BIN artifacts...
if exist "%ELF%" (
    echo   ELF: %ELF%
    where arm-none-eabi-size >nul 2>&1
    if not errorlevel 1 arm-none-eabi-size "%ELF%"
) else (
    echo   [WARN] ELF missing: %ELF%
)
if exist "%BIN%" (
    echo   BIN: %BIN%
) else (
    echo   [WARN] BIN missing: %BIN%
)

echo.
echo [2/3] Checking DFU / ST-Link / UART interfaces...
if exist "%CLI%" (
    "%CLI%" -l
    echo.
    "%CLI%" -c port=USB1
) else (
    echo [WARN] STM32_Programmer_CLI.exe not found.
)

echo.
echo [3/3] Scanning Windows COM ports via pyserial...
if exist "backend\.venv\Scripts\python.exe" (
    backend\.venv\Scripts\python.exe -c "from serial.tools import list_ports; ports = list(list_ports.comports()); print('Detected COM ports:', [(p.device, p.description, hex(p.vid) if p.vid else None, hex(p.pid) if p.pid else None) for p in ports])"
) else (
    echo [WARN] backend\.venv\Scripts\python.exe not found.
)
endlocal
