from decimal import Decimal

from pydantic import BaseModel, Field, SecretStr

DEFAULT_MODEL = "gpt-5-mini-2025-08-07"
PRICING_VERSION = "openai-standard-2026-11-30"
CONTEXT_FAN_IN = 4
# USD per million tokens. Standard tier, with no assumed cache discount.
DEFAULT_PRICES = {DEFAULT_MODEL: ("0.25", "2.00"), "gpt-5-mini": ("0.25", "2.00")}


class TranslationConfig(BaseModel):
    openai_api_key: SecretStr | None = None
    openai_context_model: str = DEFAULT_MODEL
    openai_translation_model: str = DEFAULT_MODEL
    openai_localization_model: str = DEFAULT_MODEL
    openai_verification_model: str = DEFAULT_MODEL
    openai_correction_model: str = DEFAULT_MODEL
    openai_escalation_model: str = ""
    translation_enabled: bool = True
    translation_job_budget_usd: Decimal = Field(Decimal("0"), ge=0, le=1000, decimal_places=6)
    translation_daily_budget_usd: Decimal = Field(Decimal("0"), ge=0, le=10000, decimal_places=6)
    translation_batch_target_segments: int = Field(12, ge=1, le=24)
    translation_context_neighbor_segments: int = Field(3, ge=0, le=5)
    translation_max_correction_rounds: int = Field(2, ge=0, le=3)
    translation_max_request_retries: int = Field(2, ge=0, le=3)
    translation_request_timeout_seconds: int = Field(90, ge=5, le=180)
    translation_max_input_tokens: int = Field(32000, ge=4000, le=100000)
    translation_max_output_tokens: int = Field(8192, ge=1000, le=16000)
    translation_max_requests: int = Field(500, ge=1, le=1000)
    translation_cache_enabled: bool = True
    translation_model_prices: dict[str, tuple[Decimal, Decimal]] = Field(default_factory=dict)

    def translation_models(self):
        return {
            "context": self.openai_context_model.strip(),
            "translate": self.openai_translation_model.strip(),
            "localize": self.openai_localization_model.strip(),
            "verify": self.openai_verification_model.strip(),
            "correct": self.openai_correction_model.strip(),
            "consistency": self.openai_verification_model.strip(),
            "backtranslate": (
                self.openai_escalation_model or self.openai_verification_model
            ).strip(),
        }

    def translation_prices(self):
        return {
            **{
                key: tuple(Decimal(rate) for rate in value) for key, value in DEFAULT_PRICES.items()
            },
            **self.translation_model_prices,
        }

    def has_openai_key(self):
        return bool(self.openai_api_key and self.openai_api_key.get_secret_value().strip())
