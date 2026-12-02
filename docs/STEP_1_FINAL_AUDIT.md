# Step 1 closure

**STEP 1 READY FOR STEP 2 WITH DOCUMENTED NON-BLOCKING LIMITATIONS.**

Reran the original Windows baseline before integration. All 23 backend, 5 frontend and 1 Chrome tests passed, including FFmpeg extraction and an actual CPU Faster Whisper run. Ruff, TypeScript, the production build and Alembic schema checks passed. The original runtime database and media were outside the verification fixtures. See [baseline test report](TEST_REPORT.md).

## Audit

| Area | Evidence |
| --- | --- |
| Media timeline | Tests exercise original source bytes, a delayed audio track, a nonzero container origin with two audio tracks and an independently checked 48 kHz selection, generated browser preview, HTTP byte ranges and segment interval playback. |
| Source integrity | Step 2 integration first creates, transcribes, reviews and approves a real Step 1 fixture. It validates the resulting file digest, approved version, duration, canonical timestamps, stable IDs, ordering, revisions and English text fingerprints. Tampered approved exports are rejected at download or ingestion. |
| Recovery | Existing queue tests cover competing workers, cancellation, lease expiry and stale ownership. Integration tests demonstrate checkpoint reuse after an export error and regeneration after a corrupted checkpoint. |
| Local protection | Inspected UUID path resolution, symlink checks, allowed container and protocol lists, upload bounds, origin validation, secret redaction and project deletion. The runtime remains intended for trusted localhost use. |
| Compatibility | Step 2 adds a migration and uses the existing queue. Translation jobs leave the English project status and Step 1 job UI intact. English artifacts retain their existing listing and download contracts. |

The approval snapshot and shared queue integration required stronger download verification and separate job status semantics. Step 1 project views now select the latest transcription job even if a translation is active or failed.

## Human-speech check

Ran the locally installed `small.en` on three reference-aligned LibriSpeech clean audiobook excerpts with the original corpus references. These are excerpts from a single speaker and chapter. The corpus is derived from LibriVox and published under CC BY 4.0. [LibriSpeech corpus and attribution](https://www.openslr.org/12/), [sample subset and reference IDs](https://huggingface.co/datasets/hf-internal-testing/librispeech_asr_dummy)

| Clip | Audio seconds | Reference words | Substitutions | WER | Invalid timestamps |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1272-128104-0000 | 5.855 | 17 | 1 | 5.88% | 0 |
| 1272-128104-0001 | 4.815 | 10 | 1 | 10.00% | 0 |
| 1272-128104-0002 | 12.485 | 32 | 0 | 0.00% | 0 |
| Aggregate | 23.155 | 59 | 2 | 3.39% | 0 |

Each run used the same CPU INT8 configuration. Inference plus model loading took approximately 4.6–5.2 seconds per clip. There were no insertions or deletions. The reference name check for “Quilter” found no missing match where applicable. The clips do not establish accuracy for accents, conversational or noisy speech, technical tutorials, music, or near-limit recordings.

From the backend directory run `python -m scripts.evaluate_transcription input.wav reference.txt --term Quilter` in the project environment. The CLI reports WER, name/term checks, numeric and negation tokens, timing validity and processing time. It uses the [existing normalisation policy](QUALITY_STANDARDS.md). Check factual substitutions manually when evaluating approved dialogue.

Remaining P1 work includes broader reference evaluations and less common timeline cases such as unusual container edit lists and stream discontinuities. CUDA, macOS, Linux and public deployment hardening remain P2. The integrated tests found no blocking source-contract or Windows transcription issue.

The Step 3 regression reran real CPU English transcription, the original project lifecycle, audio-offset cases, approval and export checks. Migration `0003` preserved all Step 1 and Step 2 rows, and dubbing artifacts remain separate from the English export list. [Step 3 regression results](STEP_3_TEST_REPORT.md)
