import importlib.metadata
import os
import re
import unicodedata
from pathlib import Path

import numpy as np

from app.core.config import ROOT
from app.core.errors import AppError
from app.dubbing.audio import chunks, mono16, read_pcm
from app.dubbing.config import MODEL_FILE, MODEL_REPO, VOICE
from app.services import media
from app.services.storage import atomic_write, digest, json_bytes


def local_path(path, default):
    return (ROOT / path).resolve() if path else Path(default).resolve()


class Piper:
    voice_id = VOICE

    def __init__(self, settings):
        self.settings = settings
        executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        self.python = local_path(
            settings.dubbing_tts_python, ROOT.parent / ".tools/dub-tts" / executable
        )
        voice_dir = local_path(settings.dubbing_voice_dir, settings.model_cache_dir / "piper")
        self.model = voice_dir / MODEL_FILE
        self.config = voice_dir / (MODEL_FILE + ".json")

    def ready(self):
        return self.python.is_file() and self.model.is_file() and self.config.is_file()

    def identity(self):
        if not self.ready():
            raise AppError(
                "TAMIL_TTS_NOT_PREPARED",
                "Prepare the local Piper Tamil voice before generating speech.",
                409,
            )
        return {
            "provider": "piper",
            "repository": MODEL_REPO,
            "voice": VOICE,
            "model_sha256": digest(self.model),
            "configuration_sha256": digest(self.config),
        }

    def synthesize(self, text, rate, path, check):
        request = path.with_suffix(".json")
        atomic_write(
            request,
            json_bytes(
                {"chunks": chunks(text, self.settings.dubbing_max_segment_graphemes), "rate": rate}
            ),
        )
        try:
            media.run(
                str(self.python),
                [
                    str(ROOT / "scripts/piper_synthesize.py"),
                    str(self.model),
                    str(request),
                    str(path),
                ],
                self.settings.dubbing_tts_timeout_seconds,
                (
                    "PIPER",
                    "TAMIL_TTS_FAILED",
                    "The local Piper Tamil voice failed to generate speech.",
                ),
                check,
            )
        finally:
            request.unlink(missing_ok=True)


def asr_tokens(text):
    normalized = unicodedata.normalize("NFC", text).casefold()
    return re.sub(r"[^\w\u0B80-\u0BFF]+", " ", normalized).split()


def distance(reference, observed):
    row = list(range(len(observed) + 1))
    for index, left in enumerate(reference, 1):
        new = [index]
        for position, right in enumerate(observed, 1):
            new.append(min(row[position] + 1, new[-1] + 1, row[position - 1] + (left != right)))
        row = new
    return row[-1]


class TamilVerifier:
    def __init__(self, settings):
        self.settings = settings
        self.model = None
        self.location = settings.model_cache_dir / "faster-whisper" / settings.dubbing_asr_model

    def ready(self):
        return self.settings.dubbing_asr_model in {
            "tiny",
            "base",
            "small",
            "medium",
            "large-v3",
        } and all(
            (self.location / name).is_file()
            for name in ("model.bin", "config.json", "tokenizer.json")
        )

    def identity(self):
        if not self.ready():
            return {"status": "not_available"}
        return {
            "model": self.settings.dubbing_asr_model,
            "engine": importlib.metadata.version("faster-whisper"),
            "model_file": self.location.joinpath("model.bin").stat().st_mtime_ns,
            "device": "cpu",
            "precision": "int8",
            "language": "ta",
        }

    def verify(self, path, expected, check):
        if not self.ready():
            if self.settings.dubbing_require_asr:
                raise AppError(
                    "TAMIL_ASR_NOT_PREPARED",
                    "Prepare the multilingual Whisper model before verification.",
                    409,
                )
            return {
                "status": "not_available",
                "recognized": "",
                "warning": "Tamil recognition was unavailable. Listen to this cue.",
            }
        if self.model is None:
            from faster_whisper import WhisperModel

            self.model = WhisperModel(
                str(self.location), device="cpu", compute_type="int8", local_files_only=True
            )
        samples, rate = read_pcm(path, max_seconds=120, required_channels=1, audible=True)
        audio = mono16(samples, rate)
        rows, _ = self.model.transcribe(
            np.asarray(audio, dtype=np.float32),
            language="ta",
            vad_filter=False,
            beam_size=2,
            condition_on_previous_text=False,
        )
        found = []
        for row in rows:
            check()
            found.append(row.text.strip())
        text = " ".join(found)
        expected_tokens = asr_tokens(expected)
        error = distance(expected_tokens, asr_tokens(text)) / max(1, len(expected_tokens))
        return {
            "status": "review" if error > 0.35 else "matched",
            "recognized": text,
            "token_error_ratio": round(error, 4),
            "model": self.settings.dubbing_asr_model,
            "warning": "Listen for changed, missing, or repeated speech." if error > 0.35 else None,
        }
