# Final test report

## Reproducible checks

- Windows offline regression and Chrome workflows use `./scripts/run-tests.ps1 -Browser`, with `TAMIL_DUB_BROWSER=chrome` if Chrome is installed. Tests exercise actual FFmpeg and isolated SQLite state. Provider transport is mocked.
- The real-model Windows regression uses `./scripts/run-tests.ps1 -Browser -RealModel` with prepared weights and `TAMIL_DUB_REAL_MODEL_VIDEO`, `TAMIL_DUB_REAL_MODEL_CACHE` and `TAMIL_DUB_REAL_DUBBING_MODELS` set. Set `TAMIL_DUB_REAL_CHAIN=1` to enable the additional female-voice pipeline fixture. The runner excludes the separately authorised live OpenAI test.
- Migration `0004` applied on an isolated database and the workspace database. The workspace backed up SQLite first and compared all original column values in 15 tables. Integrity and foreign-key checks passed.
- The single-terminal launcher started the API, worker and frontend with a storage path containing spaces, served the frontend and proxied the API, and stopped without leaving listening processes on its test ports.

The Windows full regression passed **51 backend tests, 7 frontend tests and 3 Chrome workflows**. Ruff, Alembic, ESLint, TypeScript and the production build passed. The paid test was excluded. The archived-source install was also exercised in a Windows directory with spaces. The test exposed the standalone npm wrapper's layout and verified that setup now supports it. The launcher publishes its ready message after checking the browser page and proxied API, and shutdown released both test ports.

## Actual test media

The real-chain fixture transcribed local English audio with Faster Whisper, accepted deterministic Tamil translations, generated female Tamil Piper speech, checked the cues with multilingual Whisper `base`, fitted them and rendered with FFmpeg. The source and output both measured 7.473 seconds. The MP4 preserved H.264 video and had one default Tamil AAC audio stream. Chrome decoded and played the MP4 at 640×360. The stored SHA-256 matched the retained file. The mix measured −16.01 LUFS and −4.48 dBTP. Tamil recognition matched one fixture cue and flagged the other at 0.50 token error ratio. The test exercised the listening-review acknowledgement without assigning a human quality score.

Two distinct Tamil voice packages generated playable WAVs and the residual detector flagged synthetic English but returned no confident finding on a tone. A standalone 300-second mix passed final media validation. [Speech comparison](FINAL_QUALITY_REPORT.md) · [Performance](FINAL_PERFORMANCE_REPORT.md)

Paid OpenAI and native-speaker acceptance remain unverified. The test provider's outputs support workflow testing only.
