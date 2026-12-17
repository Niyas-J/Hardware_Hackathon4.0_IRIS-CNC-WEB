@echo off
setlocal
echo Stopping IRIS-IQ-STUDIO Backend and Frontend windows...

taskkill /FI "WINDOWTITLE eq IRIS-IQ-Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq IRIS-IQ-Frontend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq SHEETIQ-Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq SHEETIQ-Frontend*" /T /F >nul 2>&1

echo Done.
endlocal
