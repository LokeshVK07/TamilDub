# Decisions

- The backend uses a small set of cohesive modules and then groups API, storage, pipeline and worker responsibilities by package. The folder layout avoids a separate file for individual ORM models or subtitle formats.
- SQLite WAL and short immediate write transactions enforce global and per-project work limits. Random leases prevent stale publication after recovery. The heartbeat is independent of FFmpeg or ASR progress.
- Upload and attempt files use scoped directories. Model downloads are explicit and worker inference is offline. A prepared tokenizer is required to avoid remote fallback.
- Faster Whisper receives NumPy samples from the validated mono PCM16 speech WAV. This avoids a second decode step and the PyAV API change observed with Faster Whisper 1.2.1 and PyAV 19.0.2.
- Exports use immutable revision directories with database IDs. Approval creates a new transcript version even when dialogue text is unchanged so earlier files remain immutable. Segment edits use optimistic revision checks and review acknowledgement is explicit.
- Project re-transcription is available for no-speech results. Completed dialogue stays immutable at the raw ASR layer and remains editable through review; a revised recognition attempt for a project containing dialogue requires a separate project in Step 1.
- Playback timestamps use the container playback origin. Exact synchronisation across arbitrary media edit lists or timestamp discontinuities needs further validation.
