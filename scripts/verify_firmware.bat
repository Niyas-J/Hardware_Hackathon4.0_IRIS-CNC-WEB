@echo off
setlocal
cd /d "%~dp0\.."

set "CLI=C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"

echo ==================================================
echo   IRIS-IQ-STUDIO - STM32C5 DFU ^& USB-CDC Verify
echo ==================================================

if exist "%CLI%" (
    echo [1/2] Checking DFU / ST-Link / UART interfaces...
    "%CLI%" -l
    echo.
    "%CLI%" -c port=USB1
) else (
    echo [WARN] STM32_Programmer_CLI.exe not found.
)

echo.
echo [2/2] Scanning Windows COM ports via pyserial...
backend\.venv\Scripts\python.exe -c "from serial.tools import list_ports; ports = list(list_ports.comports()); print('Detected COM ports:', [(p.device, p.description, hex(p.vid) if p.vid else None) for p in ports])"
endlocal
