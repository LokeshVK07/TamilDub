from pathlib import Path

from pydantic import BaseModel, Field

VOICE = "rasa-male"
MODEL_FILE = "ta_IN-rasa_male-medium.onnx"
MODEL_REPO = "tinisoft/piper-ta_IN-rasa_male-medium"
DEMUCS_FILE = "955717e8-8726e21a.th"
DEMUCS_SHA256 = "8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4"


class DubbingConfig(BaseModel):
    dubbing_enabled: bool = True
    dubbing_tts_python: Path | None = None
    dubbing_voice_dir: Path | None = None
    dubbing_asr_model: str = "tiny"
    dubbing_require_asr: bool = False
    dubbing_separator_python: Path | None = None
    dubbing_separator_cache: Path | None = None
    dubbing_max_segment_graphemes: int = Field(240, ge=40, le=600)
    dubbing_tts_timeout_seconds: int = Field(180, ge=10, le=900)
    dubbing_separator_timeout_seconds: int = Field(600, ge=30, le=3600)
    dubbing_max_speed: float = Field(1.15, ge=1, le=1.3)
    dubbing_max_job_retries: int = Field(2, ge=0, le=5)
