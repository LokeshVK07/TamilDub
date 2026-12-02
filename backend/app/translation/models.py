from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, Identity, Modified


class TranslationRun(Modified, Base):
    __tablename__ = "translation_runs"
    __table_args__ = (UniqueConstraint("project_id", "sequence"),)

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int]
    source_version: Mapped[int]
    source_fingerprint: Mapped[str]
    source: Mapped[dict] = mapped_column(JSON)
    glossary_fingerprint: Mapped[str]
    glossary: Mapped[list] = mapped_column(JSON)
    profile: Mapped[dict] = mapped_column(JSON)
    model_config: Mapped[dict] = mapped_column(JSON)
    prompt_version: Mapped[str]
    context: Mapped[dict | None] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=0)
    approved_revision: Mapped[int | None]
    approved_at: Mapped[float | None]
    state: Mapped[str] = mapped_column(default="draft")
    latest_job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))


class TranslationSegment(Modified, Base):
    __tablename__ = "translation_segments"
    __table_args__ = (
        UniqueConstraint("run_id", "source_id"),
        UniqueConstraint("run_id", "position"),
    )

    run_id: Mapped[str] = mapped_column(ForeignKey("translation_runs.id", ondelete="CASCADE"))
    source_id: Mapped[str]
    position: Mapped[int]
    revision: Mapped[int] = mapped_column(default=1)
    draft: Mapped[dict] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON, default=list)
    verified: Mapped[bool] = mapped_column(default=False)
    reviewed: Mapped[bool] = mapped_column(default=False)
    edited: Mapped[bool] = mapped_column(default=False)
    corrections: Mapped[int] = mapped_column(default=0)


class TranslationRevision(Identity, Base):
    __tablename__ = "translation_revisions"
    __table_args__ = (UniqueConstraint("run_id", "revision"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("translation_runs.id", ondelete="CASCADE"))
    revision: Mapped[int]
    approval: Mapped[str]
    snapshot: Mapped[dict] = mapped_column(JSON)
    exports: Mapped[dict] = mapped_column(JSON)


class GlossaryTerm(Modified, Base):
    __tablename__ = "glossary_terms"
    __table_args__ = (UniqueConstraint("project_id", "source_key"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    source_key: Mapped[str]
    english: Mapped[str]
    tamil: Mapped[str]
    pronunciation: Mapped[str]
    notes: Mapped[str]
    locked: Mapped[bool]
    revision: Mapped[int] = mapped_column(default=1)


class TranslationEstimate(Identity, Base):
    __tablename__ = "translation_estimates"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    fingerprint: Mapped[str]
    plan: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[float]
    used: Mapped[bool] = mapped_column(default=False)


class ApiUsage(Identity, Base):
    __tablename__ = "translation_api_usage"
    __table_args__ = (
        Index("ix_translation_usage_day", "day"),
        Index("ix_translation_usage_job", "job_id"),
        CheckConstraint("reserved_micros >= 0 AND charged_micros >= 0"),
    )

    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("translation_runs.id", ondelete="SET NULL")
    )
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    day: Mapped[str]
    stage: Mapped[str]
    model: Mapped[str]
    request_fingerprint: Mapped[str]
    provider_request_id: Mapped[str | None]
    status: Mapped[str]
    reserved_micros: Mapped[int]
    charged_micros: Mapped[int] = mapped_column(default=0)
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]


class TranslationCheckpoint(Identity, Base):
    __tablename__ = "translation_checkpoints"
    __table_args__ = (UniqueConstraint("project_id", "scope", "request_fingerprint"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    scope: Mapped[str]
    request_fingerprint: Mapped[str]
    result: Mapped[dict] = mapped_column(JSON)
