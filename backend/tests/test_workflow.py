import os
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.dubbing.voice import Piper, TamilVerifier
from app.models import Job
from app.services.storage import Storage
from app.services.whisper_engine import WhisperEngine
from app.translation.models import TranslationRevision
from app.workflow import Automation
from tests.conftest import FixtureEngine
from tests.dubbing_fixture import FixtureTamilVerifier, FixtureTamilVoice
from tests.test_api import run_claim
from tests.test_dubbing import run_worker
from tests.test_translation import API, configure, consent, work
from tests.translation_fixture import FixtureTranslationProvider


def test_workflow_spend_gate_automatic_snapshots_restart_and_render(uploaded, settings):
    client, database, project = uploaded
    configure(settings)
    voice, verifier = FixtureTamilVoice(), FixtureTamilVerifier()
    path = f"{API}/projects/{project}/workflow"
    body = {"profile": {"quality_mode": "standard"}, "allow_automatic_authorization": True}

    def tick():
        # Construct a new coordinator so each transition proves it can resume from SQLite alone.
        Automation(settings, database, Storage(settings), voice=voice, verifier=verifier).tick()
        return client.get(path).json()

    assert client.get(path).status_code == 204
    first = client.post(path, json=body)
    assert first.status_code == 202, first.text
    assert client.post(path, json=body).json()["id"] == first.json()["id"]
    assert client.post(path, json={}).status_code == 409
    run_claim(database, settings, FixtureEngine())
    assert tick()["state"] == "source_review"
    assert client.post(path + "/estimate").status_code == 409
    cue = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{cue['id']}", json={"revision": cue["revision"], "reviewed": True}
        ).status_code
        == 200
    )
    cue = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    speaker = client.patch(
        f"{API}/segments/{cue['id']}", json={"revision": cue["revision"], "speaker_id": "Narrator"}
    )
    assert speaker.status_code == 200
    assert speaker.json()["speaker_id"] == "Narrator"
    assert tick()["state"] == "spend_review"
    quote = client.post(path + "/estimate")
    assert quote.status_code == 200, quote.text
    credentials = consent(quote.json(), "0.3")
    assert (
        client.post(
            path + "/authorize",
            json={**credentials, "external_text_processing_confirmed": False},
        ).status_code
        == 409
    )
    accepted = client.post(path + "/authorize", json=credentials)
    assert accepted.status_code == 202, accepted.text
    assert client.post(path + "/authorize", json=credentials).status_code == 409
    work(client, database, settings, FixtureTranslationProvider())
    result = tick()
    assert result["dubbing_id"], result
    assert result["translation_approval"] == result["source_approval"] == "auto_authorized"
    revision = result["translation_revision"]
    with database.read() as session:
        assert (
            session.scalar(
                select(TranslationRevision.approval).where(
                    TranslationRevision.run_id == result["translation_id"],
                    TranslationRevision.revision == revision,
                )
            )
            == "auto_authorized"
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Job)
                .where(
                    Job.project_id == project,
                    Job.job_type == "translation",
                )
            )
            == 1
        )
    manual = client.post(
        f"{API}/projects/{project}/dubbing-runs",
        json={
            "translation_id": result["translation_id"],
            "expected_translation_revision": revision,
        },
    )
    assert manual.status_code == 409
    run_worker(client, database, settings, voice, verifier)
    assert tick()["stage"] == "render"
    tick()
    run_worker(client, database, settings, voice, verifier)
    result = tick()
    assert result["state"] == "complete", result
    assert not result["render_approved"]
    assert set(result["artifacts"]) >= {"VIDEO", "SRT", "VTT", "QUALITY"}
    cue = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{cue['id']}",
            json={"revision": cue["revision"], "source_text": "Hello again."},
        ).status_code
        == 200
    )
    assert client.get(path).json()["state"] == "stale"


def test_workflow_requires_human_approval_without_policy(uploaded, settings):
    client, database, project = uploaded
    path = f"{API}/projects/{project}/workflow"
    assert client.post(path, json={}).status_code == 202
    run_claim(database, settings, FixtureEngine())
    automation = Automation(settings, database, Storage(settings))
    automation.tick()
    assert client.get(path).json()["state"] == "source_review"
    cue = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{cue['id']}", json={"revision": cue["revision"], "reviewed": True}
        ).status_code
        == 200
    )
    automation.tick()
    assert client.get(path).json()["state"] == "source_review"


@pytest.mark.real_dubbing
@pytest.mark.skipif(os.getenv("TAMIL_DUB_REAL_CHAIN") != "1", reason="opt-in real-chain fixture")
def test_real_chain_uses_local_english_asr_female_voice_and_render(local, settings):
    settings.model_cache_dir = Path(os.environ["TAMIL_DUB_REAL_DUBBING_MODELS"])
    settings.max_video_duration_seconds = 30
    settings.max_upload_size_mb = 10
    settings.dubbing_asr_model = os.getenv("TAMIL_DUB_REAL_CHAIN_TAMIL_ASR", "tiny")
    configure(settings)
    client, database = local
    media = Path(os.environ["TAMIL_DUB_REAL_MODEL_VIDEO"])
    project = client.post(
        f"{API}/projects", json={"name": "Local model chain with fixture translation"}
    ).json()["id"]
    response = client.post(
        f"{API}/projects/{project}/upload", files={"file": (media.name, media.read_bytes())}
    )
    assert response.status_code == 200, response.text
    path = f"{API}/projects/{project}/workflow"
    response = client.post(
        path,
        json={
            "profile": {"quality_mode": "standard"},
            "voice": "rasa-female",
            "allow_automatic_authorization": True,
        },
    )
    assert response.status_code == 202, response.text
    run_claim(database, settings, WhisperEngine(settings))
    recorded = client.get(f"{API}/projects/{project}/segments").json()["segments"]
    assert recorded and any(row["words"] for row in recorded)
    voice, verifier = Piper(settings), TamilVerifier(settings)
    assert voice.for_voice("rasa-female").ready() and verifier.ready()
    automation = Automation(settings, database, Storage(settings), voice=voice, verifier=verifier)
    for row in recorded:
        assert (
            client.patch(
                f"{API}/segments/{row['id']}",
                json={
                    "revision": row["revision"],
                    "reviewed": True,
                },
            ).status_code
            == 200
        )
    automation.tick()
    estimate = client.post(path + "/estimate")
    assert estimate.status_code == 200, estimate.text
    assert client.post(path + "/authorize", json=consent(estimate.json(), "0.4")).status_code == 202
    work(client, database, settings, FixtureTranslationProvider())
    automation.tick()
    workflow = client.get(path).json()
    assert workflow["dubbing_id"], workflow
    run_worker(client, database, settings, voice, verifier)
    dubbing = f"{API}/dubbing-runs/{workflow['dubbing_id']}"
    measured = client.get(dubbing + "/segments").json()
    assert measured and all(
        cue["verification"]["voice"]["voice"] == "rasa-female" for cue in measured
    )
    for cue in measured:
        if cue["verification"]["status"] != "matched":
            result = client.patch(
                f"{API}/speech-segments/{cue['id']}",
                json={
                    "expected_revision": cue["revision"],
                    "reviewed": True,
                },
            )
            assert result.status_code == 200, result.text
    automation.tick()
    workflow = client.get(path).json()
    assert workflow["stage"] == "render", workflow
    run_worker(client, database, settings, voice, verifier)
    automation.tick()
    workflow = client.get(path).json()
    assert workflow["render_id"] and workflow["state"] in {"complete", "render_review"}, workflow
    result = client.get(dubbing + "/renders").json()[0]
    print(
        "Real local chain:",
        result["report"]["video"],
        result["report"]["loudness"],
        [row["verification"]["token_error_ratio"] for row in measured],
    )
    assert (
        client.get(
            f"{API}/renders/{workflow['render_id']}/video",
            headers={
                "Range": "bytes=0-15",
            },
        ).status_code
        == 206
    )
