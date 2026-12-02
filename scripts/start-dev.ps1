param([ValidateSet('api', 'worker', 'frontend')][string]$Component = 'frontend')
. "$PSScriptRoot/common.ps1"
if ($Component -eq 'frontend') {
    Push-Location (Join-Path $ProjectRoot 'frontend')
    try { Invoke-ProjectNpm @('run', 'dev') } finally { Pop-Location }
} else {
    if (-not (Test-Path -LiteralPath $ProjectPython)) { throw 'Run scripts/setup.ps1 before starting the backend.' }
    $module = if ($Component -eq 'api') { 'app.serve' } else { 'app.workers.runner' }
    Push-Location (Join-Path $ProjectRoot 'backend')
    try { Invoke-Checked $ProjectPython @('-m', $module) } finally { Pop-Location }
}
