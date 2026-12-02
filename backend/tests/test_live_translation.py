"""Explicitly authorised, billed fixture test. Offline regressions skip this file."""

import os

import pytest

from app.translation.provider import OpenAIProvider
from tests.test_translation import API, approved, consent, quote, work

__all__ = ["approved"]
pytestmark = [
    pytest.mark.live_openai,
    pytest.mark.skipif(
        os.getenv("TAMIL_DUB_LIVE_OPENAI_TEST") != "I_AUTHORISE_OPENAI_CHARGES",
        reason="Live OpenAI requests require separate explicit authorisation",
    ),
]


def test_live_translation_when_charges_explicitly_authorised(approved, settings):
    cap = os.getenv("TAMIL_DUB_LIVE_TEST_CAP_USD")
    assert cap and settings.has_openai_key(), "Configure the backend key and explicit live cost cap"
    client, database, project, _, version = approved
    options, estimate = quote(client, project, version, quality_mode="standard")
    response = client.post(
        f"{API}/projects/{project}/translations", json={**options, **consent(estimate, cap)}
    )
    assert response.status_code == 202, response.text
    work(client, database, settings, OpenAIProvider(settings))
    root = f"{API}/translations/{response.json()['id']}"
    assert client.get(root + "/quality").json()["translated_segments"] == 1
    assert client.get(root + "/usage").json()["request_count"] > 0
