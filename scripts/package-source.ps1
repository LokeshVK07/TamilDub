. "$PSScriptRoot/common.ps1"
Push-Location $ProjectRoot
try {
    $revision = (git rev-parse --short=12 HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $revision -notmatch '^[a-f0-9]{12}$') { throw 'A committed Git revision is required.' }
    $included = git ls-tree --name-only -r HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the Git file list.' }
    $unexpected = $included | Where-Object {
        $_ -match '(^|/)(storage|.tools|.venv|node_modules)(/|$)|(^|/).env$|.(sqlite3?|db|onnx|safetensors|th|pem|key)$'
    }
    if ($unexpected) { throw 'The commit contains runtime or credential files. Check the tracked files before packaging.' }
    $destination = Join-Path $ProjectRoot '.tools/releases'
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    $archive = Join-Path $destination "TamilDub-source-$revision.zip"
    Invoke-Checked 'git' @('archive', '--format=zip', '--prefix=TamilDub/', "--output=$archive", 'HEAD')
    Get-FileHash -LiteralPath $archive -Algorithm SHA256
} finally { Pop-Location }
