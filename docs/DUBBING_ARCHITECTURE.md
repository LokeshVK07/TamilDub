# Dubbing architecture

```mermaid
flowchart TD
    A[React studio] --> B[Versioned FastAPI]
    B --> C[(SQLite revisions and queue)]
    C --> D[Background worker]
    E[Approved dubbing script and original media] --> D
    D --> F[Piper speech and optional Tamil Whisper check]
    F --> G[Measured cue positions on the 48 kHz timeline]
    H[Original or Demucs background] --> I[FFmpeg audio mix]
    G --> I
    I --> J[Validated MP4, captions and reports]
    J --> K[Render review and approval]
    K --> C
```

SQLite links the immutable translation input, current speech cues, individual render versions and current approval. The filesystem stores original media and derived assets by project. Each queued job holds a lease and writes to attempt-specific paths. A validated artifact is registered only while the current lease and source remain valid. Artifact checksums support reuse, historical access and reconciliation.
