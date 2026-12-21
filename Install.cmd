@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Windows.ps1" -Action Install -Bootstrap
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" pause
exit /b %rc%
