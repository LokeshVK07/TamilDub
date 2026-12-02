# Implementation status

## Step 1

| Requirement | Location | Verification |
| --- | --- | --- |
| Local API, separate worker, React studio | `backend/app/serve.py`, `backend/app/workers/runner.py`, `frontend/src/main.tsx` | Windows API and Vite startup, browser workflow, real worker smoke |
| Schema, persistence, project creation, list and deletion | `backend/migrations`, `backend/app/services/projects.py` | Fresh migrations, WAL and foreign keys, project lifecycle and isolated deletion |
| File and media validation, immutable source and metadata | `backend/app/services/media.py`, `storage.py`, `projects.py` | Real FFprobe, malformed and oversized upload handling, media duration and missing audio, source byte comparison |
| Original PCM24 WAV, mono 16 kHz PCM16 and preview | `backend/app/services/media.py`, `app/pipelines` | Windows FFmpeg extraction and MKV preview, HTTP Range and audio offset integration |
| Faster Whisper, words, quality flags and no speech | `backend/app/services/whisper_engine.py`, `transcript.py` | Real CPU INT8 inference, deterministic diagnostics and no-speech processing |
| Job leasing, claim races, cancellation, retry and recovery | `backend/app/workers/job_queue.py`, `runner.py` | Competing workers, stale ownership rejection, queued and running cancellation, valid and invalid checkpoint reuse |
| Dialogue editor, revision conflict protection and approval | `backend/app/services/projects.py`, `frontend/src/TranscriptPage.tsx` | Concurrent edit conflict, persisted browser edit, explicit approval, invalidation after edit |
| JSON, TXT, SRT, VTT and quality exports | `backend/app/services/transcript.py`, `app/api/v1.py` | Current and historic versions, subtitle escaping, browser download and immutable approved output |
| Local application boundary | `backend/app/main.py`, `storage.py`, `media.py` | Trusted host and write-origin controls, UUID storage containment, local inputs and bounded execution |
| Setup and CI | `scripts/`, `.github/workflows/step-1.yml` | Windows setup and checks run locally. macOS/Linux launch and hosted CI are unverified in this workspace |
| Accuracy evaluation | `backend/scripts/wer.py`, `QUALITY_STANDARDS.md` | 17-word synthetic smoke test scored. Representative evaluation remains open |
| Tamil translation | `backend/app/translation`, `frontend/src/translation` | Step 2 implemented. Offline integration and SDK mock verification, with live-provider quality still open |

## Verification limits

Windows CPU INT8 and Chrome were exercised. CUDA, macOS and Linux were outside the available local test environment. The smoke test covers clean synthetic speech. Accent, technical vocabulary, music, background noise and multi-speaker evaluation still require representative reference recordings. Media coverage is focused on common codecs, with limited testing of edit lists, variable timing and unusual stream metadata. Cancellation during native inference becomes effective when the engine yields control. General recognition replacement for projects that already contain dialogue requires a new project. Public deployment requires authentication and additional isolation.

## Step 2

| Step 2 requirement | Implementation and evidence |
| --- | --- |
| Source snapshots and versioning | `source.py`, migration `0002`, real approved Step 1 artifact ingested in integration tests |
| Context, glossary and profiles | `pipeline.py`, `linguistics.py` and glossary routes; layered fixture runs and glossary refresh tested |
| OpenAI and spending | `provider.py` and `budget.py`; mocked SDK request, zero/cap/consent/uncertain boundaries tested |
| Verification, repair and cache | Provider schemas, deterministic evaluation fixtures, repair, malformed batch and restart checkpoint tests |
| Bilingual review and approval | React translation routes, optimistic edit/review, revalidation, approval and stale-source tests |
| Subtitles and Step 3 contract | `exports.py` and strict `DubbingScript`; Tamil edit, timestamp preservation and artifact download tested |
| Actual Tamil language quality | Native Tamil evaluation and paid model checks remain open. See [Step 2 test report](STEP_2_TEST_REPORT.md). |

The [Step 1 closure audit](STEP_1_FINAL_AUDIT.md) adds clean human audiobook evidence from three short clips of one speaker.

## Step 3

| Requirement | Location and evidence | Limit |
| --- | --- | --- |
| Approved-source intake and history | `dubbing/source.py` and migration `0003`. Integration tests exercise approval, stale source rejection, versioning and historical download. | A new approved Tamil revision requires a new dubbing run. |
| Local speech, checks and review | `dubbing/voice.py`, `pipeline.py` and the React dubbing studio. Piper and multilingual Faster Whisper ran on Windows. | One bundled configuration, human intelligibility evaluation open. |
| Timeline, mixing and output | `dubbing/audio.py` and `render.py`. Real FFmpeg render, stream ranges, timeline bounds, captions and optional original track covered. | Background quality and unusual source timing still need broader material. |
| Recovery and release | Shared worker and SQLite queue, cue reuse, cancellation, committed artifact hashes, and optimistic edit checks. | Interrupted video encodes restart. Local testing covers Windows CPU and Chrome. |
| Step 4 | [Final checklist](FINAL_RELEASE_CHECKLIST.md) | Live provider, human quality, and wider deployment acceptance remain open. |

## Step 4

| Requirement | Implementation and evidence | Limit |
| --- | --- | --- |
| Automatic processing | `backend/app/workflow.py`, migration `0004`, and `frontend/src/Workflow.tsx`. Parent state drives existing children with separate consent and snapshot authorisation. | Reviews and paid consent pause the workflow. |
| Multiple voices | Pinned Rasa Tamil male and female Piper models, manual speaker labels, default, per-speaker and per-cue voice settings. | Automatic diarisation remains unverified and unavailable in the app. |
| Mix quality diagnostics | The runtime can reuse the local English recognizer to flag potential remaining dialogue on the retained background. | Sensitive to masking, music and recognizer confidence. Listening is still required. |
| Windows release tooling | Single-terminal launcher, local diagnostics, reproducible Git source archive and browser walkthrough. | Installer binaries, Docker runtime, and public deployment are outside verified local operation. |
