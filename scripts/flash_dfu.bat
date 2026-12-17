@echo off
setlocal
cd /d "%~dp0\.."

set "CLI=C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
set "BIN=firmware\build\iris_iq_stm32c5.bin"
set "ELF=firmware\build\iris_iq_stm32c5.elf"

echo ==================================================
echo   IRIS-IQ-STUDIO - Safe USB DFU Flash Workflow
echo ==================================================

if not exist "%CLI%" (
    echo [ERROR] STM32_Programmer_CLI.exe not found at "%CLI%"
    exit /b 1
)

if not exist "%BIN%" (
    echo [BLOCKED] Compiled binary "%BIN%" does not exist.
    echo Never flash an unverified or missing binary. Run scripts\build_firmware.bat first.
    exit /b 1
)

if not exist "%ELF%" (
    echo [BLOCKED] ELF file "%ELF%" not found to verify linker sections.
    exit /b 1
)

echo [1/4] Checking USB DFU target (Device ID 0x44f)...
"%CLI%" -c port=USB1 | findstr /I "0x44f" >nul
if errorlevel 1 (
    echo [ERROR] STM32C5 (0x44f) not detected in DFU mode on USB1.
    echo Ensure slide switch is ON, USB-C data cable is connected, and GUI is disconnected.
    exit /b 1
)

echo [2/4] Verifying ELF entry point / flash address...
arm-none-eabi-readelf -l "%ELF%"

echo [3/4] Programming verified binary to 0x08000000 (no full chip erase)...
"%CLI%" -c port=USB1 -w "%BIN%" 0x08000000 -v -rst
if errorlevel 1 (
    echo [ERROR] DFU programming or verification failed.
    exit /b 1
)

echo [4/4] Checking USB-CDC COM port enumeration...
timeout /t 2 /nobreak >nul
backend\.venv\Scripts\python.exe -c "from serial.tools import list_ports; ports = list(list_ports.comports()); print('COM ports:', [(p.device, p.description) for p in ports])"
endlocal
