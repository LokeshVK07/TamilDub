"""Offline reference evaluation for short, locally available speech clips."""

import argparse
import json
import re
import subprocess
import tempfile
import time
import wave
from collections import Counter
from pathlib import Path

from app.core.config import Settings
from app.services.whisper_engine import WhisperEngine
from scripts.wer import tokens, word_error_rate

NEGATIONS = {"not", "never", "cannot", "without", "no"}
VALUES = re.compile(r"(?<!\w)[+−-]?\d+(?:[.,:/]\d+)*(?:\s?(?:%|°[CF]|kg|km|cm|ms|USD|INR))?", re.I)


def check_terms(reference, hypothesis, expected):
    original = " ".join(tokens(reference))
    output = " ".join(tokens(hypothesis))
    return [
        name
        for name in expected
        if " ".join(tokens(name)) in original and " ".join(tokens(name)) not in output
    ]


def evaluate(settings, media, reference, checks):
    with tempfile.TemporaryDirectory(prefix="tamildub-eval-") as folder:
        wav = Path(folder) / "speech.wav"
        subprocess.run(
            [
                settings.ffmpeg_path,
                "-v",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(media.resolve()),
                "-map",
                "0:a:0",
                "-t",
                str(settings.max_video_duration_seconds),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(wav),
            ],
            check=True,
            timeout=settings.ffmpeg_timeout_seconds,
        )
        with wave.open(str(wav)) as stream:
            duration = stream.getnframes() / stream.getframerate()
        model = WhisperEngine(settings)
        started = time.monotonic()
        model.prepare()
        result = model.transcribe(wav, lambda _: None, lambda: None)
        elapsed = time.monotonic() - started
    rows = result["segments"]
    text = " ".join(row["text"].strip() for row in rows)
    invalid = [
        i
        for i, row in enumerate(rows)
        if row["start"] is None
        or row["end"] is None
        or not 0 <= row["start"] < row["end"] <= duration + 0.05
        or (i > 0 and rows[i - 1]["start"] is not None and row["start"] < rows[i - 1]["start"])
    ]
    value_diff = Counter(VALUES.findall(reference)) - Counter(VALUES.findall(text))

    def negations(value):
        return Counter(
            token for token in tokens(value) if token in NEGATIONS or token.endswith("n't")
        )

    return {
        "sample": media.stem,
        "model": result["model"]["model"],
        "audio_duration_seconds": round(duration, 3),
        "wall_seconds_including_model_load": round(elapsed, 3),
        "segments": len(rows),
        "invalid_timing_cue_indices": invalid,
        "word_error": word_error_rate(reference, text) if tokens(reference) else None,
        "unexpected_speech_on_empty_reference": bool(tokens(text))
        if not tokens(reference)
        else None,
        "missing_numeric_literals": dict(value_diff),
        "missing_negation_tokens": dict(negations(reference) - negations(text)),
        "missing_reference_terms": check_terms(reference, text, checks),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument(
        "--term",
        action="append",
        default=[],
        help="A verified proper name or critical term to check",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            evaluate(
                Settings(), args.media, args.reference.read_text(encoding="utf-8-sig"), args.term
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
