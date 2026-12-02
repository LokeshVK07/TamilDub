import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from sqlalchemy import select, text

from app.core.errors import AppError
from app.models import Job, Project
from app.pipelines.transcription_pipeline import Pipeline
from app.services import transcript
from app.services.storage import Storage
from app.workers.job_queue import Queue
from app.workers.runner import execute_claim
from tests.conftest import FixtureEngine

BASE = "/api/v1"


def begin(http, project):
    r = http.post(f"{BASE}/projects/{project}/transcribe")
    assert r.status_code == 202, r.text
    return r.json()["job_id"]


def run_claim(database, settings, engine, worker="integration"):
    queue = Queue(database, settings)
    claim = queue.claim(worker)
    assert claim
    execute_claim(
        queue, Pipeline(settings, Storage(settings), queue, engine), claim, worker, Event()
    )
    return claim.job_id


def downloads(http, project):
    return {
        item["type"]: item["id"] for item in http.get(f"{BASE}/projects/{project}/artifacts").json()
    }


def test_migrations_health_and_project_lifecycle(local, settings):
    http, database = local
    with database.read() as session:
        assert session.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0004"
        assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert session.execute(text("PRAGMA journal_mode")).scalar() == "wal"
    assert http.get(f"{BASE}/health").json()["status"] == "ok"
    assert http.get(f"{BASE}/ready").json()["worker"] is False
    assert http.get(f"{BASE}/projects").json() == {"items": [], "total": 0}
    assert http.post(f"{BASE}/projects", json={"name": " "}).status_code == 422
    first = http.post(f"{BASE}/projects", json={"name": "   Demo  "}).json()
    second = http.post(f"{BASE}/projects", json={"name": "Other"}).json()
    assert first["name"] == "Demo"
    assert http.get(f"{BASE}/projects?limit=1").json()["items"][0]["id"] == second["id"]
    storage = Storage(settings)
    storage.path(first["id"], "input").mkdir(parents=True)
    storage.path(second["id"], "input").mkdir(parents=True)
    assert http.delete(f"{BASE}/projects/{first['id']}").status_code == 204
    assert not storage.path(first["id"]).exists()
    assert storage.path(second["id"], "input").exists()
    assert http.get(f"{BASE}/projects/{first['id']}").json()["error"]["code"] == "PROJECT_NOT_FOUND"


@pytest.mark.parametrize(
    ("name", "data", "status", "code"),
    [
        ("file.exe", b"any", 415, "UNSUPPORTED_MEDIA"),
        ("file.mp4", b"", 422, "INVALID_VIDEO"),
        ("file.mp4", b"corrupted", 422, "MEDIA_PROBE_FAILED"),
        ("file.mp4", b"x" * (1024 * 1024 + 1), 413, "UPLOAD_TOO_LARGE"),
        ("file.mp4", b"x" * (2 * 1024 * 1024 + 1), 413, "UPLOAD_TOO_LARGE"),
    ],
    ids=["extension", "empty", "corrupt", "file-limit", "request-limit"],
)
def test_invalid_upload_restores_created(local, video, name, data, status, code):
    http, _ = local
    project = http.post(f"{BASE}/projects", json={"name": "Invalid upload"}).json()["id"]
    response = http.post(f"{BASE}/projects/{project}/upload", files={"file": (name, data)})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert http.get(f"{BASE}/projects/{project}").json()["status"] == "created"


@pytest.mark.parametrize(
    ("variant", "code"),
    [
        ("no_audio", "NO_AUDIO_STREAM"),
        ("too_long", "VIDEO_TOO_LONG"),
        ("wrong_container", "UNSUPPORTED_MEDIA"),
    ],
)
def test_media_validation(local, video, settings, tmp_path, variant, code):
    http, _ = local
    path = tmp_path / "new.mp4"
    if variant == "no_audio":
        command = ["-i", str(video), "-an", "-c:v", "copy"]
    else:
        command = ["-stream_loop", "1", "-i", str(video), "-c", "copy"]
    subprocess.run(
        [settings.ffmpeg_path, "-v", "error", *command, str(path)], check=True, timeout=30
    )
    project = http.post(f"{BASE}/projects", json={"name": variant}).json()["id"]
    name = "wrong.webm" if variant == "wrong_container" else path.name
    response = http.post(
        f"{BASE}/projects/{project}/upload", files={"file": (name, path.read_bytes())}
    )
    assert response.status_code in {415, 422}
    assert response.json()["error"]["code"] == code


def test_pipeline_edit_review_and_current_artifacts(uploaded, settings, video):
    http, database, project = uploaded
    job = begin(http, project)
    assert (
        http.post(f"{BASE}/projects/{project}/transcribe").json()["error"]["code"]
        == "DUPLICATE_ACTIVE_JOB"
    )
    assert http.delete(f"{BASE}/projects/{project}").status_code == 409
    assert (
        http.get(f"{BASE}/projects/{project}/video", headers={"Range": "bytes=0-15"}).status_code
        == 206
    )
    assert run_claim(database, settings, FixtureEngine()) == job
    assert http.get(f"{BASE}/jobs/{job}").json()["progress"] == 100
    record = http.get(f"{BASE}/projects/{project}").json()
    assert record["status"] == "needs_review"
    assert record["duration_ms"] == 2000 and record["selected_audio_stream"] == 1
    artifacts = downloads(http, project)
    assert {
        "ORIGINAL_AUDIO",
        "SPEECH_AUDIO",
        "RAW_TRANSCRIPT",
        "CURRENT_TRANSCRIPT",
        "TRANSCRIPTION_REPORT",
        "ENGLISH_SRT",
        "ENGLISH_VTT",
        "TRANSCRIPT_TEXT",
    } <= artifacts.keys()
    source = http.get(f"{BASE}/artifacts/{artifacts['SOURCE_VIDEO']}/download")
    assert source.content == video.read_bytes()
    raw = http.get(f"{BASE}/artifacts/{artifacts['RAW_TRANSCRIPT']}/download").json()
    assert raw["segments"][0]["text"] == " Hello world."
    assert (
        http.post(f"{BASE}/projects/{project}/approve", json={"transcript_version": 1}).json()[
            "error"
        ]["code"]
        == "REVIEW_REQUIRED"
    )
    segment = http.get(f"{BASE}/projects/{project}/segments").json()["segments"][0]
    assert segment["quality_flags"] == ["LOW_WORD_PROBABILITY"]
    assert segment["words"][0]["start_ms"] == 200
    segment_url = f"{BASE}/segments/{segment['id']}"
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(
                lambda name: http.patch(
                    segment_url,
                    json={
                        "revision": 1,
                        "source_text": name,
                    },
                ),
                ["A reviewed title.", "Another valid title."],
            )
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    edited = next(r.json()["source_text"] for r in responses if r.status_code == 200)
    assert (
        http.patch(segment_url, json={"revision": 2, "reviewed": True}).json()["review_status"]
        == "reviewed"
    )
    approved = http.post(
        f"{BASE}/projects/{project}/approve", json={"transcript_version": 3}
    ).json()
    assert approved["approved_transcript_version"] == 4
    reviewed_id = downloads(http, project)["REVIEWED_TRANSCRIPT"]
    snapshot = http.get(f"{BASE}/artifacts/{reviewed_id}/download").json()
    assert (
        snapshot["approval_status"] == "approved"
        and snapshot["segments"][0]["source_text"] == edited
    )
    assert (
        http.patch(segment_url, json={"revision": 3, "source_text": "New dialogue."}).status_code
        == 200
    )
    assert "REVIEWED_TRANSCRIPT" not in downloads(http, project)
    assert http.get(f"{BASE}/artifacts/{reviewed_id}/download").json() == snapshot
    assert "New dialogue." in http.get(f"{BASE}/projects/{project}/subtitles").text
    assert "Hello world." in http.get(f"{BASE}/artifacts/{artifacts['ENGLISH_SRT']}/download").text
    assert http.delete(f"{BASE}/projects/{project}").status_code == 204


def test_no_speech_produces_report_and_requeue(uploaded, settings):
    http, database, project = uploaded
    begin(http, project)
    engine = FixtureEngine()
    engine.empty = True
    run_claim(database, settings, engine)
    assert http.get(f"{BASE}/projects/{project}").json()["status"] == "no_speech"
    artifacts = downloads(http, project)
    assert "ENGLISH_SRT" not in artifacts
    report = http.get(f"{BASE}/artifacts/{artifacts['TRANSCRIPTION_REPORT']}/download").json()
    assert report["speech_detected"] is False
    begin(http, project)
    engine.empty = False
    run_claim(database, settings, engine)
    assert http.get(f"{BASE}/projects/{project}").json()["transcript_version"] == 2


def test_checkpoints_survive_export_failure(uploaded, settings, monkeypatch):
    http, database, project = uploaded
    job_id = begin(http, project)
    engine = FixtureEngine()
    real_export = transcript.export

    def fail(*_args):
        raise AppError("EXPORT_FAILED", "Test export failure.", 500, True)

    monkeypatch.setattr(transcript, "export", fail)
    run_claim(database, settings, engine)
    with database.read() as session:
        job = session.get(Job, job_id)
        assert "RAW_TRANSCRIPT" in job.checkpoint_json
        assert session.get(Project, project).transcript_version == 0
        old_audio = job.checkpoint_json["ORIGINAL_AUDIO"]["relative_path"]
    monkeypatch.setattr(transcript, "export", real_export)
    assert http.post(f"{BASE}/jobs/{job_id}/retry").status_code == 202
    run_claim(database, settings, engine)
    assert engine.calls == 1
    with database.read() as session:
        assert (
            session.get(Job, job_id).checkpoint_json["ORIGINAL_AUDIO"]["relative_path"] == old_audio
        )


def test_invalid_checkpoint_is_regenerated(uploaded, settings, monkeypatch):
    http, database, project = uploaded
    job_id = begin(http, project)
    engine = FixtureEngine()
    real_export = transcript.export

    def fail(*_args):
        raise AppError("EXPORT_FAILED", "Test export failure.", 500, True)

    monkeypatch.setattr(transcript, "export", fail)
    run_claim(database, settings, engine)
    with database.read() as session:
        record = session.scalar(select(Job).where(Job.id == job_id)).checkpoint_json[
            "RAW_TRANSCRIPT"
        ]
    Storage(settings).path(project, record["relative_path"]).write_text(
        json.dumps({"corrupt": True})
    )
    monkeypatch.setattr(transcript, "export", real_export)
    assert http.post(f"{BASE}/jobs/{job_id}/retry").status_code == 202
    run_claim(database, settings, engine)
    assert engine.calls == 2


def test_upload_origin_and_job_state(local):
    http, _ = local
    denied = http.post(
        f"{BASE}/projects", headers={"Origin": "https://outside.invalid"}, json={"name": "Denied"}
    )
    assert denied.status_code == 403
    project = http.post(f"{BASE}/projects", json={"name": "No media"}).json()["id"]
    assert http.post(f"{BASE}/projects/{project}/transcribe").status_code == 409


def test_delayed_audio_keeps_video_timeline_and_generates_preview(local, video, settings, tmp_path):
    http, database = local
    path = tmp_path / "delayed.mkv"
    subprocess.run(
        [
            settings.ffmpeg_path,
            "-v",
            "error",
            "-i",
            str(video),
            "-itsoffset",
            "0.4",
            "-i",
            str(video),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c",
            "copy",
            str(path),
        ],
        check=True,
        timeout=30,
    )
    project = http.post(f"{BASE}/projects", json={"name": "Delayed audio"}).json()["id"]
    upload = http.post(
        f"{BASE}/projects/{project}/upload", files={"file": (path.name, path.read_bytes())}
    )
    assert upload.status_code == 200, upload.text
    details = http.get(f"{BASE}/projects/{project}").json()
    offset = details["media_metadata"]["audio_offset_ms"]
    assert 350 <= offset <= 450
    begin(http, project)
    run_claim(database, settings, FixtureEngine())
    assert "BROWSER_PREVIEW" in downloads(http, project)
    assert http.get(f"{BASE}/projects/{project}/video").headers["content-type"] == "video/mp4"
    assert http.get(f"{BASE}/projects/{project}/video?original=true").content == path.read_bytes()
    row = http.get(f"{BASE}/projects/{project}/segments").json()["segments"][0]
    assert row["start_ms"] == offset + 200


def test_nonzero_container_start_and_preferred_english_track(local, video, settings, tmp_path):
    from app.services.media import probe_file

    http, database = local
    path = tmp_path / "multitrack.mp4"
    subprocess.run(
        [
            settings.ffmpeg_path,
            "-v",
            "error",
            "-i",
            str(video),
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=700:sample_rate=48000:duration=1.6",
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-metadata:s:a:0",
            "language=fra",
            "-metadata:s:a:1",
            "language=eng",
            "-output_ts_offset",
            "3",
            str(path),
        ],
        check=True,
        timeout=30,
    )
    project = http.post(f"{BASE}/projects", json={"name": "Multitrack source"}).json()["id"]
    response = http.post(
        f"{BASE}/projects/{project}/upload", files={"file": (path.name, path.read_bytes())}
    )
    assert response.status_code == 200, response.text
    details = http.get(f"{BASE}/projects/{project}").json()
    info = details["media_metadata"]
    assert info["media_start_seconds"] > 2.9
    assert details["selected_audio_stream"] == 2
    assert details["duration_ms"] < 2100
    begin(http, project)
    run_claim(database, settings, FixtureEngine())
    record = downloads(http, project)["ORIGINAL_AUDIO"]
    audio = tmp_path / "selected.wav"
    audio.write_bytes(http.get(f"{BASE}/artifacts/{record}/download").content)
    assert probe_file(settings, audio).streams[0].sample_rate == 48000
    row = http.get(f"{BASE}/projects/{project}/segments").json()["segments"][0]
    assert row["start_ms"] == 200 + info["audio_offset_ms"]
