from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.dubbing.config import DubbingConfig
from app.translation.config import TranslationConfig

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings, TranslationConfig, DubbingConfig):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    app_name: str = "TamilDub"
    app_env: str = "development"
    app_host: Literal["127.0.0.1", "localhost", "::1"] = "127.0.0.1"
    app_port: int = Field(8000, ge=1, le=65535)
    database_url: str | None = None
    storage_dir: Path = Path("../storage")
    model_cache_dir: Path | None = None
    max_upload_size_mb: int = Field(200, gt=0)
    max_video_duration_seconds: int = Field(300, gt=0)
    allowed_video_extensions: str = "mp4,mov,mkv,webm"
    disk_reserve_mb: int = Field(256, ge=0)
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    ffprobe_timeout_seconds: int = Field(30, gt=0)
    ffmpeg_timeout_seconds: int = Field(300, gt=0)
    whisper_model: str = "small.en"
    whisper_device: Literal["cpu", "cuda"] = "cpu"
    whisper_compute_type: Literal["int8", "float32", "float16", "int8_float16"] = "int8"
    whisper_beam_size: int = Field(5, ge=1)
    whisper_language: Literal["en"] = "en"
    whisper_vad_enabled: bool = True
    whisper_word_timestamps: bool = True
    whisper_cpu_threads: int = Field(4, ge=1)
    generate_preview: bool = True
    worker_poll_interval: float = Field(2, gt=0)
    worker_heartbeat_interval_seconds: float = Field(5, gt=0)
    worker_stale_timeout_seconds: float = Field(120, gt=0)
    max_job_retries: int = Field(2, ge=0, le=10)
    max_concurrent_jobs: int = Field(1, ge=1, le=1)
    frontend_url: str = "http://localhost:5173"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    quality_word_probability: float = Field(0.35, ge=0, le=1)
    quality_avg_logprob: float = Field(-1.0, lt=0)
    quality_no_speech_probability: float = Field(0.6, ge=0, le=1)
    quality_compression_ratio: float = Field(2.4, gt=0)
    quality_long_segment_seconds: float = Field(12, gt=0)

    @model_validator(mode="after")
    def resolve_paths(self):
        self.storage_dir = (ROOT / self.storage_dir).resolve()
        self.model_cache_dir = (
            (ROOT / self.model_cache_dir).resolve()
            if self.model_cache_dir
            else self.storage_dir / "models"
        )
        if self.database_url:
            prefix = "sqlite:///"
            if (
                not self.database_url.startswith(prefix)
                or "?" in self.database_url
                or self.database_url == prefix + ":memory:"
            ):
                raise ValueError("DATABASE_URL must reference a local SQLite file")
            self.database_url = (
                prefix + (ROOT / self.database_url.removeprefix(prefix)).resolve().as_posix()
            )
        else:
            self.database_url = (
                "sqlite:///" + (self.storage_dir / "database/tamildub.db").as_posix()
            )
        if not self.extensions or not set(self.extensions) <= {"mp4", "mov", "mkv", "webm"}:
            raise ValueError("ALLOWED_VIDEO_EXTENSIONS must list mp4, mov, mkv or webm")
        if self.whisper_device == "cpu" and "float16" in self.whisper_compute_type:
            raise ValueError("Float16 compute requires CUDA")
        if self.worker_stale_timeout_seconds <= 2 * self.worker_heartbeat_interval_seconds:
            raise ValueError("The worker lease must exceed twice the heartbeat interval")
        return self

    @property
    def extensions(self):
        return tuple(
            dict.fromkeys(
                ext.strip().lower()
                for ext in self.allowed_video_extensions.split(",")
                if ext.strip()
            )
        )

    @property
    def max_upload_bytes(self):
        return self.max_upload_size_mb * 1024 * 1024

    def initialize(self):
        for directory in (
            self.storage_dir / "projects",
            self.storage_dir / "cache",
            self.storage_dir / "logs",
            self.storage_dir / "database",
            self.model_cache_dir / "faster-whisper",
            Path(self.database_url.removeprefix("sqlite:///")).parent,
        ):
            directory.mkdir(parents=True, exist_ok=True)
