# Final architecture

```mermaid
flowchart LR
    UI[React studio] --> API[Local FastAPI]
    API --> DB[(SQLite workflow and jobs)]
    DB --> W[Worker with job leases]
    W --> E[English Whisper]
    W --> T[Budgeted OpenAI text translation]
    W --> S[Local Piper and optional Whisper checks]
    W --> M[Demucs and FFmpeg where selected]
    W --> A[Versioned project artifacts]
    A --> API
```

The automatic workflow has a single row per project. It references existing queue jobs and translation, dubbing, and render revisions. The worker advances stages using the same SQLite write transaction as any new child job. The API starts the paid child only after a source-specific quote and explicit consent. Existing worker claims, cancellation, checkpoint and budget-reservation logic still govern execution.

A separate automatic policy permits structurally verified snapshots to move downstream. An English automatic snapshot comes from a checksummed current English revision, and the translation stores its exact snapshot and fingerprint. The automatic Tamil script has an explicit automatic authorisation value, distinct from a human-approved revision. Source and glossary changes invalidate dependent work. Speech and mix edits invalidate current renders and preserve historical files.
