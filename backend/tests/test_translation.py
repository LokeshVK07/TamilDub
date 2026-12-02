import json
from decimal import Decimal
from threading import Event

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import select

from app.models import Project, ProjectState
from app.services.storage import Storage
from app.translation.linguistics import factual_issues, number_tokens
from app.translation.models import ApiUsage
from app.translation.pipeline import TranslationPipeline
from app.translation.schemas import DubbingScript
from app.workers.job_queue import Queue
from app.workers.runner import execute_claim
from tests.conftest import FixtureEngine
from tests.test_api import begin, run_claim
from tests.translation_fixture import EDITED, TAMIL, FixtureTranslationProvider

API = "/api/v1"


@pytest.fixture
def approved(uploaded, settings):
    client, database, project = uploaded
    begin(client, project)
    run_claim(database, settings, FixtureEngine())
    row = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{row['id']}", json={"revision": 1, "reviewed": True}
        ).status_code
        == 200
    )
    result = client.post(f"{API}/projects/{project}/approve", json={"transcript_version": 2})
    assert result.status_code == 200, result.text
    return client, database, project, row["id"], result.json()["approved_transcript_version"]


def configure(settings, job="1", daily="2"):
    settings.openai_api_key = SecretStr("offline-fixture")
    settings.translation_job_budget_usd = Decimal(job)
    settings.translation_daily_budget_usd = Decimal(daily)


def consent(estimate, amount="0.3"):
    return {
        "estimate_id": estimate["estimate_id"],
        "spend_confirmed": True,
        "external_text_processing_confirmed": True,
        "approved_maximum_cost_usd": amount,
    }


def quote(client, project, version, **changes):
    body = {"source_transcript_version": version, **changes}
    response = client.post(f"{API}/projects/{project}/translation-estimate", json=body)
    assert response.status_code == 200, response.text
    return body, response.json()


def start(client, project, version, **changes):
    body, estimate = quote(client, project, version, **changes)
    response = client.post(
        f"{API}/projects/{project}/translations", json={**body, **consent(estimate)}
    )
    assert response.status_code == 202, response.text
    return response.json()


def work(client, database, settings, provider, expected="completed"):
    queue = Queue(database, settings)
    claim = queue.claim("translation-fixture")
    assert claim
    execute_claim(
        queue,
        TranslationPipeline(queue, Storage(settings), provider),
        claim,
        "translation-fixture",
        Event(),
    )
    job = client.get(f"{API}/jobs/{claim.job_id}").json()
    assert job["status"] == expected, job
    return job


def operate(client, run, operation, segment_ids=None):
    body = {"expected_revision": run["revision"], "segment_ids": segment_ids or []}
    url = f"{API}/translations/{run['id']}/{operation}"
    quoted = client.post(url + "/estimate", json=body)
    assert quoted.status_code == 200, quoted.text
    started = client.post(url, json={**body, **consent(quoted.json())})
    assert started.status_code == 202, started.text
    return started.json()


def test_approved_source_provider_consent_and_limits(approved, settings):
    client, db, project, _, version = approved
    assert (
        client.get(f"{API}/projects/{project}/translation-readiness").json()["provider_blocker"]
        == "OPENAI_API_KEY_MISSING"
    )
    configure(settings, job="0", daily="0")
    body, estimate = quote(client, project, version)
    assert estimate["blocker"] == "TRANSLATION_BUDGET_REQUIRED"
    endpoint = f"{API}/projects/{project}/translations"
    assert (
        client.post(endpoint, json={**body, **consent(estimate)}).json()["error"]["code"]
        == "TRANSLATION_BUDGET_REQUIRED"
    )
    configure(settings)
    body, estimate = quote(client, project, version)
    assert (
        client.post(
            endpoint,
            json={**body, **consent(estimate), "external_text_processing_confirmed": False},
        ).status_code
        == 409
    )
    assert (
        client.post(endpoint, json={**body, **consent(estimate, "1.1")}).json()["error"]["code"]
        == "TRANSLATION_BUDGET_EXCEEDED"
    )
    assert (
        client.post(
            endpoint, json={**body, **consent(estimate), "localization_style": "formal"}
        ).json()["error"]["code"]
        == "TRANSLATION_ESTIMATE_STALE"
    )
    record = client.post(endpoint, json={**body, **consent(estimate, "0.000001")})
    assert record.status_code == 202
    provider = FixtureTranslationProvider()
    outcome = work(client, db, settings, provider, expected="failed")
    assert outcome["error"]["code"] == "TRANSLATION_BUDGET_EXCEEDED"
    assert not provider.calls


def test_translation_edit_approval_and_stale_source(approved, settings):
    client, db, project, original_id, version = approved
    configure(settings)
    run = start(client, project, version, quality_mode="high")
    provider = FixtureTranslationProvider()
    assert work(client, db, settings, provider)["progress"] == 100
    assert len(provider.calls) == 5
    root = f"{API}/translations/{run['id']}"
    run = client.get(root).json()
    assert run["revision"] == 1 and run["source_version"] == version
    assert client.get(f"{API}/projects/{project}").json()["status"] == "transcript_approved"
    rows = client.get(root + "/segments").json()["segments"]
    assert rows[0]["source"]["id"] == original_id
    assert rows[0]["draft"]["tamil_text"] == TAMIL
    edits = f"{API}/translation-segments/{rows[0]['id']}"
    assert (
        client.patch(edits, json={"expected_revision": 1, "current_tamil_text": EDITED}).status_code
        == 200
    )
    assert (
        client.patch(edits, json={"expected_revision": 1, "current_tamil_text": TAMIL}).status_code
        == 409
    )
    assert client.post(root + "/approve", json={"expected_revision": 2}).status_code == 409
    run = client.get(root).json()
    operate(client, run, "revalidate", [original_id])
    work(client, db, settings, provider)
    run = client.get(root).json()
    assert run["revision"] == 3
    approval = client.post(root + "/approve", json={"expected_revision": 3})
    assert approval.status_code == 200, approval.text
    artifacts = {r["kind"]: r for r in client.get(root + "/artifacts").json()}
    script_id = artifacts["DUBBING_SCRIPT"]["id"]
    script = client.get(f"{API}/artifacts/{script_id}/download").json()
    parsed = DubbingScript.model_validate(script)
    invalid_segment = {**script["segments"][0], "end_ms": script["segments"][0]["start_ms"]}
    with pytest.raises(ValidationError, match="timestamps"):
        DubbingScript.model_validate({**script, "segments": [invalid_segment]})
    assert str(parsed.segments[0].segment_id) == original_id
    assert parsed.segments[0].tamil_text == EDITED
    assert parsed.segments[0].start_ms == rows[0]["source"]["start_ms"]
    assert parsed.approved_translation_revision == approval.json()["approved_revision"]
    srt = client.get(f"{API}/artifacts/{artifacts['TAMIL_SRT']['id']}/download")
    assert EDITED in srt.content.decode()
    original = client.get(f"{API}/projects/{project}/segments").json()["segments"][0]
    assert (
        client.patch(
            f"{API}/segments/{original_id}",
            json={
                "revision": original["revision"],
                "source_text": "Welcome again.",
            },
        ).status_code
        == 200
    )
    stale = client.get(root).json()
    assert stale["status"] == "stale" and stale["approved_revision"] is None
    assert "DUBBING_SCRIPT" not in [item["kind"] for item in client.get(root + "/artifacts").json()]
    historic = client.get(
        root + f"/artifacts?revision={parsed.approved_translation_revision}"
    ).json()
    assert any(item["kind"] == "DUBBING_SCRIPT" and item["historical"] for item in historic)
    assert client.get(f"{API}/artifacts/{script_id}/download").json() == script


def test_translation_cache_repair_glossary_and_deletion(approved, settings):
    client, db, project, _, version = approved
    configure(settings)
    glossary = f"{API}/projects/{project}/glossary"
    term = {"english": "world", "tamil": "உலகமே", "locked": True}
    assert client.post(glossary, json=term).status_code == 201
    assert client.post(glossary, json=term).json()["error"]["code"] == "GLOSSARY_CONFLICT"
    provider = FixtureTranslationProvider(wrong_number=True)
    first = start(client, project, version, quality_mode="standard")
    work(client, db, settings, provider)
    assert any("Correct only" in instructions for _, instructions, _, _ in provider.calls)
    assert not client.get(f"{API}/translations/{first['id']}/quality").json()["critical_issues"]
    calls = len(provider.calls)
    second = start(client, project, version, quality_mode="standard")
    work(client, db, settings, provider)
    assert len(provider.calls) == calls
    assert client.get(f"{API}/translations/{second['id']}").json()["cache_hits"] > 0
    assert client.get(f"{API}/translations/{second['id']}/usage").json()["request_count"] == 0
    assert client.delete(f"{API}/projects/{project}").status_code == 204
    with db.read() as session:
        assert session.get(Project, project) is None
        records = list(session.scalars(select(ApiUsage)))
        assert records and all(
            record.project_id is None and record.run_id is None for record in records
        )


def test_uncertain_charge_and_failed_translation_leave_english_available(approved, settings):
    client, db, project, _, version = approved
    configure(settings)
    run = start(client, project, version, quality_mode="standard")
    provider = FixtureTranslationProvider(ambiguous=True)
    job = work(client, db, settings, provider, expected="failed")
    assert not job["can_retry"] and len(provider.calls) == 1
    usage = client.get(f"{API}/translations/{run['id']}/usage").json()
    assert Decimal(usage["uncertain_usage_usd"]) > 0
    assert Decimal(usage["estimated_cost_usd"]) == 0
    assert (
        client.get(f"{API}/projects/{project}").json()["status"] == ProjectState.TRANSCRIPT_APPROVED
    )


def test_deterministic_checks_preserve_negation_numbers_and_script():
    assert number_tokens("௧௨.௫ kg") == number_tokens("12.5 kg")
    draft = {
        "tamil_text": "10 kg சேர்க்கவும்.",
        "subtitle_text": "10 kg சேர்க்கவும்.",
        "speech_text": "சேர்க்கவும்.",
    }
    issues = factual_issues({"source_text": "Do not add 1.0 kg."}, draft, [])
    assert {item["code"] for item in issues} >= {"NUMERIC_MISMATCH", "NEGATION_RISK"}


def test_openai_sdk_adapter_uses_strict_response_without_network(settings):
    import httpx2
    from openai import OpenAI

    from app.translation.provider import OpenAIProvider
    from app.translation.schemas import Context

    configure(settings)
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx2.Response(
            200,
            headers={"x-request-id": "offline-response"},
            json={
                "id": "resp_fixture",
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "id": "msg_fixture",
                        "status": "completed",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": '{"summary":"fixture"}',
                                "annotations": [],
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
            },
        )

    provider = OpenAIProvider(settings)
    with OpenAI(
        api_key="offline-key",
        base_url="https://api.openai.com/v1",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    ) as offline:
        provider._client = offline
        response = provider.complete(
            settings.openai_context_model, "Instructions", "{}", Context.model_json_schema(), 1000
        )
    assert response.text == '{"summary":"fixture"}'
    assert response.request_id == "offline-response" and response.input_tokens == 100
    assert seen[0]["store"] is False
    assert seen[0]["text"]["format"]["strict"] is True
    assert not seen[0].get("tools")
