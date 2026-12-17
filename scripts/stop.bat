@echo off
setlocal
echo Stopping SHEETIQ Studio Backend and Frontend windows...

taskkill /FI "WINDOWTITLE eq SHEETIQ-Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq SHEETIQ-Frontend*" /T /F >nul 2>&1

echo Done. Any active SHEETIQ-Backend and SHEETIQ-Frontend processes were terminated.
endlocal
