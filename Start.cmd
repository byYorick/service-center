@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0.git\" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0windows-update\Update.ps1" -Mode Start -Destination "%~dp0."
) else (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Windows.ps1" -Action Start
)
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" pause
exit /b %rc%
