# Step 2 verification

Windows, Python 3.12.3, Node 24.22.1, FFmpeg/FFprobe 9.1, Chrome, Faster Whisper `small.en` CPU INT8 and OpenAI Python SDK 3.60.0 were used.

| Check | Result |
| --- | --- |
| Backend regression and integration | 42 passed, including the opt-in real Whisper test. The live OpenAI test was skipped. |
| Frontend unit tests | 7 passed |
| Chrome end-to-end | 2 passed |
| Ruff, ESLint, TypeScript and Vite | Passed |
| Alembic and SQLite integrity | Schema checked after additive migration `0002` |
| Provider testing | Offline SDK mock and fixture-provider workflows. Zero billable calls. |

## Reproducible commands

```powershell
./scripts/run-tests.ps1 -Browser -RealModel
```

The test run used `TAMIL_DUB_BROWSER=chrome`, the existing local Whisper cache via `TAMIL_DUB_REAL_MODEL_CACHE`, and an isolated synthetic clip via `TAMIL_DUB_REAL_MODEL_VIDEO`. Tests used temporary project databases and file storage. Real OpenAI tests were excluded by their explicit authorisation gate. The browser server uses test-only providers for both queues.

The original Step 1 regression run recorded 23 backend tests, 5 frontend tests and 1 passing Chrome workflow. Step 2 adds an approved English artifact integration, consent and budget gates, mock SDK transport, cache reuse, deterministic repair, malformed batch handling, glossary refresh, confirmed checkpoint recovery, source changes during translation, revised Tamil revalidation, historical approval and dubbing-script checks. Adversarial fixtures exercise numeric, currency, negation and identifier regressions. A multitrack media fixture verifies nonzero container origin and extracted English-track rate.

## Migration and local operation

Applied additive migration `0002` to an isolated Step 1 database and checked that Alembic produced no pending schema changes. Also applied it to the workspace database after creating a SQLite backup under `.tools/`. Compared the original Step 1 project, job, segment and artifact rows before and after. SQLite integrity and foreign-key checks passed. No existing project media was used in the test suites.

The separate-process smoke test started the API, frontend and worker using isolated storage and real Whisper. The frontend dependency audit reported zero vulnerabilities. Python dependency consistency passed via `pip check`.

## Browser workflow

The English workflow covers upload, processing, interval playback, editing, approval, subtitle download and deletion. The Tamil workflow uses a deterministic translation provider and verifies budget/consent gates, Tamil rendering, editing across refresh, revalidation, approval, mobile viewport and the exact approved dubbing-script text and timeline. Both tests remove their own projects.

## Language quality and spending

No billable OpenAI requests were made. The real adapter was checked through the actual SDK with a mock HTTP transport and structured response usage fields. The app’s external provider credentials, model access and live output quality remain unverified. No native Tamil reviewers evaluated the output in this session. The [quality guide](TRANSLATION_QUALITY_STANDARDS.md) describes the rubric and versioned evaluation prompts. The [Step 1 audit](STEP_1_FINAL_AUDIT.md) reports the separate real human audiobook check.

The passing backend suite emits a Starlette/AnyIO TestClient deprecation warning. Some Windows localhost verification requires running outside this workspace's sandbox because of socket-pair restrictions.
