from dataclasses import dataclass

from app.core.errors import AppError


@dataclass(frozen=True)
class Reply:
    text: str | None
    input_tokens: int | None
    output_tokens: int | None
    request_id: str | None
    error: AppError | None = None


class OpenAIProvider:
    def __init__(self, settings):
        self.settings = settings
        self._client = None

    def complete(self, model, instructions, payload, response_schema, max_output):
        from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

        if not self.settings.has_openai_key():
            return Reply(
                None,
                0,
                0,
                None,
                AppError("OPENAI_API_KEY_MISSING", "Configure the backend OpenAI API key.", 503),
            )
        if self._client is None:
            self._client = OpenAI(
                api_key=self.settings.openai_api_key.get_secret_value().strip(),
                base_url="https://api.openai.com/v1",
                max_retries=0,
                timeout=self.settings.translation_request_timeout_seconds,
            )
        options = {"reasoning": {"effort": "minimal"}} if model.startswith("gpt-5-mini") else {}
        try:
            response = self._client.responses.create(
                model=model,
                instructions=instructions,
                input=payload,
                max_output_tokens=max_output,
                text={
                    "format": {
                        "type": "json_schema",
                        "strict": True,
                        "name": "tamildub",
                        "schema": response_schema,
                    }
                },
                store=False,
                **options,
            )
        except (APITimeoutError, APIConnectionError):
            return Reply(
                None,
                None,
                None,
                None,
                AppError(
                    "PROVIDER_TIMEOUT",
                    "The provider response could not be confirmed. Reserved usage is retained.",
                    503,
                ),
            )
        except APIStatusError as exc:
            status = exc.status_code
            code = getattr(exc, "code", None)
            if status in {401, 403}:
                error = AppError(
                    "PROVIDER_AUTHENTICATION_FAILED", "Check the backend key and model access.", 503
                )
            elif status == 404:
                error = AppError(
                    "MODEL_NOT_AVAILABLE",
                    "The configured provider model is unavailable to this key.",
                    503,
                )
            elif status == 429 and code == "insufficient_quota":
                error = AppError(
                    "PROVIDER_QUOTA_EXCEEDED", "The provider reported insufficient quota.", 503
                )
            elif status == 429:
                error = AppError(
                    "PROVIDER_RATE_LIMIT", "The provider rate limited this request.", 503, True
                )
            elif status >= 500 or status == 408:
                error = AppError(
                    "PROVIDER_UNCERTAIN",
                    "The provider did not confirm the request outcome. Reserved usage is retained.",
                    503,
                )
            else:
                error = AppError(
                    "PROVIDER_REJECTED", "The provider rejected the configured request.", 422
                )
            unknown = status >= 500 or status == 408
            return Reply(
                None, None if unknown else 0, None if unknown else 0, exc.request_id, error
            )
        usage = response.usage
        tokens = (usage.input_tokens, usage.output_tokens) if usage else (None, None)
        request_id = getattr(response, "_request_id", None) or response.id
        if response.status != "completed":
            return Reply(
                None,
                *tokens,
                request_id,
                AppError("PROVIDER_INCOMPLETE", "The provider did not complete this batch.", 422),
            )
        for item in response.output:
            if item.type == "message" and any(part.type == "refusal" for part in item.content):
                return Reply(
                    None,
                    *tokens,
                    request_id,
                    AppError(
                        "PROVIDER_REFUSAL", "The provider declined this translation batch.", 422
                    ),
                )
        return Reply(response.output_text, *tokens, request_id)
