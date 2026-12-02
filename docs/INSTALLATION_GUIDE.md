# Installation on Windows

Use Python 3.11 or 3.12, Node.js 24 with npm, and FFmpeg with FFprobe and libx264. Add the executables to PATH or use the supported workspace-local tools. Setup also recognises a standalone npm archive with its `bin` folder on PATH. From the source folder:

```powershell
./scripts/setup.ps1 -PrepareModel
./scripts/prepare-dubbing.ps1 -WithTamilAsr -WithFemaleVoice
./scripts/launch.ps1 -Check
./scripts/launch.ps1
```

Setup applies Alembic migrations and creates environment files when absent. For an existing workspace, stop the app and back up SQLite before upgrading. The launcher keeps the API, worker and frontend in one terminal. Press **Ctrl+C** to stop them. Use `./scripts/launch.ps1 -Preview` after a production frontend build to run that build locally.

To enable live translation, edit `backend/.env` on this machine. Set `OPENAI_API_KEY` and positive `TRANSLATION_JOB_BUDGET_USD` and `TRANSLATION_DAILY_BUDGET_USD` values. Restart the launcher. Translation still requires consent for the exact quote and source. Leave the key in the backend environment and out of screenshots, frontend files and Git. [Budget controls](API_COST_CONTROL.md)

Add `-WithSeparation` to install the optional CPU separator. Use `DUBBING_ASR_MODEL=base` in the backend environment before preparing the Tamil ASR model if you want to try that larger configuration. [Model compatibility](MODEL_COMPATIBILITY.md)
