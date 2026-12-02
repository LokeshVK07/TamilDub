from threading import Event

from app.models import Job, now
from app.services.storage import Storage
from app.translation.pipeline import TranslationPipeline
from app.workers.job_queue import Queue
from app.workers.runner import execute_claim
from tests.test_translation import API, approved, configure, consent, start, work
from tests.translation_fixture import FixtureTranslationProvider

__all__ = ["approved"]


def test_worker_restart_reuses_confirmed_provider_checkpoint(approved, settings):
    client, database, project, _, version = approved
    configure(settings)
    start(client, project, version, quality_mode="standard")
    stopping = Event()

    class InterruptedProvider(FixtureTranslationProvider):
        def complete(self, *args):
            output = super().complete(*args)
            stopping.set()
            return output

    provider = InterruptedProvider()
    queue = Queue(database, settings)
    claim = queue.claim("interrupted-worker")
    execute_claim(
        queue,
        TranslationPipeline(queue, Storage(settings), provider),
        claim,
        "interrupted-worker",
        stopping,
    )
    snapshot = client.get(f"{API}/jobs/{claim.job_id}").json()
    assert snapshot["status"] == "queued" and len(provider.calls) == 1
    with database.write() as session:
        session.get(Job, claim.job_id).available_at = now()
    replacement = FixtureTranslationProvider()
    work(client, database, settings, replacement)
    assert len(replacement.calls) == 2
    assert not any("Summarize the supplied" in call[1] for call in replacement.calls)


def test_nonconforming_provider_batch_has_bounded_requests(approved, settings):
    client, db, project, _, version = approved
    configure(settings)
    run = start(client, project, version, quality_mode="standard")
    provider = FixtureTranslationProvider(malformed=True)
    job = work(client, db, settings, provider, expected="failed")
    assert job["error"]["code"] == "INCOMPLETE_TRANSLATION_BATCH"
    assert len(provider.calls) == 1 + 1 + settings.translation_max_request_retries
    assert client.get(f"{API}/translations/{run['id']}/segments").json()["segments"] == []
    assert client.post(f"{API}/jobs/{job['job_id']}/retry").status_code == 409


def test_glossary_refresh_is_a_separate_run(approved, settings):
    client, db, project, _, version = approved
    configure(settings)
    original = start(client, project, version, quality_mode="standard")
    work(client, db, settings, FixtureTranslationProvider())
    term = client.post(
        f"{API}/projects/{project}/glossary", json={"english": "world", "tamil": "உலகமே"}
    )
    assert term.status_code == 201
    root = f"{API}/translations/{original['id']}"
    assert client.get(root).json()["dependency_status"] == "glossary_changed"
    body = {"expected_revision": 1, "use_current_glossary": True, "segment_ids": []}
    quote = client.post(root + "/regenerate/estimate", json=body)
    assert quote.status_code == 200, quote.text
    new = client.post(root + "/regenerate", json={**body, **consent(quote.json())})
    assert new.status_code == 202, new.text
    assert new.json()["id"] != original["id"]
    work(client, db, settings, FixtureTranslationProvider())
    assert client.get(f"{API}/translations/{new.json()['id']}").json()["status"] == "draft"
    assert client.get(root).json()["status"] == "stale"


def test_source_change_after_request_keeps_run_historical(approved, settings):
    client, db, project, source_id, version = approved
    configure(settings)
    run = start(client, project, version, quality_mode="standard")

    class ChangingSource(FixtureTranslationProvider):
        def complete(self, *args):
            output = super().complete(*args)
            if len(self.calls) == 1:
                cue = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
                edited = client.patch(
                    f"{API}/segments/{source_id}",
                    json={
                        "revision": cue["revision"],
                        "source_text": "A new source sentence.",
                    },
                )
                assert edited.status_code == 200
            return output

    work(client, db, settings, ChangingSource())
    root = f"{API}/translations/{run['id']}"
    assert client.get(root).json()["status"] == "stale"
    assert (
        client.get(root + "/segments").json()["segments"][0]["source"]["source_text"]
        == "Hello world."
    )
    assert (
        client.post(root + "/approve", json={"expected_revision": 1}).json()["error"]["code"]
        == "STALE_TRANSLATION"
    )
