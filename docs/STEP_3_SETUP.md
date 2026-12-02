# Step 3 setup

Run the [Windows setup](../README.md#run-on-windows) first. Prepare the local Tamil voice from the repository root.

```powershell
./scripts/prepare-dubbing.ps1 -WithTamilAsr
# Optional background model
./scripts/prepare-dubbing.ps1 -WithTamilAsr -WithSeparation
```

The preparation command installs isolated environments, verifies the pinned Tamil voice files, and synthesizes a fixed sample. Optional Tamil recognition uses multilingual Faster Whisper `tiny` by default. Separation uses pinned Demucs weights. Downloads are setup operations. During a dubbing run, the worker reads local models and media. The core app can start when optional models are absent.

Keep the API, worker and frontend running. Open a project with an approved Tamil dubbing script, then open **Tamil dubbing**. Generate and review speech, resolve overflowing cues, choose mix settings, and render. Listen to the completed video with Tamil subtitles, review warnings, approve the output, and download the files from the render card.

For an existing installation, back up SQLite and apply migration `0003` using the normal setup or these commands from the repository root.

```powershell
Push-Location backend
../.venv/Scripts/python.exe -m alembic upgrade head
../.venv/Scripts/python.exe -m alembic check
Pop-Location
```

Restart the API and worker after configuration changes. A model path absent from readiness usually means the API and worker use different environments or preparation has yet to finish. [Configuration](../backend/.env.example)
