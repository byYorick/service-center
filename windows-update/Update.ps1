#requires -Version 5.1
[CmdletBinding()]
param([string]$Destination,
      [ValidateSet('Update','Start')][string]$Mode = 'Update',
      [ValidateSet('Direct','Restricted','Explorer')][string]$Attempt = 'Direct',
      [string]$OwnerSid)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Get-LaunchAction {
    param([bool]$Elevated, [string]$Attempt)
    if (-not $Elevated) { return 'Continue' }
    switch ($Attempt) {
        'Direct' { return 'Restricted' }
        'Restricted' { return 'Explorer' }
        default { return 'Stop' }
    }
}

function Start-UserWindow {
    param([string]$Attempt, [string]$ScriptPath, [string]$Operation, [string]$Sid, [string]$Folder)
    $program = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = '-NoLogo -NoProfile -NoExit -ExecutionPolicy RemoteSigned -File "{0}" -Mode {1} -Attempt {2} -OwnerSid {3}' -f $ScriptPath,$Operation,$Attempt,$Sid
    if ($Folder) {
        $full = [IO.Path]::GetFullPath($Folder)
        $arguments += ' -Destination "' + $full.TrimEnd([char]92) + '"'
    }
    if ($Attempt -eq 'Restricted') {
        # Windows создаёт процесс того же пользователя с правами обычного пользователя.
        $info = [Diagnostics.ProcessStartInfo]::new()
        $info.FileName = Join-Path $env:SystemRoot 'System32\runas.exe'
        $info.UseShellExecute = $false
        $command = '"{0}" {1}' -f $program,$arguments
        $info.Arguments = '/trustlevel:0x20000 "' + $command.Replace('"','\"') + '"'
        $process = [Diagnostics.Process]::Start($info)
        try {
            $process.WaitForExit()
            if ($process.ExitCode -ne 0) { throw "runas.exe, код $($process.ExitCode)" }
        } finally { $process.Dispose() }
        return
    }
    $shell = New-Object -ComObject Shell.Application
    $desktop = $null
    foreach ($window in $shell.Windows()) {
        try {
            if ([IO.Path]::GetFileName($window.FullName) -eq 'explorer.exe') {
                $desktop = $window.Document.Application
                if ($null -ne $desktop) { break }
            }
        } catch { continue }
    }
    if ($null -eq $desktop) { $desktop = $shell }
    $desktop.ShellExecute($program, $arguments, [IO.Path]::GetDirectoryName($ScriptPath), 'open', 1)
}


if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitProcess -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'Нужна Windows x64 и 64-разрядный PowerShell.'
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
$sid = $identity.User.Value
if ($OwnerSid -and $OwnerSid -ne $sid) {
    throw 'В окне Проводника другой пользователь. Запустите комплект из профиля владельца базы.'
}
$elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$next = Get-LaunchAction $elevated $Attempt
if ($next -eq 'Restricted') {
    Write-Host 'Окно запущено от администратора. Открываю процесс с обычными правами для этого же пользователя.'
    try {
        Start-UserWindow $next $PSCommandPath $Mode $sid $Destination
        return
    } catch {
        Write-Warning "Windows не разрешила ограниченный запуск. $($_.Exception.Message)"
        $next = 'Explorer'
    }
}
if ($next -eq 'Explorer') {
    Write-Host 'Повторяю запуск через Проводник.'
    try {
        Start-UserWindow $next $PSCommandPath $Mode $sid $Destination
        return
    } catch {
        Write-Warning $_.Exception.Message
        $next = 'Stop'
    }
}
if ($next -eq 'Stop') {
    throw 'Windows не предоставила процесс с обычными правами. Проверьте политику запуска программ или войдите в стандартную учётную запись. Данные не изменены.'
}
Write-Host "Профиль Windows: $($identity.Name)"
if (-not $Destination) { $Destination = Join-Path $env:LOCALAPPDATA 'ServiceCenter-Git\3a24a8f' }
function Invoke-ProjectGit {
    $result = & git -C $Destination @args
    if ($LASTEXITCODE -ne 0) { throw "Ошибка Git ($LASTEXITCODE). См. сообщение выше." }
    return $result
}

function Update-Checkout {
    param([switch]$AutoStart)
    if ($AutoStart -and -not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) {
        Write-Warning 'Git не найден. Запускаю установленную версию без обновления.'
        return
    }
    $origin = Invoke-ProjectGit remote get-url origin
    if ($origin -notmatch '^https://github\.com/byYorick/service-center(?:\.git)?/?$') {
        throw 'Адрес origin отличается от byYorick/service-center. Обновление остановлено.'
    }
    $branch = Invoke-ProjectGit branch --show-current
    if ($branch -notin @('windows','windows-live')) { throw "Нужна ветка windows либо windows-live. Текущая ветка: $branch" }
    $changes = @(Invoke-ProjectGit status --porcelain --untracked-files=normal)
    if ($changes.Count) {
        $changes | ForEach-Object { Write-Host $_ }
        throw 'Есть локальные изменения. Сохраните их отдельно перед обновлением.'
    }
    $before = Invoke-ProjectGit rev-parse HEAD
    Write-Host "Текущая версия: $before"
    Write-Host 'Проверяю windows-live на GitHub...'
    # Установщик v3 клонировал только windows, поэтому ветку запрашиваем явно.
    $ref = 'refs/heads/windows-live:refs/remotes/origin/windows-live'
    if ($AutoStart) {
        # В обычном запуске не блокируем работу запросом учётных данных или недоступной сетью.
        $oldPrompt = $env:GIT_TERMINAL_PROMPT
        try {
            $env:GIT_TERMINAL_PROMPT = '0'
            Invoke-ProjectGit -c credential.interactive=false -c http.lowSpeedLimit=1 -c http.lowSpeedTime=10 fetch --no-tags origin $ref | Out-Host
        } catch {
            Write-Warning 'Не удалось получить обновления с GitHub. Запускаю установленную версию. Для проверки доступа запустите Update-ServiceCenter.cmd.'
            return
        } finally {
            $env:GIT_TERMINAL_PROMPT = $oldPrompt
        }
    } else {
        Invoke-ProjectGit fetch --no-tags origin $ref | Out-Host
    }
    $target = Invoke-ProjectGit rev-parse refs/remotes/origin/windows-live
    if ($AutoStart -and $before -eq $target -and $branch -eq 'windows-live') {
        Write-Host 'Установлена актуальная версия.'
        return
    }
    $common = Invoke-ProjectGit merge-base $before $target
    if ($common -ne $before) { throw 'История разошлась. Локальные коммиты не будут перезаписаны.' }
    $required = @('frontend/dist/index.html','Windows.ps1','scripts/windows.py','Start.cmd')
    foreach ($file in $required) { Invoke-ProjectGit cat-file -e "${target}:$file" }
    $newFiles = @(Invoke-ProjectGit diff --name-only $before $target '--' backend Windows.ps1 scripts/windows.py)
    if ($newFiles.Count) {
        Write-Host 'Изменился сервер. Сохраняю резервную копию перед обновлением.'
        & $python (Join-Path $Destination 'scripts\windows.py') backup
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось создать копию. Код не обновлён.' }
        [IO.File]::WriteAllText($pending,$target)
    }
    if ($branch -eq 'windows') {
        if (Invoke-ProjectGit branch --list windows-live) { throw 'Локальная ветка windows-live уже существует. Проверьте её перед переключением.' }
        Invoke-ProjectGit switch -c windows-live | Out-Host
    }
    if ($before -ne $target) {
        Invoke-ProjectGit merge --ff-only --quiet --no-overwrite-ignore $target | Out-Host
    }
    if ((Invoke-ProjectGit rev-parse HEAD) -ne $target) { throw 'Не удалось подтвердить версию.' }
    $fetchRules = @(Invoke-ProjectGit config --get-all remote.origin.fetch)
    if ($fetchRules -notcontains "+$ref" -and $fetchRules -notcontains '+refs/heads/*:refs/remotes/origin/*') {
        Invoke-ProjectGit remote set-branches --add origin windows-live
    }
    Invoke-ProjectGit branch --set-upstream-to=origin/windows-live windows-live | Out-Host
    Write-Host "Установлена версия: $target"
}

if (-not (Test-Path -LiteralPath (Join-Path $Destination '.git') -PathType Container)) {
    throw "Не найден Git-проект: $Destination. Сначала выполните установку v3 под владельцем базы."
}
$env:SC_DATA = Join-Path $env:LOCALAPPDATA 'ServiceCenter'
$python = Join-Path $env:SC_DATA 'python\Scripts\python.exe'
$pending = Join-Path $Destination '.git\service-center-install-pending'
foreach ($path in @($python, (Join-Path $env:SC_DATA 'settings.json'), (Join-Path $env:SC_DATA 'runtime.json'))) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Установка ещё не завершена. Не найден $path" }
}
while ($true) {
    try {
        $lock = [IO.File]::Open((Join-Path $env:SC_DATA 'instance.lock'),'OpenOrCreate','ReadWrite','None')
        break
    } catch [IO.IOException] {
        if (($_.Exception.HResult -band 65535) -notin @(32,33)) { throw }
        Write-Host 'Сохраните черновики и нажмите Ctrl+C в окне работающей программы. Дождитесь остановки базы.'
        if ((Read-Host 'Нажмите Enter для повтора или Q для отмены') -eq 'Q') { return }
    }
}
try {
    $env:PYTHONUTF8 = '1'
    Update-Checkout -AutoStart:($Mode -eq 'Start')
} finally { $lock.Dispose() }

if (Test-Path -LiteralPath $pending) {
    $portable = Join-Path $env:LOCALAPPDATA 'ServiceCenter-Runtime\python-3.12.10\tools'
    if (Test-Path -LiteralPath (Join-Path $portable 'python.exe')) { $env:Path = $portable + ';' + $env:Path }
    Write-Host 'Проверяю зависимости и миграции.'
    & (Join-Path $Destination 'Windows.ps1') -Action Install -NoLaunch
    if ($LASTEXITCODE -ne 0) { throw 'Сбой установки. Исправьте указанную ошибку и повторите обновление.' }
    [IO.File]::Delete($pending)
}
Write-Host 'Запускаю Service Center. Обновите старые вкладки браузера сочетанием Ctrl+F5.'
& (Join-Path $Destination 'Windows.ps1') -Action Start
if ($LASTEXITCODE -ne 0) { throw 'Не удалось запустить приложение. См. сообщение выше.' }
