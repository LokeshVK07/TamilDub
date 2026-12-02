import json

from app.translation.provider import Reply

TAMIL = "வணக்கம் உலகமே."
EDITED = "உலகத்தினருக்கு வணக்கம்."


class FixtureTranslationProvider:
    """Deterministic provider available only under tests."""

    def __init__(self, malformed=False, wrong_number=False, ambiguous=False):
        self.calls = []
        self.malformed = malformed
        self.wrong_number = wrong_number
        self.ambiguous = ambiguous

    def complete(self, model, instructions, payload, response_schema, max_output):
        data = json.loads(payload)
        self.calls.append((model, instructions, data, max_output))
        fields = response_schema["properties"]
        if self.ambiguous:
            from app.core.errors import AppError

            return Reply(
                None,
                None,
                None,
                None,
                AppError("PROVIDER_TIMEOUT", "Fixture outcome unavailable.", 503),
            )
        if "summary" in fields:
            result = {
                "summary": "A respectful greeting.",
                "audience": "General",
                "tone": "Friendly",
                "recurring_entities": [],
                "ambiguities": [],
                "terms": [],
            }
        elif "checked_ids" in fields:
            result = {
                "checked_ids": [item["segment_id"] for item in data["requested"]],
                "findings": [],
            }
        elif "requested" not in data:
            result = {"segments": [{"segment_id": key, "english": "Hello world."} for key in data]}
        else:
            ta = "வணக்கம் 99." if self.wrong_number and "Correct only" not in instructions else TAMIL
            result = {
                "segments": [
                    {
                        "segment_id": item["segment_id"],
                        "tamil_text": ta,
                        "subtitle_text": ta,
                        "speech_text": ta,
                        "emotion": "friendly",
                        "pronunciation_hints": [],
                    }
                    for item in data["requested"]
                ]
            }
            if self.malformed:
                result["segments"] = []
        return Reply(json.dumps(result, ensure_ascii=False), 200, 80, f"fixture-{len(self.calls)}")
