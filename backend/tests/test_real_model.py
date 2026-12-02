import json
import os
import threading
from pathlib import Path

import pytest

from app.core.config import Settings
from app.pipelines.transcription_pipeline import Pipeline
from app.services.storage import Storage
from app.services.whisper_engine import WhisperEngine, model_ready
from app.workers.job_queue import Queue
from app.workers.runner import execute_claim
from scripts.wer import word_error_rate

pytestmark = pytest.mark.real_model


def test_local_whisper_pipeline(local, settings):
    file = os.getenv("TAMIL_DUB_REAL_MODEL_VIDEO")
    if not file:
        pytest.skip("Set TAMIL_DUB_REAL_MODEL_VIDEO to a short English speech MP4")
    path = Path(file)
    assert path.is_file()
    model = Settings(model_cache_dir=os.environ["TAMIL_DUB_REAL_MODEL_CACHE"])
    assert model_ready(model), "Prepare the actual model before the opt-in test"
    settings.max_video_duration_seconds = 30
    http, database = local
    project = http.post("/api/v1/projects", json={"name": "Real speech smoke test"}).json()["id"]
    uploaded = http.post(
        f"/api/v1/projects/{project}/upload", files={"file": (path.name, path.read_bytes())}
    )
    assert uploaded.status_code == 200, uploaded.text
    queued = http.post(f"/api/v1/projects/{project}/transcribe")
    assert queued.status_code == 202
    queue = Queue(database, settings)
    claim = queue.claim("real-model-test")
    assert claim
    execute_claim(
        queue,
        Pipeline(settings, Storage(settings), queue, WhisperEngine(model)),
        claim,
        "real-model-test",
        threading.Event(),
    )
    job = http.get(f"/api/v1/jobs/{claim.job_id}").json()
    assert job["status"] == "completed", job
    result = http.get(f"/api/v1/projects/{project}/segments").json()
    assert result["segments"] and all(s["start_ms"] < s["end_ms"] for s in result["segments"])
    assert any(s["words"] for s in result["segments"])
    hypothesis = " ".join(s["source_text"] for s in result["segments"])
    expected = os.getenv("TAMIL_DUB_REAL_MODEL_EXPECTED")
    if expected:
        assert expected.casefold() in hypothesis.casefold()
    reference = os.getenv("TAMIL_DUB_REAL_MODEL_REFERENCE")
    if reference:
        score = word_error_rate(Path(reference).read_text(encoding="utf-8-sig"), hypothesis)
        print("Real-model synthetic fixture WER", json.dumps(score))
