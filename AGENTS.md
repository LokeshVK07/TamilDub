# TamilDub

TamilDub covers local English transcription and reviewed Tamil localisation. React uses the versioned FastAPI contract. Keep media and inference in the separate worker, track queue state in SQLite and treat the database as authoritative for transcript revisions. Preserve uploads and raw ASR evidence. Keep secrets, models and runtime media out of Git.

Step 2 lives in `backend/app/translation` and `frontend/src/translation`. Consume exact approved English exports, freeze source and glossary dependencies and publish immutable Tamil revisions. The shared worker must reserve provider spend before each request. Preserve zero-budget defaults, explicit user authorisation and backend-only secrets. Paid tests require separately explicit authorisation. CI and normal regression use offline fixtures.

Before delivering changes, run Ruff and pytest in backend, then npm run lint, npm run typecheck, npm test, npm run build and npm run e2e in frontend. Use isolated storage; real Whisper and real OpenAI checks are separate opt-ins. Step 3 consumes the current approved dubbing script described in [STEP_3_HANDOFF.md](docs/STEP_3_HANDOFF.md).

The Step 4 workflow is persisted by project and coordinates the existing worker jobs. Keep automatic authorisation distinct from human approvals in snapshots, reports and the UI. Use the shared provider estimates and reserves for automatic workflows. Retain immutable historical renders and invalidate current results when their dependencies change.
