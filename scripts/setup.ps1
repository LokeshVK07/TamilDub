param([switch]$PrepareModel)
. "$PSScriptRoot/common.ps1"
foreach ($command in 'python', 'node', 'ffmpeg', 'ffprobe') {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { throw "Missing prerequisite: $command." }
}
Push-Location $ProjectRoot
try {
    if (-not (Test-Path -LiteralPath $ProjectPython)) { Invoke-Checked 'python' @('-m', 'venv', '.venv') }
    Invoke-Checked $ProjectPython @('-m', 'pip', 'install', 'pip==26.3')
    Invoke-Checked $ProjectPython @('-m', 'pip', 'install', '-r', 'backend/requirements-dev.txt')
    foreach ($directory in 'backend', 'frontend') {
        if (-not (Test-Path -LiteralPath "$directory/.env")) {
            Copy-Item -LiteralPath "$directory/.env.example" -Destination "$directory/.env"
        }
    }
    Push-Location frontend
    try { Invoke-ProjectNpm @('ci') } finally { Pop-Location }
    Push-Location backend
    try {
        Invoke-Checked $ProjectPython @('-m', 'alembic', 'upgrade', 'head')
        if ($PrepareModel) { Invoke-Checked $ProjectPython @('-m', 'scripts.download_models') }
    } finally { Pop-Location }
} finally { Pop-Location }
