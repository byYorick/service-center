@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Import-1130.ps1"
set "rc=%ERRORLEVEL%"
pause
exit /b %rc%
