# Dubbing quality standards

Review each actual cue for intelligibility, names, numbers, code-switching and delivery. Automated Tamil Whisper compares recognized tokens with the intended utterance and flags a token error ratio above 0.35. Recognition disagreement can come from either model. When a recognizer is unavailable, review the cue manually. Automated checks verify readable and audible PCM, sample-derived placement, overlap and overrun constraints, and matching caption intervals.

Tamil recognition uses a bounded single decode per window. A missed or uncertain match can pause automatic processing for listening review. See the [human-speech benchmark](FINAL_QUALITY_REPORT.md#follow-up-checks-with-published-human-speech) for observed disagreements on real speech.

FFmpeg measures the normalized mix against a target of −16 LUFS and −1.5 dBTP. The video is probed and fully decoded before it becomes available. Review alignment, clipped syllables, residual original speech, music and abrupt transitions in the final MP4. The browser requires acknowledgement of render warnings before approval. Human evaluation across speakers, genres and mixed-language dialogue remains open.
