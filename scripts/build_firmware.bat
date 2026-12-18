@echo off
setlocal
if "%IRIS_Q_DIR%"=="" set "IRIS_Q_DIR=C:\Users\anees\STM32CubeIDE\workspace_2.3.0\IRIS-Q"

echo ==================================================
echo   IRIS-IQ-STUDIO - STM32C542KC Firmware Build
echo ==================================================
echo Source project: %IRIS_Q_DIR%

if not exist "%IRIS_Q_DIR%\CMakeLists.txt" (
    echo [ERROR] "%IRIS_Q_DIR%\CMakeLists.txt" not found.
    exit /b 1
)

where cmake >nul 2>&1
if errorlevel 1 (
    echo [ERROR] CMake was not found in PATH.
    exit /b 1
)

where ninja >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Ninja was not found in PATH.
    exit /b 1
)

where arm-none-eabi-gcc >nul 2>&1
if errorlevel 1 (
    echo [ERROR] arm-none-eabi-gcc was not found in PATH.
    exit /b 1
)

pushd "%IRIS_Q_DIR%"
echo [1/2] Configuring CMake preset: Debug...
cmake --preset Debug
if errorlevel 1 (
    popd
    echo [ERROR] CMake configure failed.
    exit /b 1
)

echo [2/2] Building firmware preset: Debug...
cmake --build --preset Debug
if errorlevel 1 (
    popd
    echo [ERROR] Firmware build failed.
    exit /b 1
)
popd

echo.
echo [OK] Build artifacts in %IRIS_Q_DIR%\Debug:
for %%F in ("%IRIS_Q_DIR%\Debug\IRIS-Q.elf" "%IRIS_Q_DIR%\Debug\IRIS-Q.bin" "%IRIS_Q_DIR%\Debug\IRIS-Q.hex" "%IRIS_Q_DIR%\Debug\IRIS-Q.map") do (
    if exist "%%~F" (
        echo   - %%~nxF ^(%%~zF bytes^)
    ) else (
        echo   - %%~nxF ^(MISSING^)
    )
)
endlocal
