from sqlalchemy import JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, Identity, Modified


class DubbingRun(Modified, Base):
    __tablename__ = "dubbing_runs"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    translation_id: Mapped[str] = mapped_column(
        ForeignKey("translation_runs.id", ondelete="CASCADE"), index=True
    )
    translation_revision: Mapped[int]
    source: Mapped[dict] = mapped_column(JSON)
    source_fingerprint: Mapped[str]
    mix: Mapped[dict] = mapped_column(JSON)
    voice: Mapped[str]
    speaker_voices: Mapped[dict] = mapped_column(JSON, server_default="{}")
    revision: Mapped[int] = mapped_column(default=1)
    latest_job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    approved_render_id: Mapped[str | None]
    current_render_id: Mapped[str | None]


class SpeechSegment(Modified, Base):
    __tablename__ = "dubbing_segments"
    __table_args__ = (UniqueConstraint("run_id", "position"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("dubbing_runs.id", ondelete="CASCADE"))
    position: Mapped[int]
    revision: Mapped[int] = mapped_column(default=1)
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="SET NULL"))
    measured_duration_ms: Mapped[int | None]
    start_override_ms: Mapped[int | None]
    speech_rate: Mapped[float] = mapped_column(default=1)
    voice_override: Mapped[str | None]
    reviewed: Mapped[bool] = mapped_column(default=False)
    verification: Mapped[dict] = mapped_column(JSON, default=dict)


class DubbingRender(Identity, Base):
    __tablename__ = "dubbing_renders"
    __table_args__ = (UniqueConstraint("run_id", "sequence"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("dubbing_runs.id", ondelete="CASCADE"))
    sequence: Mapped[int]
    run_revision: Mapped[int]
    mix: Mapped[dict] = mapped_column(JSON)
    report: Mapped[dict] = mapped_column(JSON)
    artifacts: Mapped[dict] = mapped_column(JSON)
    approved_at: Mapped[float | None]
