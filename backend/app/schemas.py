from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models import JobState, ProjectState

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
DialogueText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(StrictRequest):
    name: ProjectName
    source_language: Literal["en"] = "en"
    target_language: Literal["ta"] = "ta"


class SegmentChange(StrictRequest):
    revision: Annotated[int, Field(ge=1)]
    source_text: DialogueText | None = None
    reviewed: bool | None = None
    speaker_id: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, min_length=1, max_length=48, pattern=r"^[^\x00-\x1f\x7f]+$"
            ),
        ]
        | None
    ) = None

    @field_validator("source_text")
    @classmethod
    def reject_controls(cls, value):
        if value is not None and any(ord(c) < 32 and c not in "\n\r\t" for c in value):
            raise ValueError("Dialogue contains unsupported control characters")
        return value

    @model_validator(mode="after")
    def one_operation(self):
        if (
            sum(
                (
                    self.source_text is not None,
                    self.reviewed is not None,
                    "speaker_id" in self.model_fields_set,
                )
            )
            != 1
        ):
            raise ValueError("Provide one dialogue, review, or speaker change")
        return self


class Approve(StrictRequest):
    transcript_version: Annotated[int, Field(ge=1)]


class JobError(BaseModel):
    code: str
    message: str


class JobOut(BaseModel):
    job_id: str
    project_id: str
    status: JobState
    stage: str
    progress: int
    attempt_count: int
    max_retries: int
    cancel_requested: bool
    can_retry: bool
    message: str
    error: JobError | None


class ProjectOut(BaseModel):
    id: str
    name: str
    status: ProjectState
    source_language: str
    target_language: str
    original_filename: str | None
    duration_ms: int | None
    file_size_bytes: int | None
    width: int | None
    height: int | None
    video_codec: str | None
    audio_codec: str | None
    container_format: str | None
    selected_audio_stream: int | None
    transcript_version: int
    approved_transcript_version: int | None
    created_at: datetime
    updated_at: datetime
    preview_warning: str | None


class ProjectDetail(ProjectOut):
    latest_job: JobOut | None
    media_metadata: dict | None


class ProjectPage(BaseModel):
    items: list[ProjectOut]
    total: int


class WordOut(BaseModel):
    start_ms: int
    end_ms: int
    text: str
    probability: float | None


class SegmentOut(BaseModel):
    id: str
    segment_index: int
    revision: int
    start_ms: int
    end_ms: int
    original_text: str
    source_text: str
    speaker_id: str | None
    review_status: Literal["pending", "reviewed", "approved"]
    quality_flags: list[str]
    source_text_fingerprint: str
    words: list[WordOut]
    word_timing_origin: Literal["asr"]
    raw_segment_indices: list[int]
    diagnostics: dict[str, float | None]


class TranscriptOut(BaseModel):
    project_id: str
    transcript_version: int
    approved_transcript_version: int | None
    status: ProjectState
    segments: list[SegmentOut]


class ArtifactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    type: str
    version: int
    size_bytes: int
    checksum: str
    media_type: str


class RuntimeOut(BaseModel):
    status: Literal["ready", "degraded"]
    version: str
    database: bool
    storage: bool
    ffmpeg: bool
    ffprobe: bool
    worker: bool
    model_prepared: bool
    model: str
    device: str
    compute_type: str
    max_upload_size_mb: int
    max_video_duration_seconds: int
    allowed_video_extensions: tuple[str, ...]
