@echo off
setlocal
set "ps=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" set "ps=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
"%ps%" -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0Update.ps1" -Mode Update
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" (
    echo Update stopped. See README.md.
    pause
)
exit /b %rc%
