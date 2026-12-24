#requires -Version 5.1
# Exercise the production checkout functions with two disposable local repositories.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$path = (Resolve-Path (Join-Path $PSScriptRoot '../windows-update/Update.ps1')).Path
$tokens = $errorsFound = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errorsFound)
if ($errorsFound) { throw $errorsFound[0] }
foreach ($node in $ast.EndBlock.Statements) {
    if ($node -is [Management.Automation.Language.FunctionDefinitionAst]) {
        . ([scriptblock]::Create($node.Extent.Text))
    }
}
$gitExe = (Get-Command git -CommandType Application | Select-Object -First 1).Source
function git {
    # Only simulate the expected identity. Fetch and fast-forward use the local remote.
    if (($args -join ' ').EndsWith(' remote get-url origin')) {
        $global:LASTEXITCODE = 0
        return 'https://github.com/byYorick/service-center.git'
    }
    & $gitExe @args
}
$root = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
$remote = Join-Path $root 'source'
$Destination = Join-Path $root 'Service Center'
try {
    & $gitExe init -q -b windows-live $remote
    foreach ($file in @('frontend/dist/index.html','Windows.ps1','scripts/windows.py','Start.cmd')) {
        $name = Join-Path $remote $file
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($name))
        [IO.File]::WriteAllText($name,'v1')
    }
    & $gitExe -C $remote add .
    & $gitExe -C $remote -c user.name=Test -c user.email=test@example.org commit -qm v1
    & $gitExe clone -q --single-branch $remote $Destination
    $index = 'frontend/dist/index.html'
    [IO.File]::WriteAllText((Join-Path $remote $index),'v2')
    & $gitExe -C $remote -c user.name=Test -c user.email=test@example.org commit -qam v2
    $expected = & $gitExe -C $remote rev-parse HEAD
    Update-Checkout -AutoStart
    if ((Invoke-ProjectGit rev-parse HEAD) -ne $expected) { throw 'Update failed' }
    Update-Checkout -AutoStart
    [IO.Directory]::Move($remote, "$remote-offline")
    Update-Checkout -AutoStart
    $local = Join-Path $Destination $index
    if ([IO.File]::ReadAllText($local) -ne 'v2') { throw 'Offline version changed' }
    [IO.File]::WriteAllText($local,'custom')
    $blocked = $false
    try { Update-Checkout -AutoStart } catch { $blocked = $true }
    if (-not $blocked -or [IO.File]::ReadAllText($local) -ne 'custom') {
        throw 'Local edits were not protected'
    }
} finally {
    if ([IO.Directory]::Exists($root)) { Remove-Item -LiteralPath $root -Recurse -Force }
}
