param([switch]$Browser, [switch]$RealModel)
. "$PSScriptRoot/common.ps1"
Push-Location (Join-Path $ProjectRoot 'backend')
try {
    Invoke-Checked $ProjectPython @('-m', 'ruff', 'check', '.')
    Invoke-Checked $ProjectPython @('-m', 'ruff', 'format', '--check', '.')
    Invoke-Checked $ProjectPython @('-m', 'alembic', 'check')
    if ($RealModel) {
        if (-not $env:TAMIL_DUB_REAL_MODEL_VIDEO -or -not $env:TAMIL_DUB_REAL_MODEL_CACHE) {
            throw 'Set TAMIL_DUB_REAL_MODEL_VIDEO and TAMIL_DUB_REAL_MODEL_CACHE first.'
        }
        Invoke-Checked $ProjectPython @('-m', 'pytest', '-m', 'not live_openai')
    } else { Invoke-Checked $ProjectPython @('-m', 'pytest', '-m', 'not (real_model or real_dubbing or live_openai)') }
} finally { Pop-Location }
Push-Location (Join-Path $ProjectRoot 'frontend')
try {
    foreach ($task in 'lint', 'typecheck', 'test', 'build') { Invoke-ProjectNpm @('run', $task) }
    if ($Browser) { Invoke-ProjectNpm @('run', 'e2e') }
} finally { Pop-Location }
