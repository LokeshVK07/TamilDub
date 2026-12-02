"""Coordinate existing jobs and immutable approvals for the automatic workspace."""

from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import JSON, ForeignKey, select
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.dubbing.api import begin_run, create_job
from app.dubbing.audio import placements
from app.dubbing.config import VOICE, VoiceId
from app.dubbing.models import DubbingRender, DubbingRun
from app.dubbing.pipeline import segments_for
from app.dubbing.render import Demucs
from app.dubbing.schemas import CreateDub, Mix
from app.dubbing.source import check_current, record_for
from app.dubbing.voice import Piper, TamilVerifier, select_voice
from app.models import ACTIVE, Base, Job, JobState, Modified, Project, ProjectState
from app.repositories import active_job, latest_job, require
from app.services.projects import job_data
from app.translation.budget import usage_summary
from app.translation.models import ApiUsage, TranslationRun
from app.translation.schemas import Consent, EstimateIn, Profile, Strict
from app.translation.service import Translations
from app.translation.source import ensure_current, fingerprint, load_source
from app.workers.job_queue import Queue


class Workflow(Modified, Base):
    __tablename__ = "automatic_workflows"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True
    )
    config: Mapped[dict] = mapped_column(JSON)
    config_fingerprint: Mapped[str]
    stage: Mapped[str] = mapped_column(default="english")
    state: Mapped[str] = mapped_column(default="running")
    message: Mapped[str] = mapped_column(default="")
    transcription_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    translation_id: Mapped[str | None] = mapped_column(
        ForeignKey("translation_runs.id", ondelete="SET NULL")
    )
    dubbing_id: Mapped[str | None] = mapped_column(
        ForeignKey("dubbing_runs.id", ondelete="SET NULL")
    )
    render_id: Mapped[str | None] = mapped_column(
        ForeignKey("dubbing_renders.id", ondelete="SET NULL")
    )


class Setup(Strict):
    profile: Profile = Profile()
    mix: Mix = Mix()
    voice: VoiceId = VOICE
    allow_automatic_authorization: bool = False


def locate(session, project_id):
    return session.scalar(select(Workflow).where(Workflow.project_id == project_id))


def require_workflow(session, project_id):
    workflow = locate(session, project_id)
    if workflow is None:
        raise AppError("WORKFLOW_NOT_FOUND", "Set up automatic dubbing first.", 404)
    return workflow


def update(workflow, stage, state, message):
    workflow.stage, workflow.state, workflow.message = stage, state, message


def running(workflow, stage, job):
    if job is None:
        return False
    if job.status in ACTIVE:
        update(workflow, stage, "running", "")
        return True
    if job.status != JobState.COMPLETED:
        update(workflow, stage, "failed", job.error_message or "Processing ended. Check the job.")
        return True
    return False


class Automation:
    def __init__(self, settings, database, storage, *, voice=None, verifier=None):
        self.settings, self.database, self.storage = settings, database, storage
        self.voice = voice or Piper(settings)
        self.verifier = verifier or TamilVerifier(settings)
        self.separator = Demucs(settings)
        self.translations = Translations(settings, database, storage)
        self.queue = Queue(database, settings)

    def setup(self, project_id, body, *, restart=False):
        config = body.model_dump(mode="json")
        identity = fingerprint(config)
        with self.database.write() as session:
            project = require(session, Project, project_id)
            if not project.original_filename or project.status == ProjectState.DELETING:
                raise AppError("WORKFLOW_UPLOAD_REQUIRED", "Upload source media first.", 409)
            workflow = locate(session, project_id)
            if workflow and not restart:
                if identity != workflow.config_fingerprint:
                    raise AppError(
                        "WORKFLOW_CONFIG_CONFLICT", "This project already has a workflow.", 409
                    )
                return self.describe(session, workflow)
            job = latest_job(session, project_id, job_type="transcription")
            if restart and active_job(session, project_id):
                raise AppError(
                    "WORKFLOW_ACTIVE_JOB", "Wait for active processing before starting over.", 409
                )
            if not workflow:
                workflow = Workflow(project_id=project_id)
                session.add(workflow)
            workflow.config, workflow.config_fingerprint = config, identity
            workflow.translation_id = workflow.dubbing_id = workflow.render_id = None
            if job is None:
                job = self.queue.enqueue(project_id, transaction=session)
            workflow.transcription_id = job.id
            update(workflow, "english", "running", "")
            session.flush()
            return self.describe(session, workflow)

    def estimate_input(self, session, workflow):
        automatic = workflow.config["allow_automatic_authorization"]
        source = load_source(session, self.storage, workflow.project_id, automatic=automatic)
        return EstimateIn(
            **workflow.config["profile"], source_transcript_version=source["transcript_version"]
        )

    def authorize(self, project_id, consent):
        with self.database.write() as session:
            workflow = require_workflow(session, project_id)
            if workflow.translation_id or workflow.state != "spend_review":
                raise AppError(
                    "WORKFLOW_STAGE_CHANGED",
                    "Reload this workflow before authorising charges.",
                    409,
                )
            body = self.estimate_input(session, workflow)
            run = self.translations.start(
                project_id,
                body,
                consent,
                automatic=workflow.config["allow_automatic_authorization"],
                transaction=session,
            )
            workflow.translation_id = run["id"]
            update(workflow, "translation", "running", "")
            return self.describe(session, workflow)

    def tick(self):
        with self.database.read() as session:
            identifiers = list(
                session.scalars(
                    select(Workflow.id).where(Workflow.state.not_in(("complete", "stale")))
                )
            )
        for identifier in identifiers:
            with self.database.write() as session:
                workflow = session.get(Workflow, identifier)
                if not workflow or workflow.state in {"complete", "stale"}:
                    continue
                try:
                    with session.begin_nested():
                        self.advance(session, workflow)
                except AppError as error:
                    states = {
                        "SOURCE_NOT_APPROVED": "source_review",
                        "SOURCE_NEEDS_REVIEW": "source_review",
                        "TRANSLATION_NEEDS_REVIEW": "tamil_review",
                        "STALE_TRANSLATION": "stale",
                        "DUBBING_SOURCE_STALE": "stale",
                        "DUBBING_SOURCE_NOT_APPROVED": "stale",
                    }
                    update(
                        workflow, workflow.stage, states.get(error.code, "failed"), error.message
                    )

    def advance(self, session, workflow):
        project = require(session, Project, workflow.project_id)
        if project.status == ProjectState.DELETING:
            return
        if workflow.dubbing_id:
            self.advance_dub(session, workflow)
        elif workflow.translation_id:
            self.advance_tamil(session, workflow)
        elif not running(workflow, "english", session.get(Job, workflow.transcription_id)):
            if project.status == ProjectState.NO_SPEECH:
                update(workflow, "english", "failed", "No English speech was detected.")
                return
            self.estimate_input(session, workflow)
            update(
                workflow,
                "translation",
                "spend_review",
                "Review the estimate and authorise Tamil translation.",
            )

    def advance_tamil(self, session, workflow):
        run = require(session, TranslationRun, workflow.translation_id)
        if running(workflow, "translation", session.get(Job, run.latest_job_id)):
            return
        ensure_current(session, self.storage, run)
        automatic = workflow.config["allow_automatic_authorization"]
        if run.state not in {"approved", "auto_authorized"}:
            if not automatic:
                update(
                    workflow,
                    "translation",
                    "tamil_review",
                    "Review and approve the Tamil translation.",
                )
                return
            self.translations.approve(run.id, run.revision, automatic=True, transaction=session)
        mix = workflow.config["mix"]
        voice_id = workflow.config.get("voice", VOICE)
        engine = select_voice(self.voice, voice_id)
        if (
            not self.settings.dubbing_enabled
            or engine is None
            or not engine.ready()
            or self.settings.dubbing_require_asr
            and not self.verifier.ready()
            or mix["background"] == "separated"
            and not self.separator.ready()
        ):
            update(
                workflow,
                "speech",
                "model_required",
                "Prepare the local models selected for this workflow.",
            )
            return
        dubbing = begin_run(
            session,
            self.settings,
            self.storage,
            workflow.project_id,
            CreateDub(
                translation_id=run.id,
                expected_translation_revision=run.revision,
                mix=mix,
                voice=voice_id,
            ),
            automatic=automatic,
        )
        workflow.dubbing_id = dubbing.id
        update(workflow, "speech", "running", "")

    def advance_dub(self, session, workflow):
        run = require(session, DubbingRun, workflow.dubbing_id)
        check_current(session, self.storage, run)
        job = session.get(Job, run.latest_job_id)
        render = (
            session.get(DubbingRender, run.current_render_id) if run.current_render_id else None
        )
        stage = (
            "render"
            if job and job.checkpoint_json.get("operation") in {"render", "revalidate"}
            else "speech"
        )
        if running(workflow, stage, job):
            return
        if render:
            workflow.render_id = render.id
            if render.report["warnings"] and run.approved_render_id != render.id:
                update(
                    workflow,
                    "render",
                    "render_review",
                    "Listen to the final mix and review its warnings.",
                )
                return
            for identifier in render.artifacts.values():
                record_for(self.storage, session, run.project_id, identifier)
            update(workflow, "render", "complete", "The Tamil MP4 and subtitles are ready.")
            return
        if active_job(session, workflow.project_id):
            return
        rows = segments_for(session, run.id)
        if any(
            item.issue for item in placements(run.source, rows, self.settings.dubbing_max_speed)
        ):
            update(
                workflow,
                "speech",
                "speech_review",
                "Resolve missing or overflowing cues in the dubbing studio.",
            )
        elif any(row.verification.get("status") != "matched" and not row.reviewed for row in rows):
            update(
                workflow,
                "speech",
                "speech_review",
                "Listen to the flagged Tamil speech cues and mark them reviewed.",
            )
        else:
            create_job(session, self.settings, run, "render")
            update(workflow, "render", "running", "")

    def describe(self, session, workflow):
        translation = (
            session.get(TranslationRun, workflow.translation_id)
            if workflow.translation_id
            else None
        )
        dub = session.get(DubbingRun, workflow.dubbing_id) if workflow.dubbing_id else None
        job_id = (
            dub.latest_job_id
            if dub
            else translation.latest_job_id
            if translation
            else workflow.transcription_id
        )
        job = session.get(Job, job_id) if job_id else None
        state, message = workflow.state, workflow.message
        render = None
        if dub and workflow.render_id:
            try:
                check_current(session, self.storage, dub)
                render = session.get(DubbingRender, workflow.render_id)
                if render and dub.current_render_id != render.id:
                    raise AppError(
                        "WORKFLOW_RESULT_CHANGED", "This result was superseded in the studio.", 409
                    )
            except AppError as error:
                state, message, render = "stale", error.message, None
        return {
            "id": workflow.id,
            "project_id": workflow.project_id,
            "stage": workflow.stage,
            "state": state,
            "message": message,
            "config": workflow.config,
            "config_fingerprint": workflow.config_fingerprint,
            "transcription_id": workflow.transcription_id,
            "translation_id": workflow.translation_id,
            "dubbing_id": workflow.dubbing_id,
            "render_id": render.id if render else None,
            "source_approval": translation.source["approval_status"] if translation else None,
            "translation_approval": translation.state if translation else None,
            "translation_revision": translation.revision if translation else None,
            "render_approved": bool(render and dub.approved_render_id == render.id),
            "artifacts": render.artifacts if render else {},
            "job": job_data(job) if job else None,
            "usage": usage_summary(session, ApiUsage.run_id == translation.id)
            if translation
            else None,
        }


def routes_for(automation):
    router = APIRouter(tags=["Automatic dubbing"])
    database = automation.database

    @router.get("/projects/{project_id}/workflow")
    def read(project_id: UUID):
        with database.read() as session:
            require(session, Project, str(project_id))
            workflow = locate(session, str(project_id))
            return automation.describe(session, workflow) if workflow else Response(status_code=204)

    @router.post("/projects/{project_id}/workflow", status_code=202)
    def setup(project_id: UUID, body: Setup, restart: bool = False):
        return automation.setup(str(project_id), body, restart=restart)

    @router.post("/projects/{project_id}/workflow/estimate")
    def estimate(project_id: UUID):
        with database.read() as session:
            workflow = require_workflow(session, str(project_id))
            if workflow.state != "spend_review":
                raise AppError(
                    "WORKFLOW_STAGE_CHANGED", "An estimate is unavailable at this stage.", 409
                )
            body = automation.estimate_input(session, workflow)
            automatic = workflow.config["allow_automatic_authorization"]
        return automation.translations.estimate(str(project_id), body, automatic=automatic)

    @router.post("/projects/{project_id}/workflow/authorize", status_code=202)
    def authorize(project_id: UUID, body: Consent):
        return automation.authorize(str(project_id), body)

    return router
