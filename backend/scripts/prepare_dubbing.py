"""Explicit download and smoke-test entry point for local dubbing models."""

import argparse
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

from app.core.config import Settings
from app.dubbing.audio import read_pcm
from app.dubbing.config import DEMUCS_FILE, DEMUCS_SHA256, VOICE, VOICES
from app.dubbing.render import Demucs
from app.dubbing.voice import Piper, TamilVerifier
from app.services.storage import atomic_write, digest

PREVIEW = "வணக்கம். இன்று தமிழ் மொழியில் ஒரு சிறிய விளக்கத்தைப் பார்க்கலாம்."


def download(url, target, expected, max_bytes):
    if target.is_file() and digest(target) == expected:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, scratch = tempfile.mkstemp(dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as output, urlopen(url, timeout=60) as response:
            count = 0
            while chunk := response.read(1024 * 1024):
                count += len(chunk)
                if count > max_bytes:
                    raise ValueError("Model exceeds its expected size.")
                output.write(chunk)
        if digest(Path(scratch)) != expected:
            raise ValueError(f"Checksum failed for {target.name}.")
        os.replace(scratch, target)
    finally:
        Path(scratch).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-tamil-asr", action="store_true")
    parser.add_argument("--with-separation", action="store_true")
    parser.add_argument("--with-female-voice", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    settings.initialize()
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    if not Piper(settings).python.is_file():
        parser.error("Install Piper in the separate dubbing environment first.")
    for identifier in VOICES if args.with_female_voice else (VOICE,):
        piper = Piper(settings, identifier)
        label, name, repo, revision, model_sha, config_sha = VOICES[identifier]
        for file, sha in ((name, model_sha), (name + ".json", config_sha)):
            download(
                f"https://huggingface.co/{repo}/resolve/{revision}/{file}",
                piper.model.parent / file,
                sha,
                80 * 1024 * 1024,
            )
        with tempfile.TemporaryDirectory(dir=piper.model.parent) as temp:
            candidate = Path(temp) / "sample.wav"
            piper.synthesize(PREVIEW, 1, candidate, lambda: None)
            samples, rate = read_pcm(candidate, max_seconds=20, required_channels=1, audible=True)
            target = "preview.wav" if identifier == VOICE else f"preview-{identifier}.wav"
            atomic_write(piper.model.parent / target, candidate.read_bytes())
        print(f"Verified {label}: {len(samples) / rate:.3f} seconds at {rate} Hz.")
    if args.with_tamil_asr:
        from faster_whisper import download_model

        verifier = TamilVerifier(settings)
        if settings.dubbing_asr_model not in {"tiny", "base", "small", "medium", "large-v3"}:
            parser.error("Choose a supported multilingual Tamil ASR model.")
        if not verifier.ready():
            download_model(settings.dubbing_asr_model, output_dir=str(verifier.location))
        if not verifier.ready():
            parser.error("Tamil Whisper model files are incomplete.")
        print(f"Prepared multilingual Whisper {settings.dubbing_asr_model}.")
    if args.with_separation:
        separator = Demucs(settings)
        if not separator.python.is_file():
            parser.error("Install Demucs in its separate environment first.")
        download(
            "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/" + DEMUCS_FILE,
            separator.cache / DEMUCS_FILE,
            DEMUCS_SHA256,
            100 * 1024 * 1024,
        )
        atomic_write(separator.cache / "htdemucs.yaml", b"models: ['955717e8']\n")
        print("Prepared Demucs htdemucs.")


if __name__ == "__main__":
    main()
