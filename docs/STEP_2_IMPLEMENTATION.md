# Step 2 implementation

| Workstream | Verification target |
| --- | --- |
| Step 1 closure | Rerun Windows regression, FFmpeg and real Whisper. Check approval artifact linkage |
| Data and queue | Additive migration, immutable snapshots, existing worker leases and job controls |
| Provider and cost | Structured Responses adapter, explicit consent, bounded budget ledger, caching and retry recovery |
| Language workflow | Context, profiles, glossary, translation, localisation, independent review and bounded repair |
| Review and exports | Bilingual editing, revision checks, revalidation, historical artifacts and Step 3 contract |
| Delivery | Isolated integration and browser tests, configuration, privacy and known limitations |

## Delivered architecture

`backend/app/translation` implements readiness, source integrity, context, terminology, translation, localisation, verification, bounded repair, API budgeting, exports, approval and translation routes. `frontend/src/translation` implements setup, estimate confirmation, glossary editing, run history, bilingual cues, job progress, revision selection and exports. The existing worker dispatcher reuses the Step 1 lease, cancellation, retry and recovery. Translation progress and failure leave the English project status intact. The migration adds run, cue, revision, glossary, estimate, usage and request checkpoint tables.

A run freezes the approved English artifact, glossary, profile, model roles, pricing and prompt version. The API can finish a run as a reviewable draft, publish an approved revision, or keep a stale run as historical. Edits use optimistic revision checks. Revalidation verifies changed Tamil without rewriting it. Regeneration can target selected cues. Glossary refresh forks a separate run and regenerates affected cues. All depend on a fresh estimate and explicit authorisation when a provider may be called.

The public API includes project translation readiness, estimate, creation, list and glossary routes. Run routes return status, bilingual segments, usage, quality, revisions and artifacts and support regeneration, revalidation and approval. Existing job cancellation, retry and artifact download endpoints are reused. The OpenAPI page shows typed models and the [translation architecture](TRANSLATION_ARCHITECTURE.md) documents worker flow.

Actual provider execution and native Tamil evaluation require separate evidence. Speech duration is a text estimate, and the studio remains scoped to localhost. See [cost controls](API_COST_CONTROL.md), [verification](STEP_2_TEST_REPORT.md) and [Step 3 handoff](STEP_3_HANDOFF.md).
