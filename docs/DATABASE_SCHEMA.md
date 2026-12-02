# Database schema

The diagram shows the original transcription tables. Migration `0004` adds one workflow per project, referencing existing job, translation, dubbing and render records. It also stores default speaker assignments on the dubbing run and optional voice overrides on a speech cue. [Final architecture](FINAL_ARCHITECTURE.md)

```mermaid
erDiagram
    PROJECTS ||--o{ JOBS : queues
    PROJECTS ||--o{ SEGMENTS : contains
    PROJECTS ||--o{ ARTIFACTS : records
    PROJECTS {
        string id PK
        string status
        int transcript_version
        int approved_transcript_version
    }
    JOBS {
        string id PK
        string project_id FK
        string status
        string claim_token
        float lease_expires_at
        json checkpoint_json
    }
    SEGMENTS {
        string id PK
        string project_id FK
        int segment_index
        int revision
        int start_ms
        int end_ms
    }
    ARTIFACTS {
        string id PK
        string project_id FK
        string type
        int version
        string checksum
    }
    WORKERS {
        string id PK
        float heartbeat_at
    }
```

Projects also store stream metadata and the upload reservation. Jobs record attempts, retry windows, stage, progress and cancellation. Segments preserve original text, ASR word timings, diagnostic flags and the editable source text. Artifacts record a relative path, MIME type, byte size, SHA-256 checksum and input fingerprint. Workers report heartbeats for runtime readiness.

The initial [Alembic migration](../backend/migrations/versions/0001_initial_tamildub_schema.py) owns the schema. Foreign keys and WAL are enabled at connection setup. The unique active-job index covers queued and running states per project. Segment order and artifact version are unique within their respective project and type. Database clocks store UTC Unix seconds and the API serialises dates as ISO 8601 UTC. Dialogue uses integer milliseconds independently of database clocks. Deletion cascades across project-owned tables. Keep SQLite and its WAL files together. Back up the database and files as a consistent snapshot while the API and worker are stopped.
