"""Explicit download and smoke-test entry point for local dubbing models."""

import argparse
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

from app.core.config import Settings
from app.dubbing.audio import read_pcm
from app.dubbing.config import DEMUCS_FILE, DEMUCS_SHA256, MODEL_FILE, MODEL_REPO
from app.dubbing.render import Demucs
from app.dubbing.voice import Piper, TamilVerifier
from app.services.storage import atomic_write, digest

VOICE_REVISION = "0b041f8e882b1e6f41f427169be25bcb0e94f352"
VOICE_HASHES = {
    MODEL_FILE: "0df057808d684ce59e3fd1cb02d6bfd5ef860d14a9e3c515c65ca5c61062ce39",
    MODEL_FILE + ".json": "b4e9c2b637d80f4a6de1be6ffd6c7ae1bc97a1420698e2bf9df7fedc352488d1",
}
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
    args = parser.parse_args()
    settings = Settings()
    settings.initialize()
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    piper = Piper(settings)
    if not piper.python.is_file():
        parser.error("Install Piper in the separate dubbing environment first.")
    for name, sha in VOICE_HASHES.items():
        download(
            f"https://huggingface.co/{MODEL_REPO}/resolve/{VOICE_REVISION}/{name}",
            piper.model.parent / name,
            sha,
            80 * 1024 * 1024,
        )
    with tempfile.TemporaryDirectory(dir=piper.model.parent) as temp:
        candidate = Path(temp) / "sample.wav"
        piper.synthesize(PREVIEW, 1, candidate, lambda: None)
        samples, rate = read_pcm(candidate, max_seconds=20, required_channels=1, audible=True)
        atomic_write(piper.model.parent / "preview.wav", candidate.read_bytes())
    print(f"Verified Piper Tamil sample: {len(samples) / rate:.3f} seconds at {rate} Hz.")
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
