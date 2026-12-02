# Transcription quality

Canonical dialogue requires positive duration, ordered starts and playable bounds. Potential overlap and repetition remain visible for review. Raw English recognition is preserved. Longer passages can split at word boundaries when the recognised text matches the timing evidence. Original ASR word timings remain linked to raw evidence after dialogue edits.

Review flags include low word probability, low average log probability, high no-speech probability, compression ratio, repeated text, long cues, missing timings, overlaps and uncertain offsets. Estimated VAD coverage can indicate possible missing dialogue when a substantial amount of detected voice falls outside recognised cue coverage. A track language tag can indicate possible non-English content. Forced English inference leaves language verification unknown. Therefore a user should check names, numbers, negations, omissions and timestamps against the video. Approval requires explicit review of flagged segments. Heuristic defaults are in `backend/.env.example`.

## Reference evaluation

Run `python -m scripts.wer reference.txt hypothesis.txt` from the backend directory. The scorer applies Unicode NFKC and case folding, preserves internal apostrophes, ignores surrounding punctuation and compares numbers in their written form. WER counts substitutions, deletions and insertions over reference words. No-speech material has no denominator and should be scored by whether spurious cues appear. Target ≤5% on clean narration is aspirational.

| Evaluation material | Additional checks |
| --- | --- |
| Clean English narration | Baseline WER, cue boundaries, missing dialogue |
| Indian, British and American English | Separate scores by accent, names, contractions |
| Technical terminology | Names, numbers, acronyms, negations |
| Fast dialogue and multiple speakers | Omissions, overlaps, timing |
| Quiet speech, background music and noise | VAD loss, spurious dialogue, timestamp drift |
| Long pauses and no speech | Unwanted cues during silence |

See [Test report](TEST_REPORT.md) for actual runs. A short synthetic clip is a pipeline smoke test and gives no representative accuracy estimate for this matrix.
