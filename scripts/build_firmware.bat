@echo off
setlocal
cd /d "%~dp0\.."

echo ==================================================
echo   IRIS-IQ-STUDIO - STM32C5 Firmware Build
echo ==================================================

if not exist "firmware\CMakeLists.txt" (
    echo [BLOCKED] firmware\CMakeLists.txt not found yet.
    echo Copy STM32CubeC5 SDK into firmware\sdk\ and confirm exact MCU part number,
    echo USB clock configuration, and verified GLYPH-STM32C5 pin mappings before building.
    exit /b 1
)

if not exist "firmware\sdk" (
    echo [BLOCKED] firmware\sdk\ not found.
    echo Run robocopy from C:\Users\anees\STM32Cube\Repository\STM32CubeC5 into firmware\sdk\
    exit /b 1
)

where arm-none-eabi-gcc >nul 2>&1 || (
    echo [ERROR] arm-none-eabi-gcc not found in PATH.
    exit /b 1
)
where cmake >nul 2>&1 || (
    echo [ERROR] cmake not found in PATH.
    exit /b 1
)
where ninja >nul 2>&1 || (
    echo [ERROR] ninja not found in PATH.
    exit /b 1
)

cmake -S firmware -B firmware\build -G Ninja
if errorlevel 1 exit /b 1

cmake --build firmware\build
if errorlevel 1 exit /b 1

echo Build succeeded. Inspecting ELF/HEX/BIN outputs...
dir /b firmware\build\*.elf firmware\build\*.hex firmware\build\*.bin
endlocal
