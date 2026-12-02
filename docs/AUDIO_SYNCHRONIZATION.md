# Audio synchronization

Approved video-relative millisecond timestamps define the source timeline. The worker measures decoded TTS WAV samples and their sample rate first. Positions are mapped onto a 48 kHz PCM mix, with the video duration bounding all audio. The original audio stream offset is applied when placing background or original audio.

A cue starts at its approved position or a valid operator override. A short overrun may use pitch-preserving adjustment within the configured speed cap. Remaining overflow or overlap blocks render and identifies affected cues. The pipeline preserves the synthesized utterance and tail. Operators can adjust pace or start position, or shorten the approved translation when necessary. Captions follow the fitted render timeline using the approved Tamil subtitle text.
