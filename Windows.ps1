#requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('Install','Start','Backup')] [string] $Action = 'Install',
    [switch] $Bootstrap,
    [switch] $NoLaunch,
    [switch] $NoBrowser,
    [switch] $RebuildFrontend,
    [string] $PgBin,
    [string] $PangoBin,
    [ValidateRange(1024,65535)] [int] $Port = 8765,
    [ValidateRange(1024,65535)] [int] $DatabasePort = 55432
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Ошибка запуска $Program (код $LASTEXITCODE)." }
}

function Install-Tool([string]$Id) {
    if (-not $Bootstrap -or -not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "Установите $Id вручную или запустите Install.cmd на компьютере с WinGet."
    }
    Write-Host "Установка $Id из каталога WinGet..."
    Invoke-Checked 'winget.exe' @('install','--exact','--source','winget','--id',$Id,
        '--architecture','x64','--accept-package-agreements','--accept-source-agreements')
}

function Find-Python312 {
    $paths = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe"
    )
    $launcher = Get-Command 'py.exe' -ErrorAction SilentlyContinue
    if ($launcher) {
        $candidate = & $launcher.Source -3.12 -c 'import sys; print(sys.executable)'
        if ($LASTEXITCODE -eq 0) { $paths += $candidate }
    }
    $python = Get-Command 'python.exe' -ErrorAction SilentlyContinue
    if ($python -and $python.Source -notlike '*\WindowsApps\*') { $paths += $python.Source }
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            & $path -c 'import sys; sys.exit(not (sys.version_info[:2] == (3,12) and sys.maxsize > 2**32))'
            if ($LASTEXITCODE -eq 0) { return $path }
        }
    }
}

function Resolve-Pango {
    $dirs = @($PangoBin, "$env:SystemDrive\msys64\ucrt64\bin",
        "$env:SystemDrive\msys64\mingw64\bin", "$env:ProgramFiles\GTK3-Runtime Win64\bin")
    foreach ($dir in $dirs) {
        if ($dir -and (Test-Path -LiteralPath "$dir\libpango-1.0-0.dll")) { return $dir }
    }
    if ($Action -ne 'Install' -or -not $Bootstrap) {
        throw 'Для PDF нужен Pango x64. Укажите -PangoBin или запустите Install.cmd.'
    }
    $msys = "$env:SystemDrive\msys64"
    $newMsys = -not (Test-Path "$msys\usr\bin\bash.exe")
    if ($newMsys) {
        Install-Tool 'MSYS2.MSYS2' | Out-Host
    }
    if (-not (Test-Path "$msys\usr\bin\bash.exe")) {
        throw "Не найден MSYS2 в $msys. См. инструкцию по установке Pango."
    }
    if ($newMsys) {
        Invoke-Checked "$msys\usr\bin\bash.exe" @('-lc','pacman -Syu --noconfirm') | Out-Host
    }
    Write-Host 'Установка библиотек для PDF через MSYS2...'
    Invoke-Checked "$msys\usr\bin\bash.exe" @('-lc',
        'pacman -S --needed --noconfirm mingw-w64-ucrt-x86_64-pango') | Out-Host
    $dir = "$msys\ucrt64\bin"
    if (-not (Test-Path "$dir\libpango-1.0-0.dll")) { throw 'Не удалось установить Pango.' }
    return $dir
}

if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitProcess) {
    throw 'Запустите скрипт в 64-разрядном PowerShell под Windows.'
}
if ($Port -eq $DatabasePort) { throw 'Укажите разные порты приложения и базы.' }
if ($Action -ne 'Backup' -and [Security.Principal.WindowsPrincipal]::new(
    [Security.Principal.WindowsIdentity]::GetCurrent()
).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Запустите из обычного окна, без повышения прав. PostgreSQL должен работать от обычного пользователя.'
}
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:SC_DATA = Join-Path $env:LOCALAPPDATA 'ServiceCenter'
$env:SC_PORT = [string]$Port
$env:SC_DB_PORT = [string]$DatabasePort
$env:SC_NO_BROWSER = if ($NoBrowser) { '1' } else { $null }
$venv = Join-Path $env:SC_DATA 'python'
$exe = Join-Path $venv 'Scripts\python.exe'
$runtime = Join-Path $env:SC_DATA 'runtime.json'
if (-not (Test-Path -LiteralPath $env:SC_DATA)) {
    if ($Action -ne 'Install') { throw 'Выполните Install.cmd.' }
    [void][IO.Directory]::CreateDirectory($env:SC_DATA)
}
if ((Get-Item -LiteralPath $env:SC_DATA).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'Каталог данных не должен быть ссылкой.'
}
if ($Action -eq 'Install') {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    Invoke-Checked 'icacls.exe' @($env:SC_DATA, '/inheritance:r', '/grant:r',
        "*${sid}:(OI)(CI)F", '*S-1-5-18:(OI)(CI)F')
}
try {
    $lock = [IO.File]::Open((Join-Path $env:SC_DATA 'instance.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
} catch {
    throw 'Программа уже запущена или каталог данных недоступен. Закройте её через Ctrl+C.'
}
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Action -eq 'Backup') {
        Invoke-Checked $exe @('scripts\windows.py','backup')
        return
    }
    if (Test-Path -LiteralPath $runtime) {
        $saved = Get-Content -LiteralPath $runtime -Encoding UTF8 -Raw | ConvertFrom-Json
        if (-not $PgBin) { $PgBin = $saved.PgBin }
        if (-not $PangoBin) { $PangoBin = $saved.PangoBin }
        if (-not $PSBoundParameters.ContainsKey('Port')) { $env:SC_PORT = [string]$saved.Port }
        if (-not $PSBoundParameters.ContainsKey('DatabasePort')) { $env:SC_DB_PORT = [string]$saved.DatabasePort }
    }
    $env:WEASYPRINT_DLL_DIRECTORIES = Resolve-Pango
    if (-not $PgBin -and -not (Test-Path "$env:SC_DATA\pgsql\bin\pg_ctl.exe") -and
        (Test-Path "$env:ProgramFiles\PostgreSQL\16\bin\pg_ctl.exe")) {
        $PgBin = "$env:ProgramFiles\PostgreSQL\16\bin"
    }
    if ($PgBin) {
        $PgBin = (Resolve-Path -LiteralPath $PgBin).ProviderPath
        $version = & "$PgBin\postgres.exe" --version
        if ($LASTEXITCODE -ne 0 -or $version -notmatch 'PostgreSQL\) 16\.') {
            throw 'В параметре -PgBin укажите каталог bin PostgreSQL 16 x64.'
        }
    }
    $env:PG_BIN = $PgBin
    if ($Action -eq 'Install') {
        $python312 = Find-Python312
        if (-not $python312) {
            Install-Tool 'Python.Python.3.12'
            $python312 = Find-Python312
        }
        if (-not $python312) { throw 'Не найден Python 3.12 x64. Откройте Install.cmd заново.' }
        if ($RebuildFrontend -or -not (Test-Path 'frontend\dist\index.html')) {
            if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
                throw 'Сборки интерфейса нет. Используйте Windows-архив или установите Node.js 22 с npm.'
            }
            Invoke-Checked 'npm.cmd' @('ci','--prefix','frontend')
            Invoke-Checked 'npm.cmd' @('run','build','--prefix','frontend')
        }
        Invoke-Checked $python312 @('-m','venv',$venv)
        Invoke-Checked $exe @('-m','pip','install','--disable-pip-version-check','--no-cache-dir',
            '-c','backend\constraints.txt','.\backend')
        Invoke-Checked $exe @('-m','pip','check')
        Invoke-Checked $exe @('scripts\windows.py','install')
        @{PgBin=$PgBin; PangoBin=$env:WEASYPRINT_DLL_DIRECTORIES; Port=$env:SC_PORT;
            DatabasePort=$env:SC_DB_PORT} | ConvertTo-Json | Set-Content -LiteralPath $runtime -Encoding UTF8
        Write-Host "Установка завершена. Данные: $env:SC_DATA"
        if ($NoLaunch) { return }
    }
    if (-not (Test-Path -LiteralPath $exe)) { throw 'Сначала выполните Install.cmd.' }
    Invoke-Checked $exe @('scripts\windows.py','start')
} finally {
    $lock.Dispose()
    Pop-Location
}
