"""Compare prepared local Tamil voices and recognition models with synthetic phrases."""

import argparse
import time
from pathlib import Path

from app.core.config import Settings
from app.dubbing.audio import read_pcm
from app.dubbing.voice import Piper, TamilVerifier
from app.services.storage import atomic_write, json_bytes

PHRASES = (
    ("conversation", "வணக்கம். இன்று நாம் தமிழில் பேசலாம்."),
    ("currency", "மொத்தம் இருபத்து ஐந்து ரூபாய்."),
    ("code_switching", "இந்த வீடியோவில் Python பயன்படுத்துகிறோம்."),
    ("question", "உங்களுக்கு இது புரிந்ததா?"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    settings = Settings()
    verifiers = {
        name: TamilVerifier(settings.model_copy(update={"dubbing_asr_model": name}))
        for name in ("tiny", "base")
    }
    if not all(verifier.ready() for verifier in verifiers.values()):
        parser.error("Prepare both multilingual Whisper tiny and base models first.")
    report = []
    for voice_id in ("rasa-male", "rasa-female"):
        voice = Piper(settings, voice_id)
        identity = voice.identity()
        for label, text in PHRASES:
            output = args.output / f"{voice_id}-{label}.wav"
            start = time.perf_counter()
            voice.synthesize(text, 1, output, lambda: None)
            duration = round(time.perf_counter() - start, 3)
            samples, rate = read_pcm(output, max_seconds=20, required_channels=1, audible=True)
            results = {}
            for name, verifier in verifiers.items():
                start = time.perf_counter()
                result = verifier.verify(output, text, lambda: None)
                results[name] = {**result, "elapsed_seconds": round(time.perf_counter() - start, 3)}
            report.append(
                {
                    "voice": identity,
                    "case": label,
                    "file": output.name,
                    "expected": text,
                    "synthesis_seconds": duration,
                    "audio_seconds": round(len(samples) / rate, 3),
                    "sample_rate": rate,
                    "verification": results,
                }
            )
            print(f"{voice_id} {label}: {len(samples) / rate:.3f}s audio", flush=True)
    atomic_write(args.output / "evaluation.json", json_bytes(report))


if __name__ == "__main__":
    main()
