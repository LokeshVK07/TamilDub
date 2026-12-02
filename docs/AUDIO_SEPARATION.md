# Background audio

Tamil dialogue only is the default mix. Original audio between cues is an explicit alternative that masks original dialogue around known cue intervals, using padding and fades. Review untranscribed speech in the gaps. A separate original audio track can also be retained in the MP4.

The optional local Demucs `htdemucs` mode uses the non-vocal stem as the background. The mix can lower its gain during fitted Tamil cues with fades. The model can leave residual voices or remove parts of music and effects. The worker looks for confident English speech in retained background audio using the locally prepared English recognizer. A positive result provides time ranges in the quality report. Listen to separated and original-between-cues mixes before approving, including when the recognizer finds no speech. A failed separator stops the job and asks the operator to choose an alternate mode explicitly.

[Demucs source](https://github.com/facebookresearch/demucs) · [Test report](STEP_3_TEST_REPORT.md)
