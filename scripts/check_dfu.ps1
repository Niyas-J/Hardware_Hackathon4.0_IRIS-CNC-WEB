# IRIS-IQ-STUDIO - Safe Read-Only STM32C5 USB DFU Check Script
# Checks whether the PCBCupid GLYPH-STM32C5 board is detected in DFU mode and reads target info.
# Does NOT flash or erase any firmware.

$cli = "C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
if (-not (Test-Path $cli)) {
    Write-Error "STM32_Programmer_CLI.exe not found at $cli"
    exit 1
}

Write-Host "=== 1. Scanning Windows USB / DFU / Serial Interfaces ==="
& $cli -l

Write-Host "`n=== 2. Querying STM32 DFU Target Info (Read-Only) ==="
& $cli -c port=USB1
