from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.dubbing.config import VOICE, VoiceId
from app.translation.schemas import Strict


class Mix(Strict):
    background: Literal["dialogue_only", "outside_dialogue", "separated"] = "dialogue_only"
    dialogue_gain_db: float = Field(0, ge=-12, le=9)
    background_gain_db: float = Field(-14, ge=-36, le=0)
    background_duck_db: float = Field(-6, ge=-24, le=0)
    include_original_track: bool = False


class CreateDub(Strict):
    translation_id: UUID
    expected_translation_revision: int = Field(ge=1)
    voice: VoiceId = VOICE
    speaker_voices: dict[
        Annotated[str, StringConstraints(min_length=1, max_length=48)], VoiceId
    ] = Field(default_factory=dict, max_length=64)
    mix: Mix = Field(default_factory=Mix)


class Revision(Strict):
    expected_revision: int = Field(ge=1)


class MixEdit(Revision):
    mix: Mix


class CueEdit(Revision):
    speech_rate: float | None = Field(None, ge=0.8, le=1.25)
    start_override_ms: int | None = Field(None, ge=0)
    reviewed: bool | None = None
    voice_override: VoiceId | None = None

    @model_validator(mode="after")
    def has_changes(self):
        if len(self.model_fields_set - {"expected_revision"}) != 1:
            raise ValueError("Change one cue control at a time")
        return self


class Regenerate(Revision):
    segment_ids: list[UUID] = Field(min_length=1, max_length=500)


class Approve(Revision):
    render_id: UUID
    acknowledge_quality: bool = False


class VoicePreview(Strict):
    voice: VoiceId = VOICE
