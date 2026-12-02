import json
from pathlib import Path

import pytest

from app.translation.linguistics import factual_issues, number_sequence

EVALUATION = json.loads(
    (Path(__file__).parent / "fixtures/translation_evaluation_v1.json").read_text(encoding="utf-8")
)
ADVERSARIAL = [case for case in EVALUATION["cases"] if case.get("expected_flags")]


@pytest.mark.parametrize("case", ADVERSARIAL, ids=[case["id"] for case in ADVERSARIAL])
def test_expected_deterministic_flags(case):
    draft = dict.fromkeys(("tamil_text", "subtitle_text", "speech_text"), case["incorrect_tamil"])
    reported = {
        item["code"] for item in factual_issues({"source_text": case["segments"][0]}, draft, [])
    }
    assert reported.issuperset(case["expected_flags"])


def test_currency_notation_normalizes_without_converting_currency():
    assert number_sequence("$15 and 50 USD") == number_sequence("USD 15 and $50")
    assert number_sequence("$15") != number_sequence("₹15")
