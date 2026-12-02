# Setup guide

Use 64-bit Python 3.11 or 3.12, Node.js 24 with npm, and FFmpeg with FFprobe. The Windows workspace was prepared with Python 3.12.3, Node 24.22.1 and workspace-local FFmpeg 9.1. On Windows install official Python and Node builds and use an FFmpeg Windows build listed on the [FFmpeg downloads page](https://ffmpeg.org/download.html). On Ubuntu install FFmpeg and Python venv support through the distribution package manager. On macOS you can install Python, Node and FFmpeg with Homebrew. Check `ffmpeg -version` and `ffprobe -version` before setup.

For Windows, use the [installation and launcher guide](INSTALLATION_GUIDE.md). On POSIX, run `bash scripts/setup.sh --prepare-model`, then start API, worker and frontend in separate terminals with `scripts/start-dev.sh` and the corresponding component name. The PowerShell scripts can use local FFmpeg and npm tooling under `.tools` when available. For a manual Windows setup:

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
cd frontend
npm ci
cd ../backend
../.venv/Scripts/python.exe -m alembic upgrade head
../.venv/Scripts/python.exe -m scripts.download_models
```

From `backend`, run `../.venv/Scripts/python.exe -m app.serve` and `../.venv/Scripts/python.exe -m app.workers.runner` in separate terminals. From `frontend`, run `npm run dev`. Use `../.venv/bin/python` on Linux and macOS. Actual dependency pins live in requirements files and `package-lock.json`. Use `npm ci` for reproducible frontend installs.

Backend relative filesystem paths are resolved against the backend directory. Configure a custom model with `WHISPER_MODEL` and `MODEL_CACHE_DIR`. To use offline weights supply the model directory path via `WHISPER_MODEL`. The default checkout stores weights under `storage/models/faster-whisper`; successful model preparation reports the weight byte count. CPU INT8 is the portable default. CUDA requires compatible NVIDIA hardware, runtime libraries and a matching CTranslate2 configuration. Local media never needs to leave the computer.

`MAX_UPLOAD_SIZE_MB` and `DISK_RESERVE_MB` use MiB. Duration, process timeouts, polling, heartbeat and lease settings use seconds. Timestamps are UTC. The heartbeat interval should be well below the lease duration. If the API moves from port 8000, update `TAMIL_DUB_API_TARGET` before launching Vite or explicitly set `VITE_API_BASE_URL`. If changing the frontend origin, update backend `FRONTEND_URL` as well.
