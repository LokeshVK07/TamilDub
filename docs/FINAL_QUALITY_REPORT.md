# Final quality report

## English recognition and translation

The Step 1 reference check measured 3.39% word error rate on 59 clean words from one audiobook speaker. The final Windows tests also exercise real English recognition, delayed audio, multitrack selection and timestamps. A representative English corpus and unusual media remain open. Offline translation regression checks factual failures, missing cues, consent, budget limits and authored revision history. Live provider text output and native Tamil translation evaluation remain open. [English audit](STEP_1_FINAL_AUDIT.md) · [Tamil translation audit](STEP_2_FINAL_AUDIT.md)

## Tamil speech comparison

Both pinned Piper voices generated four local 22,050 Hz phrases covering conversation, currency, code-switching and a question. Each WAV was decoded and evaluated by multilingual Whisper `tiny` and `base`.

| Case | Male tiny / base | Female tiny / base |
| --- | --- | --- |
| Conversation | 0.60 / 0.40 | 0.60 / 0.40 |
| Currency | 1.00 / 1.00 | 1.00 / 1.00 |
| Code-switching | 1.50 / 1.25 | 1.00 / 0.75 |
| Question | 1.00 / 1.00 | 0.33 / 0.33 |

These are token edit ratios on synthetic audio. `base` reduced disagreement on conversation and code-switching, and both models still flagged seven of eight outputs at the current threshold. Currency and code-switching need native listening. Keep the existing review threshold and default model until representative human review establishes what should change. To repeat the comparison after preparing both voices and recognition models, run `python -m scripts.evaluate_tamil_voices OUTPUT_DIRECTORY` from the backend.

The local English-residual diagnostic identified an audible English positive control and returned no confident finding on a pure tone. The result demonstrates both branches. It leaves residual sensitivity and false positives on real songs and mixed soundtracks open.

## Follow-up checks with published human speech

The first two eligible test clips per gender label were taken from each of the English and Tamil FLEURS archives, with different reference IDs. The audio and reference text were kept in ignored test storage. On four clean English clips, Faster Whisper `small.en` made six word edits across 88 reference words (**6.82% WER**).

On the four human Tamil recordings, the baseline verifier produced **60 edits across 48 words with tiny**, **37 with base**, and **42 with small**. Insertions can raise the ratio above 100%. The first two models flagged all four recordings, and small flagged three. A sample took several minutes with small during other local tests. The verifier now uses a single deterministic decode, caps generated tokens per Whisper window, and honours the configured CPU thread count. The model default and listening-review threshold were retained. The small sample leaves overall Tamil recognition accuracy open. [Google FLEURS snapshot](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd)

Demucs also processed a 7.473-second mixture of English speech and a generated three-note background. The local diagnostic found one English range in the input and returned no confident range on the non-vocal stem. The stem retained the input duration. This is one controlled mixture and leaves soundtrack listening and field performance open.
