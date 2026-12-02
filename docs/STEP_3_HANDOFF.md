# Step 3 handoff

Step 1 supplies the immutable source video, selected-stream original PCM24 WAV, metadata and approved English transcript. Step 2 supplies approved Tamil dialogue, subtitle deliverables and the `DUBBING_SCRIPT` artifact. The repository uses a shared SQLite queue in `backend/app/workers`. The dispatcher routes durable work to the transcription pipeline or `app/translation/pipeline.py`. Step 3 can extend the dispatcher and lease model with its own job type.

## Retrieve the current approved input

1. Call `GET /api/v1/translations/{run_id}` and require `status == "approved"`, a positive `approved_revision`, and `dependency_status == "current"`.
2. Call `GET /api/v1/translations/{run_id}/artifacts` with no revision selector and locate `DUBBING_SCRIPT`. Require matching revision, `historical == false` and a valid artifact checksum.
3. Download through `GET /api/v1/artifacts/{id}/download` and validate using the strict `DubbingScript` Pydantic model in `backend/app/translation/schemas.py`. Revalidate the run and artifact after long processing before publishing any derived output.

An explicitly selected older revision may be used as historical reference. Its artifact is immutable and must not be substituted for the currently approved run. If English text, source timeline metadata or the glossary changes, the current dependency check fails. Tamil editing creates a new revision and clears approval until revalidation and approval finish.

## Contract and timing

The script uses schema version 1 and records project and run UUID, translation sequence, approved revision, exact source transcript version and fingerprint, source and target languages, full duration, localisation profile, glossary fingerprint, and the video timeline. It contains one ordered entry for every English cue.

Each entry includes original source cue and translation cue IDs, their revisions, English and Tamil text fingerprints, `start_ms`, `end_ms`, available duration, approved English, Tamil display text, Tamil subtitle text and Tamil speech text. It also contains pronunciation hints, nullable speaker and emotion fields, speaking style, estimated duration with method and status, and the approval verification record. Keep these IDs and the approval revision in downstream artifacts. Use speech text for synthesis and subtitle text for visual cues.

Canonical units are integer milliseconds from the video playback origin. Step 1 extracts the selected source audio at its native timing and tracks the difference from the playback origin via media metadata. Retrieve source and original audio via `GET /api/v1/projects/{id}/artifacts` using `SOURCE_VIDEO` and `ORIGINAL_AUDIO`; files are project-scoped under `input/<upload-token>/` and `runs/<job-id>/<claim-token>/audio/`. Use the saved audio offset when aligning the extracted track. Do not assume gaps between cues can be removed. Current Tamil subtitles use English source cue timing. The heuristic duration is advisory and must be replaced by measured synthesised audio duration.

## Persistence and future boundaries

Step 2 tables include translation runs and their frozen source, profile, context and glossary, segment rows with issue state and revisions, immutable revision and export records, curated glossary entries, estimates, usage and validated checkpoints. Files are registered through existing project artifacts under `translations/<run-id>/revisions/<revision>/`. The API verifies registered translation file checksums. See [database migration](../backend/migrations/versions/0002_tamil_translation_storage.py) and [Step 2 architecture](TRANSLATION_ARCHITECTURE.md).

Keep Step 3 synthesis, pronunciation checks, actual timing measurement, timeline fitting and FFmpeg mixing as distinct services. Store measured durations and dependency fingerprints in Step 3 state. Use a separate durable job and protect publication with the same ownership mechanism. Test with synthetic, lawful fixtures and separately evaluate native Tamil pronunciation. The app is localhost-only. Existing Step 2 network spending gates must stay intact; an approved dubbing script is sufficient input for synthesis without a new translation request.

Run `./scripts/run-tests.ps1 -Browser` for offline regression and add the real Whisper fixture when available. Step 1's broader accent and media coverage and Step 2's live-provider/native Tamil validation are documented limitations. [Step 1 audit](STEP_1_FINAL_AUDIT.md), [Step 2 verification](STEP_2_TEST_REPORT.md)
