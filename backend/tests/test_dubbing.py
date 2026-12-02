import os
import subprocess
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest

from app.core.errors import AppError
from app.dubbing import audio as dub_audio
from app.dubbing.pipeline import DubbingPipeline
from app.dubbing.voice import Piper, TamilVerifier
from app.services.storage import Storage
from app.workers.job_queue import Queue
from app.workers.runner import execute_claim
from tests.conftest import FixtureEngine
from tests.dubbing_fixture import FixtureTamilVerifier, FixtureTamilVoice
from tests.test_api import begin, run_claim
from tests.test_translation import API, approved, configure, start, work
from tests.translation_fixture import TAMIL, FixtureTranslationProvider

__all__ = ["approved"]


def tamil_approval(client, database, settings, project, version):
    configure(settings)
    translation = start(client, project, version, quality_mode="standard")
    work(client, database, settings, FixtureTranslationProvider())
    translation_url = f"{API}/translations/{translation['id']}"
    cue = client.get(translation_url + "/segments").json()["segments"][0]
    result = client.patch(
        f"{API}/translation-segments/{cue['id']}",
        json={
            "expected_revision": cue["revision"],
            "reviewed": True,
        },
    )
    assert result.status_code == 200, result.text
    run = client.get(translation_url).json()
    approved_response = client.post(
        translation_url + "/approve", json={"expected_revision": run["revision"]}
    )
    assert approved_response.status_code == 200, approved_response.text
    return approved_response.json()


def start_dub(client, project, translation, **mix):
    request = {
        "translation_id": translation["id"],
        "expected_translation_revision": translation["approved_revision"],
        "mix": mix,
    }
    response = client.post(f"{API}/projects/{project}/dubbing-runs", json=request)
    assert response.status_code == 202, response.text
    return response.json()


def run_worker(client, database, settings, voice=None, verifier=None, expected="completed"):
    queue = Queue(database, settings)
    claim = queue.claim("dubbing-test")
    assert claim
    execute_claim(
        queue,
        DubbingPipeline(queue, Storage(settings), voice, verifier),
        claim,
        "dubbing-test",
        Event(),
    )
    status = client.get(f"{API}/jobs/{claim.job_id}").json()
    assert status["status"] == expected, status
    return status


def render(client, database, settings, root, voice=None, verifier=None):
    current = client.get(root).json()
    result = client.post(root + "/render", json={"expected_revision": current["revision"]})
    assert result.status_code == 202, result.text
    run_worker(client, database, settings, voice, verifier)
    return client.get(root + "/renders").json()[0]


def test_audio_sample_origin_and_masking():
    track = np.ones((48000, 2), dtype=np.float32)
    aligned = dub_audio.align_background(track, 48000, 100)
    assert not np.any(aligned[:4800]) and np.all(aligned[4800:] == 1)
    dub_audio.mask_dialogue(aligned, [(450, 500)], pad_ms=150, fade_ms=50)
    assert not np.any(aligned[14400:31200])
    assert aligned[-1, 0] == 1
    ducked = track.copy()
    dub_audio.mask_dialogue(ducked, [(450, 500)], pad_ms=0, gain=0.5)
    assert np.all(ducked[21600:24000] == 0.5)
    assert ducked[21599, 0] == 0.5 and ducked[0, 0] == 1
    shifted = dub_audio.align_background(track[:9600], 48000, -100)
    assert np.all(shifted[:4800] == 1) and not np.any(shifted[4800:])


def test_unicode_chunking_keeps_tamil_marks_and_rejects_unbroken_text():
    result = dub_audio.normalize_speech(
        "  API பயன்படுத்துங்கள்.  ", [{"term": "API", "spoken_as": "ஏ பி ஐ"}]
    )
    assert result == "ஏ பி ஐ பயன்படுத்துங்கள்."
    assert dub_audio.graphemes("கி") == ["கி"]
    assert " ".join(dub_audio.chunks("தமிழ் மொழி தமிழகம்", 7)) == "தமிழ் மொழி தமிழகம்"
    with pytest.raises(AppError, match="DUBBING_WORD_TOO_LONG"):
        dub_audio.chunks("a" * 30, 6)


def test_tamil_verifier_bounds_decode_work(settings, tmp_path):
    verifier = TamilVerifier(settings)
    verifier.location.mkdir(parents=True)
    for name in ("model.bin", "config.json", "tokenizer.json"):
        verifier.location.joinpath(name).touch()

    class Recognition:
        def transcribe(self, samples, **config):
            assert len(samples) > 0 and config["language"] == "ta"
            assert config["temperature"] == 0.0 and 0 < config["max_new_tokens"] <= 192
            return [SimpleNamespace(text=TAMIL)], None

    verifier.model = Recognition()
    speech = tmp_path / "phrase.wav"
    FixtureTamilVoice().synthesize(TAMIL, 1, speech, lambda: None)
    assert verifier.verify(speech, TAMIL, lambda: None)["status"] == "matched"


def test_timing_plan_blocks_overlap_and_bounded_overrun():
    cues = [{"start_ms": 100, "end_ms": 800}, {"start_ms": 550, "end_ms": 900}]
    rows = [
        SimpleNamespace(id="first", start_override_ms=None, measured_duration_ms=600),
        SimpleNamespace(id="second", start_override_ms=None, measured_duration_ms=240),
    ]
    planned = dub_audio.placements({"script": {"segments": cues, "duration_ms": 1000}}, rows, 1.15)
    assert planned[0].available_ms == 450 and planned[0].issue == "speech_overrun"
    assert planned[1].issue is None


def test_dub_renders_amends_history_and_invalidates_source(approved, settings):
    client, database, project, original, version = approved
    translation = tamil_approval(client, database, settings, project, version)
    ready = client.get(f"{API}/projects/{project}/dubbing-readiness").json()
    assert ready["translations"] == [
        {
            "id": translation["id"],
            "sequence": 1,
            "revision": translation["approved_revision"],
            "speakers": [],
        }
    ]
    run = start_dub(client, project, translation, include_original_track=True)
    root = f"{API}/dubbing-runs/{run['id']}"
    assert client.post(root + "/render", json={"expected_revision": 1}).status_code == 409
    voice, verifier = FixtureTamilVoice(), FixtureTamilVerifier()
    run_worker(client, database, settings, voice, verifier)
    cue = client.get(root + "/segments").json()[0]
    assert cue["placement"]["measured_duration_ms"] == 650
    assert (
        client.get(
            f"{API}/speech-segments/{cue['id']}/audio", headers={"Range": "bytes=0-10"}
        ).status_code
        == 206
    )
    first = render(client, database, settings, root, voice, verifier)
    assert first["report"]["video"]["audio_streams"] == 2
    assert first["report"]["timeline"][0]["start_sample"] == 9600
    assert abs(first["report"]["timeline"][0]["end_sample"] - 40800) <= 1
    assert TAMIL in client.get(f"{API}/renders/{first['id']}/captions").text
    assert (
        client.get(
            f"{API}/renders/{first['id']}/video", headers={"Range": "bytes=0-20"}
        ).status_code
        == 206
    )
    acknowledged = {"expected_revision": 1, "render_id": first["id"], "acknowledge_quality": True}
    assert client.post(root + "/approve", json=acknowledged).json()["status"] == "approved"
    assert client.post(root + "/revalidate", json={"expected_revision": 1}).status_code == 202
    run_worker(client, database, settings, voice, verifier)
    cue_id = f"{API}/speech-segments/{cue['id']}"
    assert (
        client.post(cue_id + "/regenerate", json={"expected_revision": cue["revision"]}).status_code
        == 202
    )
    run_worker(client, database, settings, voice, verifier)
    assert voice.calls == 2
    assert client.post(root + "/approve", json=acknowledged).status_code == 409
    assert client.get(root + "/renders").json()[0]["historical"]
    english = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{original}",
            json={"revision": english["revision"], "source_text": "English changed."},
        ).status_code
        == 200
    )
    assert client.get(root).json()["status"] == "stale"
    assert client.get(root + "/artifacts").json() == {}
    assert client.delete(f"{API}/projects/{project}").status_code == 204


def test_job_cancellation_and_explicit_background_choice(approved, settings):
    client, database, project, _, version = approved
    translation = tamil_approval(client, database, settings, project, version)
    denied = client.post(
        f"{API}/projects/{project}/dubbing-runs",
        json={
            "translation_id": translation["id"],
            "expected_translation_revision": translation["approved_revision"],
            "mix": {"background": "separated"},
        },
    )
    assert (
        denied.status_code == 409
        and denied.json()["error"]["code"] == "DUBBING_SEPARATOR_NOT_PREPARED"
    )
    run = start_dub(client, project, translation, background="outside_dialogue")
    job = run["latest_job"]["job_id"]
    assert client.post(f"{API}/jobs/{job}/cancel").json()["status"] == "cancelled"
    assert client.post(f"{API}/jobs/{job}/retry").status_code == 202
    voice, verifier = FixtureTamilVoice(), FixtureTamilVerifier()
    run_worker(client, database, settings, voice, verifier)
    rendered = render(
        client, database, settings, f"{API}/dubbing-runs/{run['id']}", voice, verifier
    )
    assert rendered["report"]["warnings"] and "BACKGROUND" in rendered["artifacts"]


@pytest.mark.real_dubbing
@pytest.mark.skipif(
    not os.getenv("TAMIL_DUB_REAL_DUBBING_MODELS"),
    reason="opt-in local Piper and Tamil Whisper model smoke test",
)
def test_real_piper_whisper_and_mp4(local, settings, tmp_path, monkeypatch):
    client, database = local
    settings.max_video_duration_seconds = 15
    settings.model_cache_dir = Path(os.environ["TAMIL_DUB_REAL_DUBBING_MODELS"])
    settings.dubbing_voice_dir = settings.model_cache_dir / "piper"
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    path = tmp_path / "demo.mp4"
    subprocess.run(
        [
            settings.ffmpeg_path,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=teal:s=160x120:r=24:d=7",
            "-f",
            "lavfi",
            "-i",
            "sine=440:duration=7",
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
    project = client.post(
        f"{API}/projects", json={"name": "Offline real dubbing model test"}
    ).json()["id"]
    assert (
        client.post(
            f"{API}/projects/{project}/upload", files={"file": (path.name, path.read_bytes())}
        ).status_code
        == 200
    )

    class LongFixture(FixtureEngine):
        def transcribe(self, *args):
            reply = super().transcribe(*args)
            reply["segments"][0]["end"] = 5.8
            return reply

    begin(client, project)
    run_claim(database, settings, LongFixture())
    english = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{english['id']}", json={"revision": 1, "reviewed": True}
        ).status_code
        == 200
    )
    version = client.post(
        f"{API}/projects/{project}/approve", json={"transcript_version": 2}
    ).json()["approved_transcript_version"]
    translation = tamil_approval(client, database, settings, project, version)
    voice, verifier = Piper(settings), TamilVerifier(settings)
    assert voice.ready() and verifier.ready()
    run = start_dub(client, project, translation)
    run_worker(client, database, settings, voice, verifier)
    root = f"{API}/dubbing-runs/{run['id']}"
    row = client.get(root + "/segments").json()[0]
    assert row["verification"]["voice"]["provider"] == "piper"
    assert row["verification"]["sample_rate"] == 22050
    assert row["verification"]["status"] in {"matched", "review"}
    result = render(client, database, settings, root, voice, verifier)
    assert abs(result["report"]["video"]["duration_ms"] - 7000) <= 100
    assert result["report"]["timeline"][0]["start_sample"] == 9600
    print(
        "Real Piper/Whisper/FFmpeg:",
        row["placement"]["measured_duration_ms"],
        row["verification"]["token_error_ratio"],
        result["report"]["loudness"],
        result["report"]["video"],
    )
