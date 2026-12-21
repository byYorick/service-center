@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Windows.ps1" -Action Backup
set "rc=%ERRORLEVEL%"
pause
exit /b %rc%
