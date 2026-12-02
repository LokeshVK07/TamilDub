import shutil
import subprocess

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.core.config import ROOT, Settings
from app.main import create_app
from tests.dubbing_fixture import FixtureTamilVerifier, FixtureTamilVoice


class FixtureEngine:
    def __init__(self):
        self.calls = 0
        self.empty = False

    def identity(self):
        return {"engine": "deterministic test fixture", "language_verification": "unverified"}

    def prepare(self):
        pass

    def transcribe(self, audio, progress, check):
        self.calls += 1
        check()
        progress(1.5)
        rows = [
            {
                "start": 0.2,
                "end": 1.5,
                "text": " Hello world.",
                "avg_logprob": -0.3,
                "no_speech_prob": 0.1,
                "compression_ratio": 1.2,
                "words": [
                    {"start": 0.2, "end": 0.6, "text": " Hello", "probability": 0.2},
                    {"start": 0.6, "end": 1.5, "text": " world.", "probability": 0.96},
                ],
            }
        ]
        return {
            "segments": [] if self.empty else rows,
            "model": self.identity(),
            "voice_activity_duration_seconds": None,
            "audio_duration_seconds": 2,
        }


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("MODEL_CACHE_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("DISK_RESERVE_MB", "0")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    monkeypatch.setenv("MAX_VIDEO_DURATION_SECONDS", "3")
    # Recovery tests expire leases explicitly. Keep real inference and FFmpeg fixtures
    # from sharing a three-second artificial deadline with a heavily loaded runner.
    monkeypatch.setenv("WORKER_HEARTBEAT_INTERVAL_SECONDS", "1")
    monkeypatch.setenv("WORKER_STALE_TIMEOUT_SECONDS", "60")
    config = Settings()
    command.upgrade(Config(ROOT / "alembic.ini"), "head")
    return config


@pytest.fixture
def local(settings):
    app = create_app(
        settings, dubbing_synthesizer=FixtureTamilVoice(), dubbing_verifier=FixtureTamilVerifier()
    )
    with TestClient(app, base_url="http://localhost") as client:
        yield client, app.state.database


@pytest.fixture
def video(tmp_path, settings):
    if not shutil.which(settings.ffmpeg_path) or not shutil.which(settings.ffprobe_path):
        pytest.skip("FFmpeg and FFprobe are required for this test")
    path = tmp_path / "fixture.mp4"
    subprocess.run(
        [
            settings.ffmpeg_path,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=teal:s=160x120:r=24:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
        timeout=30,
    )
    return path


@pytest.fixture
def uploaded(local, video):
    http, database = local
    identifier = http.post("/api/v1/projects", json={"name": "Example video"}).json()["id"]
    response = http.post(
        f"/api/v1/projects/{identifier}/upload", files={"file": (video.name, video.read_bytes())}
    )
    assert response.status_code == 200, response.text
    return http, database, identifier
