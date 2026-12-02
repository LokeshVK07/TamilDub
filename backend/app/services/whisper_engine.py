import logging
import math
import wave
from importlib.metadata import version
from pathlib import Path

import numpy as np

from app.core.errors import AppError, Cancelled, LeaseLost

LOGGER = logging.getLogger(__name__)
MODEL_FILES = ("model.bin", "config.json", "tokenizer.json")


def configured_model(settings):
    path = Path(settings.whisper_model)
    if path.is_absolute():
        return path
    if path.name != settings.whisper_model or settings.whisper_model in {"", ".", ".."}:
        raise AppError(
            "INVALID_CONFIGURATION",
            "Use a supported Whisper model name or an absolute model directory.",
            503,
        )
    return settings.model_cache_dir / "faster-whisper" / settings.whisper_model


def model_ready(settings):
    root = configured_model(settings)
    return all(
        path.is_file() and path.stat().st_size > 0 for path in (root / name for name in MODEL_FILES)
    )


def finite(value):
    return value if value is not None and math.isfinite(value) else None


def speech_samples(path):
    with wave.open(str(path), "rb") as audio:
        if (audio.getnchannels(), audio.getframerate(), audio.getsampwidth()) != (1, 16000, 2):
            raise AppError("ARTIFACT_INVALID", "Speech audio must be 16 kHz mono PCM16.", 422)
        count = audio.getnframes()
        samples = audio.readframes(count)
    if not count or len(samples) != count * 2:
        raise AppError("ARTIFACT_INVALID", "The speech audio is empty or incomplete.", 422)
    return np.frombuffer(samples, dtype="<i2").astype(np.float32) / 32768.0


class WhisperEngine:
    def __init__(self, settings):
        self.settings = settings
        self.model = None
        self.loaded_identity = None

    def identity(self):
        if self.loaded_identity is not None:
            return self.loaded_identity
        settings = self.settings
        root = configured_model(settings)
        signatures = {}
        for name in MODEL_FILES:
            try:
                stat = (root / name).stat()
            except FileNotFoundError:
                continue
            signatures[name] = [stat.st_size, stat.st_mtime_ns]
        return {
            "engine": "faster-whisper",
            "engine_version": version("faster-whisper"),
            "model": root.name,
            "model_file_signatures": signatures,
            "device": settings.whisper_device,
            "compute_type": settings.whisper_compute_type,
            "language": settings.whisper_language,
            "language_verification": "unverified",
            "beam_size": settings.whisper_beam_size,
            "vad_filter": settings.whisper_vad_enabled,
            "word_timestamps": settings.whisper_word_timestamps,
        }

    def prepare(self):
        if self.model is not None:
            return
        if not model_ready(self.settings):
            raise AppError(
                "MODEL_NOT_AVAILABLE",
                "Prepare the configured Faster Whisper model with the setup command, then retry.",
                503,
                True,
            )
        try:
            from faster_whisper import WhisperModel

            self.model = WhisperModel(
                str(configured_model(self.settings)),
                device=self.settings.whisper_device,
                compute_type=self.settings.whisper_compute_type,
                cpu_threads=self.settings.whisper_cpu_threads,
                local_files_only=True,
            )
            self.loaded_identity = self.identity()
        except Exception as exc:
            LOGGER.error("model_load_failed error_type=%s", type(exc).__name__)
            raise AppError(
                "MODEL_NOT_AVAILABLE",
                "Faster Whisper could not load the model. Check local model files and inference settings.",
                503,
                True,
            ) from exc

    def transcribe(self, audio, progress, check):
        settings = self.settings
        rows = []
        try:
            iterator, info = self.model.transcribe(
                speech_samples(audio),
                task="transcribe",
                language=settings.whisper_language,
                beam_size=settings.whisper_beam_size,
                vad_filter=settings.whisper_vad_enabled,
                word_timestamps=settings.whisper_word_timestamps,
            )
            for segment in iterator:
                check()
                rows.append(
                    {
                        "start": finite(segment.start),
                        "end": finite(segment.end),
                        "text": segment.text,
                        "avg_logprob": finite(segment.avg_logprob),
                        "no_speech_prob": finite(segment.no_speech_prob),
                        "compression_ratio": finite(segment.compression_ratio),
                        "words": [
                            {
                                "start": finite(w.start),
                                "end": finite(w.end),
                                "text": w.word,
                                "probability": finite(w.probability),
                            }
                            for w in segment.words or []
                        ],
                    }
                )
                if segment.end is not None and math.isfinite(segment.end):
                    progress(segment.end)
        except (Cancelled, LeaseLost, AppError):
            raise
        except Exception as exc:
            LOGGER.error("inference_failed error_type=%s", type(exc).__name__)
            raise AppError(
                "TRANSCRIPTION_FAILED", "Faster Whisper could not process the audio.", 500, True
            ) from exc
        return {
            "segments": rows,
            "model": self.identity(),
            "audio_duration_seconds": finite(info.duration),
            "voice_activity_duration_seconds": finite(info.duration_after_vad)
            if settings.whisper_vad_enabled
            else None,
        }
