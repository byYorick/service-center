#requires -Version 5.1
[CmdletBinding()]
param(
    [string] $PgBin,
    [string] $PangoBin,
    [ValidateRange(1024,65535)] [int] $Port = 8765,
    [ValidateRange(1024,65535)] [int] $DatabasePort = 55432
)
$Action = 'Start'
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Ошибка запуска $Program (код $LASTEXITCODE)." }
}

function Resolve-Pango {
    $dirs = @($PangoBin, "$env:SystemDrive\msys64\ucrt64\bin",
        "$env:SystemDrive\msys64\mingw64\bin", "$env:ProgramFiles\GTK3-Runtime Win64\bin")
    foreach ($dir in $dirs) {
        if ($dir -and (Test-Path -LiteralPath "$dir\libpango-1.0-0.dll")) { return $dir }
    }
    throw 'Не найден Pango. Проверьте запуск Service Center.'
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
$venv = Join-Path $env:SC_DATA 'python'
$exe = Join-Path $venv 'Scripts\python.exe'
$runtime = Join-Path $env:SC_DATA 'runtime.json'
if (-not (Test-Path -LiteralPath $env:SC_DATA)) {
    throw 'Нет установленной базы Service Center.'
}
if ((Get-Item -LiteralPath $env:SC_DATA).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'Каталог данных не должен быть ссылкой.'
}
try {
    $lock = [IO.File]::Open((Join-Path $env:SC_DATA 'instance.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
} catch {
    throw 'Программа уже запущена или каталог данных недоступен. Закройте её через Ctrl+C.'
}
Push-Location -LiteralPath $PSScriptRoot
try {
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
    if (-not (Test-Path -LiteralPath $exe)) { throw 'Сначала установите Service Center.' }
    Invoke-Checked $exe @('scripts\receipt.py')
} finally {
    $lock.Dispose()
    Pop-Location
}
