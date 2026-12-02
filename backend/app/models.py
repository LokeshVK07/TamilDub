from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def uid():
    return str(uuid4())


def now():
    return datetime.now(UTC).timestamp()


class ProjectState(StrEnum):
    CREATED = "created"
    UPLOADING = "uploading"
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    TRANSCRIPT_READY = "transcript_ready"
    TRANSCRIPT_APPROVED = "transcript_approved"
    NO_SPEECH = "no_speech"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DELETING = "deleting"


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ReviewState(StrEnum):
    PENDING = "pending"
    REVIEWED = "reviewed"
    APPROVED = "approved"


ACTIVE = (JobState.QUEUED, JobState.RUNNING)


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    created_at: Mapped[float] = mapped_column(default=now)


class Modified(Identity):
    updated_at: Mapped[float] = mapped_column(default=now, onupdate=now)


class Project(Modified, Base):
    __tablename__ = "projects"

    name: Mapped[str]
    status: Mapped[ProjectState] = mapped_column(default=ProjectState.CREATED, index=True)
    source_language: Mapped[str] = mapped_column(default="en")
    target_language: Mapped[str] = mapped_column(default="ta")
    original_filename: Mapped[str | None]
    duration_ms: Mapped[int | None]
    file_size_bytes: Mapped[int | None]
    width: Mapped[int | None]
    height: Mapped[int | None]
    video_codec: Mapped[str | None]
    audio_codec: Mapped[str | None]
    container_format: Mapped[str | None]
    selected_audio_stream: Mapped[int | None]
    media_metadata_json: Mapped[dict | None] = mapped_column(JSON)
    transcript_version: Mapped[int] = mapped_column(default=0)
    approved_transcript_version: Mapped[int | None]
    upload_token: Mapped[str | None]
    upload_expires_at: Mapped[float | None]
    preview_warning: Mapped[str | None]


class Job(Modified, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("progress >= 0 AND progress <= 100"),
        Index(
            "uq_jobs_active_project",
            "project_id",
            unique=True,
            sqlite_where=text("status IN ('QUEUED','RUNNING')"),
        ),
        Index("ix_jobs_scheduling", "status", "available_at", "created_at"),
    )

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    job_type: Mapped[str] = mapped_column(default="transcription")
    stage: Mapped[str] = mapped_column(default="queued")
    status: Mapped[JobState] = mapped_column(default=JobState.QUEUED)
    progress: Mapped[int] = mapped_column(default=0)
    attempt_count: Mapped[int] = mapped_column(default=0)
    max_retries: Mapped[int]
    checkpoint_json: Mapped[dict] = mapped_column(JSON, default=dict)
    worker_id: Mapped[str | None]
    claim_token: Mapped[str | None]
    heartbeat_at: Mapped[float | None]
    lease_expires_at: Mapped[float | None]
    available_at: Mapped[float] = mapped_column(default=now)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    retryable: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[float | None]
    completed_at: Mapped[float | None]


class Segment(Modified, Base):
    __tablename__ = "segments"
    __table_args__ = (
        UniqueConstraint("project_id", "segment_index"),
        CheckConstraint(
            "segment_index >= 0 AND start_ms >= 0 AND end_ms > start_ms AND revision > 0"
        ),
    )

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    segment_index: Mapped[int]
    start_ms: Mapped[int]
    end_ms: Mapped[int]
    original_text: Mapped[str]
    source_text: Mapped[str]
    speaker_id: Mapped[str | None]
    avg_logprob: Mapped[float | None]
    no_speech_prob: Mapped[float | None]
    compression_ratio: Mapped[float | None]
    words_json: Mapped[list] = mapped_column(JSON, default=list)
    raw_indices: Mapped[list] = mapped_column(JSON, default=list)
    quality_flags: Mapped[list] = mapped_column(JSON, default=list)
    review_status: Mapped[ReviewState] = mapped_column(default=ReviewState.PENDING)
    revision: Mapped[int] = mapped_column(default=1)


class Artifact(Identity, Base):
    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("project_id", "type", "version"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    type: Mapped[str]
    relative_path: Mapped[str]
    media_type: Mapped[str]
    size_bytes: Mapped[int]
    checksum: Mapped[str]
    version: Mapped[int]
    input_fingerprint: Mapped[str]


class Worker(Base):
    __tablename__ = "workers"

    id: Mapped[str] = mapped_column(primary_key=True)
    heartbeat_at: Mapped[float]
