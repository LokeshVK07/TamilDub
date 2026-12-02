# Step 3 test report

## Windows regression

Ran `./scripts/run-tests.ps1 -Browser -RealModel` with an isolated database, local English and Tamil model settings, and the Chrome Playwright channel. The backend collected 49 tests. Forty-eight passed, including 6 dubbing tests. The live OpenAI test was skipped. Seven frontend tests and both browser workflows passed. Ruff, TypeScript, ESLint, production build and Alembic checks passed. The integrated browser test approves English and fixture-translated Tamil, generates speech from a deterministic voice fixture, renders through FFmpeg, checks browser video metadata and Tamil captions, approves the render, and downloads the MP4.

Migration `0003` was checked on fresh and existing databases. A SQLite backup preceded the workspace migration. The existing rows in all 12 tables compared equal before and after migration. Integrity and foreign-key checks passed.

## Local model and render checks

The real integration test sends a fixture-approved Tamil revision through the installed Rasa voice, multilingual Whisper `tiny`, the sample-based timeline, and FFmpeg. Across two observed runs, Piper produced a 0.987- to 1.103-second 22,050 Hz mono cue. Tamil Whisper returned token error ratios of 1.0 and 1.5 and marked both for review. Ratios can exceed 1.0 when the recognizer inserts words. The cue began at sample 9,600 on the 48 kHz timeline. FFmpeg validated a 7-second MP4 with one default Tamil audio stream. The retained demo's WAV mix measured −14.56 LUFS and −1.50 dBTP.

In a separate small phrase check, Piper produced four lines of conversational Tamil, a currency amount, a code-switched line and a question. Output durations ranged from 0.987 to 2.183 seconds at 22,050 Hz. Tamil Whisper flagged all four, with token error ratios of 0.60, 1.00, 1.00 and 0.67. Each phrase took about 3.3–4.8 seconds for synthesis, verification and readback. The measurement tests the checker's warning path. Native-speaker intelligibility and translation quality remain unmeasured.

Real Demucs produced 176,400 stereo frames at 44.1 kHz from four seconds of speech plus a test tone. The non-vocal stem had an absolute sample peak of approximately 0.082. Separation, mixing and final MP4 validation took about 17 seconds on this fixture. This establishes that the local checkpoint executes and produces a usable stem. The amount of remaining speech and performance on real soundtracks require listening tests.

## Release limits

Step 2 provider usage was simulated. No paid requests, actual token charges, or external text transfers occurred. Step 3 inference and rendering used local media and models. The work verified Windows CPU and Chrome. Representative accents, production soundtracks, multilingual pronunciation, native Tamil review and other operating systems remain open. The Starlette test client emitted a dependency deprecation warning.
