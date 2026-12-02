param([switch]$Check, [switch]$Preview)
. "$PSScriptRoot/common.ps1"
if (-not (Test-Path -LiteralPath $ProjectPython)) { throw 'Run ./scripts/setup.ps1 first.' }
$launchArguments = @('-m', 'scripts.launch_local')
if ($Check) { $launchArguments += '--check' }
if ($Preview) { $launchArguments += '--preview' }
Push-Location (Join-Path $ProjectRoot 'backend')
try { Invoke-Checked $ProjectPython $launchArguments } finally { Pop-Location }
