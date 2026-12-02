# Tamil speech synthesis

The supported voice is Piper Rasa Tamil male, medium, with 22,050 Hz mono output on the tested CPU. The worker uses `tamil_speech_text`, applies available pronunciation hints, normalizes Tamil text to NFC and splits long inputs at grapheme boundaries. Display and subtitle text stay independently versioned in Step 2.

Use **Load voice sample** to hear the installed model. In a run, listen to each cue, adjust its pace within the allowed range, regenerate the affected cue and check the timeline. Revise and reapprove the Tamil translation when a different wording is needed to fit. Code-switching, names and numbers should receive human listening review. The installed voice inventory has one voice and the pipeline has no speaker diarisation.

Piper was selected for a small local voice package and CPU operation with isolated dependencies. Indic Parler is a possible future option with a larger model and runtime footprint. This release exercises Piper on Windows. [Voice provenance](https://huggingface.co/tinisoft/piper-ta_IN-rasa_male-medium) · [Test report](STEP_3_TEST_REPORT.md)
