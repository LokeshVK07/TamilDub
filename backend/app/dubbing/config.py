from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

VOICE = "rasa-male"
MODEL_FILE = "ta_IN-rasa_male-medium.onnx"
MODEL_REPO = "tinisoft/piper-ta_IN-rasa_male-medium"
VoiceId = Literal["rasa-male", "rasa-female"]
VOICES = {
    VOICE: (
        "Rasa Tamil male",
        MODEL_FILE,
        MODEL_REPO,
        "0b041f8e882b1e6f41f427169be25bcb0e94f352",
        "0df057808d684ce59e3fd1cb02d6bfd5ef860d14a9e3c515c65ca5c61062ce39",
        "b4e9c2b637d80f4a6de1be6ffd6c7ae1bc97a1420698e2bf9df7fedc352488d1",
    ),
    "rasa-female": (
        "Rasa Tamil female",
        "ta_IN-rasa_female-medium.onnx",
        "tinisoft/piper-ta_IN-rasa_female-medium",
        "89e15edafc8b31e66ddf25f2adbe3bd3f20a9496",
        "1befd7c4034429cecf3143d5eab4810b29833420aedb951bef4092779d074d59",
        "e49a5f947bfe64bc232d9f900a163b3b771b812780fd8efe0d411a3d8f4b4ee2",
    ),
}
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
