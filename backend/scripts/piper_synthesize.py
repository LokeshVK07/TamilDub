"""Entry point executed by the isolated Piper environment."""

import json
import sys
import wave

from piper import PiperVoice, SynthesisConfig


def main():
    model, request, output = sys.argv[1:]
    with open(request, encoding="utf-8") as handle:
        data = json.load(handle)
    voice = PiperVoice.load(model, use_cuda=False)
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(voice.config.sample_rate)
        config = SynthesisConfig(length_scale=1 / data["rate"], normalize_audio=True)
        for index, chunk in enumerate(data["chunks"]):
            if index:
                audio.writeframes(b"\x00\x00" * (voice.config.sample_rate * 90 // 1000))
            for sentence in voice.synthesize(chunk, syn_config=config):
                audio.writeframes(sentence.audio_int16_bytes)


if __name__ == "__main__":
    main()
