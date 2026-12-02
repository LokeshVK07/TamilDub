param([switch]$WithTamilAsr, [switch]$WithSeparation, [switch]$WithFemaleVoice)
. "$PSScriptRoot/common.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Test-Path -LiteralPath $ProjectPython)) { throw 'Run scripts/setup.ps1 first.' }
    $piper = Join-Path $ProjectRoot '.tools/dub-tts/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $piper)) {
        Invoke-Checked $ProjectPython @('-m', 'venv', '.tools/dub-tts')
    }
    Invoke-Checked $piper @('-m', 'pip', 'install', 'pip==26.3')
    Invoke-Checked $piper @('-m', 'pip', 'install', 'piper-tts==1.8.0')
    if ($WithSeparation) {
        $demucs = Join-Path $ProjectRoot '.tools/dub-demucs/Scripts/python.exe'
        if (-not (Test-Path -LiteralPath $demucs)) {
            Invoke-Checked $ProjectPython @('-m', 'venv', '.tools/dub-demucs')
        }
        Invoke-Checked $demucs @('-m', 'pip', 'install', 'pip==26.3')
        Invoke-Checked $demucs @('-m', 'pip', 'install', '--index-url', 'https://download.pytorch.org/whl/cpu', 'torch==2.5.1+cpu', 'torchaudio==2.5.1+cpu')
        Invoke-Checked $demucs @('-m', 'pip', 'install', 'demucs==4.0.1', 'soundfile==0.13.1', 'numpy==1.26.4')
    }
    $argumentList = @('-m', 'scripts.prepare_dubbing')
    if ($WithTamilAsr) { $argumentList += '--with-tamil-asr' }
    if ($WithSeparation) { $argumentList += '--with-separation' }
    if ($WithFemaleVoice) { $argumentList += '--with-female-voice' }
    Push-Location backend
    try { Invoke-Checked $ProjectPython $argumentList } finally { Pop-Location }
} finally { Pop-Location }
