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
    if (Test-Path -LiteralPath $ProjectNpm -PathType Leaf) {
        Invoke-Checked 'node' (@($ProjectNpm) + $Arguments)
        return
    }
    $npm = Get-Command npm.cmd -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $npm) { throw 'npm is missing. Install an official Node.js distribution that includes npm.' }
    # Standalone npm archives keep the CLI beside their wrapper. The official Node
    # distribution puts npm under node_modules and its wrapper handles that layout.
    $standaloneCli = Join-Path (Split-Path -Parent $npm.Source) 'npm-cli.js'
    if (Test-Path -LiteralPath $standaloneCli -PathType Leaf) {
        Invoke-Checked 'node' (@($standaloneCli) + $Arguments)
        return
    }
    Invoke-Checked $npm.Source $Arguments
}
