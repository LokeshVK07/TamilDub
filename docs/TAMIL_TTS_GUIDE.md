# Tamil speech synthesis

The supported voices are Piper Rasa Tamil male and the optionally prepared Rasa Tamil female, both with 22,050 Hz mono output on the tested CPU. The worker uses `speech_text`, applies available pronunciation hints, normalizes Tamil text to NFC and splits long inputs at grapheme boundaries. Display and subtitle text stay independently versioned in Step 2.

Use **Load voice sample** to hear the installed model. Assign speakers in the English transcript, then set the default and per-speaker voices before synthesis. A cue voice override regenerates only that cue. Revise the Tamil translation when different wording is needed to fit. Code-switching, names and numbers should receive human listening review. Speaker identification is manual.

Piper was selected for a small local voice package and CPU operation with isolated dependencies. Indic Parler is a possible future option with a larger model and runtime footprint. This release exercises Piper on Windows. [Voice provenance](https://huggingface.co/tinisoft/piper-ta_IN-rasa_male-medium) · [Test report](STEP_3_TEST_REPORT.md)
