# Transcription pipeline

1. A bounded multipart upload is staged under a project UUID. FFprobe validates its container, duration and streams. A SHA-256 checksum and media metadata are committed with the original file.
2. The worker leases the queue entry and verifies the registered source and metadata checksums. It extracts the selected audio stream as 24-bit PCM WAV at its original rate and channel count. The speech copy is 16 kHz mono signed 16-bit PCM.
3. When an original is unlikely to play in browsers, the worker tries an H.264/AAC MP4 preview. A conversion failure leaves the source available and does not halt recognition.
4. The worker loads the verified local model and consumes its lazy segment generator. It records raw segments, ASR words, model settings and the audio timeline mapping.
5. Structural checks create ordered dialogue records. Quality heuristics flag uncertain text and timing. The worker commits the transcript and artifact records only after writing the exports. Empty recognition produces a no-speech report and no subtitle cues.

Audio timestamps are mapped using `selected_audio_start - container_playback_start` in milliseconds. A missing audio start falls back to the container start and produces a review warning. Crossing-boundary dialogue is clipped and flagged. Dialogue wholly outside the playable timeline is excluded and counted. The WAV retains decoded samples, while the timeline mapping is applied to ASR output. Preview duration is checked against the source. Edit lists, discontinuous stream timestamps, encoder delay and uncommon variable-timing inputs can require closer review.

The worker updates stage weights after completed work and uses yielded speech positions for progress inside recognition. Model loading and FFmpeg stages display indeterminate progress. A separate heartbeat renews the lease during native processing. FFmpeg can be terminated at a polling boundary. Whisper cancellation is cooperative between model calls or yielded segments.

Checkpoints contain validated source and metadata hashes, 24-bit and 16 kHz audio identities, raw ASR and validated segments. Reuse requires matching input fingerprints and output SHA-256. Attempts write to claim-specific paths. Stale workers cannot publish or replace a recovered worker's files. Expired claims automatically requeue with a bounded delay if attempts remain. Other recoverable errors use the Retry action. An inference call interrupted before its checkpoint starts again on retry.

Export files are written via atomic replacement, then registered with the database transaction. Uncommitted files have no public artifact ID. Interrupted worker output can leave unreferenced files inside its project; project deletion removes them. Interrupted uploads are cleared after the upload reservation expires and the API checks reservations. Pending project deletion can be retried after files are released.
