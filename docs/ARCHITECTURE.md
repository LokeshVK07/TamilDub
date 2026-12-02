# Architecture

The diagram below shows the transcription foundation. See the [final architecture](FINAL_ARCHITECTURE.md) for translation, dubbing and automatic orchestration.

```mermaid
flowchart TD
  UI["React and Vite studio"] --> API["FastAPI /api/v1"]
  API --> DB[("SQLite projects, jobs, segments and artifacts")]
  API --> FS["Project-scoped filesystem"]
  W["Separate background worker"] --> DB
  W --> FS
  W --> FF["FFprobe and FFmpeg"]
  W --> ASR["Faster Whisper CPU INT8"]
  W --> EXP["Versioned JSON, TXT, SRT and VTT"]
  EXP --> FS
```

The backend starts at `app/main.py`, with typed routes in `app/api/v1.py` and shared contracts in `app/schemas.py`. The API validates uploads, persists source metadata and controls jobs. The worker claims a SQLite lease and runs `app/pipelines/transcription_pipeline.py`. Media, storage, ASR and transcript services live under `app/services`. `app/repositories.py` centralises persistence queries and `app/workers/job_queue.py` owns job state transitions. The frontend uses a typed fetch and XHR client and polls the project approximately every two seconds while active.

```mermaid
stateDiagram-v2
  [*] --> Created
  Created --> Uploading
  Uploading --> Created: invalid or expired
  Uploading --> Uploaded
  Uploaded --> Queued
  Queued --> Processing
  Queued --> Cancelled
  Processing --> Queued: recovered attempt
  Processing --> Cancelled
  Processing --> Failed
  Processing --> NoSpeech
  Processing --> NeedsReview
  Processing --> TranscriptReady
  Cancelled --> Queued: retry
  Failed --> Queued: eligible retry
  NoSpeech --> Queued: new attempt with same source
  NeedsReview --> TranscriptReady: review flags
  TranscriptReady --> TranscriptApproved: explicit approval
  TranscriptApproved --> TranscriptReady: edit
  TranscriptApproved --> NeedsReview: flagged edit
```

Deletion moves an inactive project to `deleting`, removes its dedicated directory, then cascades database records. Repeat deletion after an interrupted cleanup. One backend and one worker are the normal setup. A database transaction serialises competing worker claims and permits one global running job. Cancellation and the claim token guard publication.

Run the API and worker on the same local filesystem. The service supports model preparation, verification and local inference as separate operations. Runtime media paths remain private, CORS is restricted and browser origins are checked for state changes. Protect the machine and workspace from other users and avoid public deployment without authentication.
