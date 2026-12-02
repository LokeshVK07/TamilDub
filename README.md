# தமிழ்Dub

**Every video. In your language.** TamilDub is a local browser-based video localisation studio. It transcribes English videos, translates dialogue to Tamil, generates local speech and exports a dubbed MP4 and subtitles. You can use the automatic workflow or work through the English, Tamil and dubbing editors.

## Run on Windows

Use Python 3.11 or 3.12, Node.js 24 with npm, and an FFmpeg build containing FFprobe and libx264. Put the tools on PATH or use the workspace-local tools if they are present. Setup preserves existing environment files.

```powershell
cd E:\Dubbing
./scripts/setup.ps1 -PrepareModel
./scripts/prepare-dubbing.ps1 -WithTamilAsr -WithFemaleVoice
./scripts/launch.ps1
```

Open [TamilDub Studio](http://localhost:5173). Press **Ctrl+C** in the launcher terminal to stop the services. Run `./scripts/launch.ps1 -Check` to see local readiness. Run each command below in a separate terminal if you need to troubleshoot individual services.

```powershell
./scripts/start-dev.ps1 api
./scripts/start-dev.ps1 worker
./scripts/start-dev.ps1 frontend
```

The frontend proxies API requests to the backend. You can close the browser while the launcher and worker are running. [FastAPI documentation](http://127.0.0.1:8000/docs)

On macOS or Linux, run `bash scripts/setup.sh --prepare-model` then `bash scripts/start-dev.sh api`, `bash scripts/start-dev.sh worker`, and `bash scripts/start-dev.sh frontend` in separate terminals. See [Setup guide](docs/SETUP_GUIDE.md) for individual commands and non-default ports.

## Use the studio

- **Projects** lists saved work and opens each source, metadata and job history summary.
- **New project** uploads one MP4, MOV, MKV or WebM file and queues English recognition. Defaults are 200 MiB and 300 seconds.
- **Automatic dubbing** saves progress across browser sessions and worker restarts. It pauses for the spending estimate and your consent, and sends issues that need attention to the studio editors. Automatic authorisation is opt-in and recorded separately from human approval.
- **Project details** shows extraction and recognition progress, video preview, and cancellation or retry when available.
- **English transcript** plays segments, edits dialogue, displays quality warnings, records review decisions and exports TXT, JSON, SRT and VTT. Approval publishes an immutable reviewed JSON.
- **Tamil localisation** selects speaking style, region, terminology policy and quality mode. Review an estimate, explicitly confirm the spending cap and external text processing, then queue the translation. Use the bilingual studio to inspect findings, edit or regenerate cues, revalidate changes, and approve a dubbing script.
- **Tamil dubbing** uses the current approved Tamil revision. Generate speech, listen to cues, adjust pace or start position as needed, and choose a mix. Render and preview the MP4, review any warnings, then approve the render and download the MP4, Tamil mix, subtitles or quality report. [Step 3 setup](docs/STEP_3_SETUP.md)
- **Settings** shows local services, model and provider availability, configured budget, and estimated daily translation usage.

The API, worker and storage share the configuration in [backend/.env.example](backend/.env.example). The Step 1 default is Faster Whisper `small.en` on CPU INT8. Preparing its weights requires a one-time download. Runtime inference uses local weights. Step 1 and ordinary tests require no service credentials. To enable live Tamil translation, configure `OPENAI_API_KEY` in the backend environment and set positive `TRANSLATION_JOB_BUDGET_USD` and `TRANSLATION_DAILY_BUDGET_USD` limits. Restart both the API and worker after changing the environment. Per-stage OpenAI models and pricing overrides are described in the [cost-control guide](docs/API_COST_CONTROL.md).

Step 1 is verified on Windows and Step 2 is verified with offline provider fixtures and mock SDK transport. Live OpenAI output quality and native Tamil speaker review remain unverified. [Step 1 audit](docs/STEP_1_FINAL_AUDIT.md), [Step 2 test report](docs/STEP_2_TEST_REPORT.md)

Prepare Step 3 models once from the project root. Tamil Whisper is optional for automated cue checks. Add `-WithSeparation` for local Demucs background separation, or keep the default Tamil dialogue-only mix.

```powershell
./scripts/prepare-dubbing.ps1 -WithTamilAsr
```

You can prepare two Tamil voices. Use English cue speaker labels, select the matching voices in **Tamil dubbing**, and override a voice on an individual cue if necessary. [Model compatibility](docs/MODEL_COMPATIBILITY.md)

## Verify

```powershell
./scripts/run-tests.ps1
./scripts/run-tests.ps1 -Browser
```

Install Chromium via Playwright before using `-Browser`, or set `TAMIL_DUB_BROWSER=chrome` for an installed Chrome. [Step 1 quality standards](docs/QUALITY_STANDARDS.md) covers local inference and reference scoring. [Step 2 quality standards](docs/TRANSLATION_QUALITY_STANDARDS.md) covers translation review.

For the manual click-through, expected results and offline test commands, see the [user guide](docs/USER_GUIDE.md). The [release checklist](docs/FINAL_RELEASE_CHECKLIST.md) tracks the outstanding live-provider and language-quality checks.

## Roadmap

1. Local English transcription, review and export.
2. Context-aware Tamil translation, glossary and bilingual review.
3. Tamil speech, mixing and video generation.
4. Production deployment, authentication and broader quality evaluation.

Run TamilDub on localhost with trusted media. It has no multi-user authentication. Approved dialogue is sent to OpenAI only for explicitly authorised translation operations. [Architecture](docs/ARCHITECTURE.md), [implementation status](docs/IMPLEMENTATION_STATUS.md), [Step 4 handoff](docs/STEP_4_HANDOFF.md)
