# Step 3 implementation

Migration `0003` adds dubbing runs, speech segments and render revisions. The run stores the approved Step 2 revision, exact script checksum and source media identity. Cue edits use optimistic revision checks. A source change makes dependent runs stale and leaves historical renders available. Saves to timing, speech or mix invalidate current publication as applicable.

The API exposes readiness and voice samples, run creation, cue audio and edits, regeneration, timeline and quality views, mix settings, rendering, validation, approval and historical downloads under `/api/v1`. Model preparation reports the local setup command. API requests queue heavy work for the existing worker. The React studio links to these operations from the project workspace.

The worker checkpoints each successful cue and can reuse verified audio under the same project and exact cache key. Explicit regeneration requests fresh synthesis for selected cues. A render is published only after the mix, timing, MP4, and subtitle artifacts are verified. Failed or interrupted render attempts can restart from saved speech. The worker uses FFmpeg to multiplex an AAC Tamil mix and optionally an independent original audio track. Each render exports the MP4, audio, SRT, WebVTT and a JSON quality report with source and timing fingerprints.

[Architecture](DUBBING_ARCHITECTURE.md) · [Setup](STEP_3_SETUP.md) · [Tests](STEP_3_TEST_REPORT.md)
