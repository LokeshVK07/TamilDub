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
