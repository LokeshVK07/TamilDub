from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel
from sqlalchemy import select

from app.core.errors import AppError
from app.models import Project
from app.repositories import require
from app.schemas import JobOut
from app.translation.budget import available_daily, dollars, micros, readiness, today, usage_summary
from app.translation.exports import quality_report, segment_data
from app.translation.linguistics import REGION, STYLE, SWITCH
from app.translation.models import (
    ApiUsage,
    GlossaryTerm,
    TranslationRevision,
    TranslationRun,
    TranslationSegment,
)
from app.translation.schemas import (
    Approval,
    CreateIn,
    EstimateIn,
    GlossaryEdit,
    GlossaryIn,
    Operation,
    OperationConsent,
    Profile,
    SegmentEdit,
)
from app.translation.service import Translations, ensure_idle, ordered_rows, require_run, run_data
from app.translation.source import dependency_state, glossary_snapshot, load_source


class RunOut(BaseModel):
    id: str
    project_id: str
    sequence: int
    source_version: int
    source_fingerprint: str
    revision: int
    approved_revision: int | None
    approved_at: float | None
    profile: Profile
    status: str
    dependency_status: str
    job: JobOut | None
    source_segment_count: int
    cache_hits: int
    run_glossary: list[dict]


class EstimateOut(BaseModel):
    estimate_id: str
    expires_at: float
    settings_fingerprint: str
    pricing_version: str
    planned_requests: int
    max_estimated_requests: int
    estimated_input_tokens: int
    estimated_output_tokens: int
    models: dict[str, str]
    upper_estimated_cost_usd: str | None
    available_budget_usd: str
    blocker: str | None
    can_authorize: bool
    maximum_request_limit: int


class ReadinessOut(BaseModel):
    ready: bool
    source_transcript_version: int | None
    source_blocker: str | None
    provider_blocker: str | None
    key_configured: bool
    available_budget_usd: str


class GlossaryOut(GlossaryIn):
    id: str
    revision: int


class ExportOut(BaseModel):
    kind: str
    id: str
    filename: str
    checksum: str
    revision: int
    historical: bool


class RevisionOut(BaseModel):
    revision: int
    approval: Literal["draft", "approved"]
    created_at: float


def routes_for(settings, database, storage):
    router = APIRouter(tags=["Tamil translation"])
    service = Translations(settings, database, storage)

    @router.get("/translation/settings")
    def capabilities():
        return {
            "enabled": settings.translation_enabled,
            "key_configured": settings.has_openai_key(),
            "provider_blocker": readiness(settings),
            "models": settings.translation_models(),
            "job_budget_usd": dollars(micros(settings.translation_job_budget_usd)),
            "daily_budget_usd": dollars(micros(settings.translation_daily_budget_usd)),
            "styles": list(STYLE),
            "regions": list(REGION),
            "code_switching_policies": list(SWITCH),
            "quality_modes": ["standard", "high", "maximum"],
            "defaults": Profile().model_dump(),
            "external_processing": "Approved English dialogue and supplied glossary information are sent to OpenAI after consent.",
        }

    @router.get("/projects/{project_id}/translation-readiness", response_model=ReadinessOut)
    def project_readiness(project_id: UUID):
        with database.read() as session:
            require(session, Project, str(project_id))
            version, source_blocker = None, None
            try:
                source = load_source(session, storage, str(project_id))
                version = source["transcript_version"]
            except AppError as error:
                source_blocker = error.code
            blocker = readiness(settings)
            available = min(
                micros(settings.translation_job_budget_usd), available_daily(session, settings)
            )
            return {
                "ready": not source_blocker and not blocker and bool(available),
                "source_transcript_version": version,
                "source_blocker": source_blocker,
                "provider_blocker": blocker,
                "key_configured": settings.has_openai_key(),
                "available_budget_usd": dollars(available),
            }

    @router.post("/projects/{project_id}/translation-estimate", response_model=EstimateOut)
    def estimate(project_id: UUID, body: EstimateIn):
        return service.estimate(str(project_id), body)

    @router.post("/projects/{project_id}/translations", status_code=202, response_model=RunOut)
    def start(project_id: UUID, body: CreateIn):
        return service.start(str(project_id), body, body)

    @router.get("/projects/{project_id}/translations", response_model=list[RunOut])
    def history(
        project_id: UUID, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
    ):
        with database.read() as session:
            require(session, Project, str(project_id))
            runs = session.scalars(
                select(TranslationRun)
                .where(TranslationRun.project_id == str(project_id))
                .order_by(TranslationRun.sequence.desc())
                .offset(offset)
                .limit(limit)
            )
            return [run_data(session, storage, run) for run in runs]

    @router.get("/translations/{run_id}", response_model=RunOut)
    def get_run(run_id: UUID):
        with database.read() as session:
            return run_data(session, storage, require_run(session, run_id))

    @router.get("/translations/{run_id}/segments")
    def segments(run_id: UUID):
        with database.read() as session:
            run = require_run(session, run_id)
            rows = ordered_rows(session, run.id)
            return {
                "revision": run.revision,
                "segments": [
                    segment_data(row, run.source["segments"][row.position]) for row in rows
                ],
            }

    @router.get("/translations/{run_id}/quality")
    def quality(run_id: UUID):
        with database.read() as session:
            run = require_run(session, run_id)
            dependency = dependency_state(session, storage, run, verify_source=True)
            return quality_report(
                run,
                ordered_rows(session, run.id),
                usage_summary(session, ApiUsage.run_id == run.id),
                dependency,
                "stale" if dependency != "current" else run.state,
            )

    @router.get("/translations/{run_id}/usage")
    def usage(run_id: UUID):
        with database.read() as session:
            run = require_run(session, run_id)
            return usage_summary(session, ApiUsage.run_id == run.id)

    @router.get("/usage/summary")
    def daily_usage():
        with database.read() as session:
            day = today()
            summary = usage_summary(session, ApiUsage.day == day)
            return {
                **summary,
                "utc_day": day,
                "available_daily_budget_usd": dollars(available_daily(session, settings)),
            }

    @router.patch("/translation-segments/{segment_id}")
    def edit(segment_id: UUID, body: SegmentEdit):
        return service.edit(segment_id, body)

    @router.post("/translations/{run_id}/{operation}/estimate", response_model=EstimateOut)
    def operation_estimate(
        run_id: UUID, operation: Literal["regenerate", "revalidate"], body: Operation
    ):
        with database.read() as session:
            project_id = require_run(session, run_id).project_id
        return service.estimate(project_id, body, operation, run_id)

    def operate(run_id, body, operation):
        with database.read() as session:
            project_id = require_run(session, run_id).project_id
        return service.start(project_id, body, body, operation, run_id)

    @router.post("/translations/{run_id}/regenerate", status_code=202, response_model=RunOut)
    def regenerate(run_id: UUID, body: OperationConsent):
        return operate(run_id, body, "regenerate")

    @router.post("/translations/{run_id}/revalidate", status_code=202, response_model=RunOut)
    def revalidate(run_id: UUID, body: OperationConsent):
        return operate(run_id, body, "revalidate")

    @router.post(
        "/translation-segments/{segment_id}/regenerate", status_code=202, response_model=RunOut
    )
    def regenerate_one(segment_id: UUID, body: OperationConsent):
        with database.read() as session:
            segment = require(session, TranslationSegment, str(segment_id))
            run_id, source_id = segment.run_id, segment.source_id
        if [str(value) for value in body.segment_ids] != [source_id]:
            raise AppError(
                "INVALID_SEGMENT_SELECTION", "The estimate must select this exact cue.", 422
            )
        return operate(run_id, body, "regenerate")

    @router.post("/translations/{run_id}/approve", response_model=RunOut)
    def approve(run_id: UUID, body: Approval):
        return service.approve(run_id, body.expected_revision)

    @router.get("/translations/{run_id}/revisions", response_model=list[RevisionOut])
    def revisions(run_id: UUID):
        with database.read() as session:
            run = require_run(session, run_id)
            rows = session.scalars(
                select(TranslationRevision)
                .where(TranslationRevision.run_id == run.id)
                .order_by(TranslationRevision.revision.desc())
                .limit(200)
            )
            return [
                {
                    "revision": item.revision,
                    "approval": item.approval,
                    "created_at": item.created_at,
                }
                for item in rows
            ]

    @router.get("/translations/{run_id}/artifacts", response_model=list[ExportOut])
    def artifacts(run_id: UUID, revision: int | None = Query(default=None, ge=1)):
        with database.read() as session:
            run = require_run(session, run_id)
            if revision is None and run.state == "partial":
                return []
            version = revision if revision is not None else run.revision
            record = session.scalar(
                select(TranslationRevision).where(
                    TranslationRevision.run_id == run.id, TranslationRevision.revision == version
                )
            )
            current = dependency_state(session, storage, run, verify_source=True) == "current"
            historical = not current or version != run.revision or run.state == "partial"
            if not record:
                return []
            restricted = (
                {"DUBBING_SCRIPT", "APPROVED_TAMIL_JSON"}
                if revision is None and historical
                else set()
            )
            return [
                {"kind": kind, **data, "revision": version, "historical": historical}
                for kind, data in record.exports.items()
                if kind not in restricted
            ]

    @router.get("/projects/{project_id}/glossary", response_model=list[GlossaryOut])
    def get_glossary(project_id: UUID):
        with database.read() as session:
            require(session, Project, str(project_id))
            return glossary_snapshot(session, str(project_id))

    @router.post("/projects/{project_id}/glossary", status_code=201, response_model=GlossaryOut)
    def add_glossary(project_id: UUID, body: GlossaryIn):
        return service.save_term(str(project_id), body)

    @router.patch("/glossary/{term_id}", response_model=GlossaryOut)
    def edit_glossary(term_id: UUID, body: GlossaryEdit):
        with database.read() as session:
            project_id = require(session, GlossaryTerm, str(term_id)).project_id
        return service.save_term(project_id, body, str(term_id))

    @router.delete("/glossary/{term_id}", status_code=204)
    def delete_glossary(term_id: UUID, expected_revision: int = Query(ge=1)):
        with database.write() as session:
            row = require(session, GlossaryTerm, str(term_id))
            ensure_idle(session, row.project_id)
            if row.revision != expected_revision:
                raise AppError(
                    "GLOSSARY_CONFLICT",
                    "Reload the current glossary before deleting this term.",
                    409,
                )
            session.delete(row)
        return Response(status_code=204)

    return router
