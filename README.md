# தமிழ்Dub

**Every video. In your language.** TamilDub is a local video localisation studio. Step 1 covers video validation, English speech recognition, dialogue review and subtitles. Step 2 can translate the approved English revision with OpenAI, review the bilingual dialogue, and export approved Tamil subtitles and a dubbing script.

## Run on Windows

Use Python 3.11 or 3.12, Node.js 24 with npm, and an FFmpeg build containing FFprobe and libx264. Put the tools on PATH or use the workspace-local tools if they are present. Setup preserves existing environment files.

```powershell
cd E:\Dubbing
./scripts/setup.ps1 -PrepareModel
```

Run each command in its own PowerShell terminal from the project root.

```powershell
./scripts/start-dev.ps1 api
./scripts/start-dev.ps1 worker
./scripts/start-dev.ps1 frontend
```

Open [TamilDub Studio](http://localhost:5173) and [FastAPI OpenAPI documentation](http://127.0.0.1:8000/docs). The frontend proxies API requests to the backend. The browser can close while the worker runs.

On macOS or Linux, run `bash scripts/setup.sh --prepare-model` then `bash scripts/start-dev.sh api`, `bash scripts/start-dev.sh worker`, and `bash scripts/start-dev.sh frontend` in separate terminals. See [Setup guide](docs/SETUP_GUIDE.md) for individual commands and non-default ports.

## Use the studio

- **Projects** lists saved work and opens each source, metadata and job history summary.
- **New project** uploads one MP4, MOV, MKV or WebM file and queues English recognition. Defaults are 200 MiB and 300 seconds.
- **Project details** shows extraction and recognition progress, video preview, and cancellation or retry when available.
- **English transcript** plays segments, edits dialogue, displays quality warnings, records review decisions and exports TXT, JSON, SRT and VTT. Approval publishes an immutable reviewed JSON.
- **Tamil localisation** selects speaking style, region, terminology policy and quality mode. Review an estimate, explicitly confirm the spending cap and external text processing, then queue the translation. Use the bilingual studio to inspect findings, edit or regenerate cues, revalidate changes, and approve a dubbing script.
- **Settings** shows local services, model and provider availability, configured budget, and estimated daily translation usage.

The API, worker and storage share the configuration in [backend/.env.example](backend/.env.example). The Step 1 default is Faster Whisper `small.en` on CPU INT8. Preparing its weights requires a one-time download. Runtime inference uses local weights. Step 1 and ordinary tests require no service credentials. To enable live Tamil translation, configure `OPENAI_API_KEY` in the backend environment and set positive `TRANSLATION_JOB_BUDGET_USD` and `TRANSLATION_DAILY_BUDGET_USD` limits. Restart both the API and worker after changing the environment. Per-stage OpenAI models and pricing overrides are described in the [cost-control guide](docs/API_COST_CONTROL.md).

Step 1 is verified on Windows and Step 2 is verified with offline provider fixtures and mock SDK transport. Live OpenAI output quality and native Tamil speaker review remain unverified. [Step 1 audit](docs/STEP_1_FINAL_AUDIT.md), [Step 2 test report](docs/STEP_2_TEST_REPORT.md)

## Verify

```powershell
./scripts/run-tests.ps1
./scripts/run-tests.ps1 -Browser
```

Install Chromium via Playwright before using `-Browser`, or set `TAMIL_DUB_BROWSER=chrome` for an installed Chrome. [Step 1 quality standards](docs/QUALITY_STANDARDS.md) covers local inference and reference scoring. [Step 2 quality standards](docs/TRANSLATION_QUALITY_STANDARDS.md) covers translation review.

## Roadmap

1. Local English transcription, review and export.
2. Context-aware Tamil translation, glossary and bilingual review.
3. Tamil speech, mixing and video generation.
4. Production deployment, authentication and broader quality evaluation.

Run TamilDub on localhost with trusted media. It has no multi-user authentication. Approved dialogue is sent to OpenAI only for explicitly authorised translation operations. [Architecture](docs/ARCHITECTURE.md), [implementation status](docs/IMPLEMENTATION_STATUS.md), [Step 3 handoff](docs/STEP_3_HANDOFF.md)
