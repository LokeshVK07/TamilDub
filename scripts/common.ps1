$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ProjectPython = Join-Path $ProjectRoot '.venv/Scripts/python.exe'
$ProjectNpm = Join-Path $ProjectRoot '.tools/package/bin/npm-cli.js'
$LocalMedia = Get-ChildItem -LiteralPath (Join-Path $ProjectRoot '.tools') -Directory -ErrorAction SilentlyContinue |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'bin/ffprobe.exe') } |
    Select-Object -First 1
if ($LocalMedia) { $env:Path = "$(Join-Path $LocalMedia.FullName 'bin');$env:Path" }

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with code $LASTEXITCODE." }
}

function Invoke-ProjectNpm {
    param([string[]]$Arguments)
    if (Get-Command npm.cmd -ErrorAction SilentlyContinue) {
        Invoke-Checked 'npm.cmd' $Arguments
    } elseif (Test-Path -LiteralPath $ProjectNpm) {
        Invoke-Checked 'node' (@($ProjectNpm) + $Arguments)
    } else {
        throw 'npm is missing. Install an official Node.js distribution that includes npm.'
    }
}
