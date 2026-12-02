import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import ROOT, Settings
from app.core.errors import AppError
from app.services.storage import Storage, atomic_write, digest
from app.services.transcript import build_segments, subtitles, timestamp
from scripts.wer import word_error_rate


def test_config_and_storage_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert Settings(storage_dir="../storage").storage_dir == ROOT.parent / "storage"
    with pytest.raises(ValueError, match="Float16"):
        Settings(whisper_compute_type="float16")
    settings = Settings(
        storage_dir=tmp_path,
        model_cache_dir=tmp_path / "models",
        database_url=None,
        disk_reserve_mb=0,
    )
    settings.initialize()
    storage = Storage(settings)
    project = str(uuid4())
    with pytest.raises(AppError):
        storage.path(project, "../outside")
    with pytest.raises(AppError):
        storage.path("../wrong")
    path = storage.path(project, "transcripts/sample.json")
    atomic_write(path, b'{"version": 1}')
    assert json.loads(path.read_bytes()) == {"version": 1}
    record = storage.artifact(project, "CURRENT_TRANSCRIPT", path, "application/json", 1, "input")
    assert record.checksum == digest(path)
    assert storage.valid(project, record, "input")
    atomic_write(path, b'{"version": 2}')
    assert not storage.valid(project, record, "input")


def test_distribution_env_parses_worker_limit(monkeypatch):
    monkeypatch.delenv("MAX_CONCURRENT_JOBS", raising=False)
    assert Settings(_env_file=ROOT / ".env.example").max_concurrent_jobs == 1
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "2")
    with pytest.raises(ValueError, match="max_concurrent_jobs"):
        Settings()


def test_subtitle_escaping_and_time():
    segment = SimpleNamespace(
        start_ms=3600001, end_ms=3600500, source_text="தமிழ்\n\nA --> B <tag> &"
    )
    assert timestamp(3600001) == "01:00:00.001"
    assert subtitles([segment], False) == "1\n01:00:00,001 --> 01:00:00,500\nதமிழ் A → B <tag> &\n"
    assert (
        subtitles([segment], True)
        == "WEBVTT\n\n01:00:00.001 --> 01:00:00.500\nதமிழ் A → B &lt;tag&gt; &amp;\n"
    )


def test_wer_keeps_negation_and_counts_edits():
    result = word_error_rate("Don’t skip step nine.", "Don't miss step nine again!")
    assert result == {
        "reference_words": 4,
        "substitutions": 1,
        "deletions": 0,
        "insertions": 1,
        "wer_percent": 50.0,
    }
    with pytest.raises(ValueError, match="nonempty reference"):
        word_error_rate("", "Spurious cue")


def test_offset_repetition_and_overlap(settings):
    base = {
        "text": " Never skip the setup.",
        "words": [],
        "avg_logprob": -0.5,
        "no_speech_prob": 0.1,
        "compression_ratio": 1.0,
    }
    raw = {
        "model": {},
        "segments": [
            {**base, "start": 0, "end": 1.2},
            {**base, "start": 1.1, "end": 1.8},
            {**base, "start": None, "end": 0.5},
            {**base, "text": " "},
        ],
    }
    metadata = {
        "audio_offset_ms": 300,
        "duration_ms": 2500,
        "offset_verified": True,
        "selected_audio_stream": 1,
        "audio_streams": [{"index": 1, "tags": {"language": "fra"}}],
    }
    job = str(uuid4())
    rows, report = build_segments(settings, raw, metadata, job)
    assert [row["start_ms"] for row in rows] == [300, 1400]
    assert rows[0]["id"] == build_segments(settings, raw, metadata, job)[0][0]["id"]
    assert {"OVERLAPPING_SEGMENTS", "SUSPICIOUS_REPETITION", "SUSPECTED_NON_ENGLISH"} <= set(
        rows[1]["quality_flags"]
    )
    assert (
        report["empty_segment_count"]
        == report["invalid_timestamp_count"]
        == report["overlap_count"]
        == 1
    )
    with pytest.raises(AppError, match="INVALID_TRANSCRIPT"):
        build_segments(settings, {"model": {}, "segments": [raw["segments"][2]]}, metadata, job)
