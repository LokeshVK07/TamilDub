from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.core.errors import AppError
from app.dubbing.audio import placements
from app.dubbing.config import MODEL_REPO, VOICE
from app.dubbing.models import DubbingRender, DubbingRun, SpeechSegment
from app.dubbing.pipeline import segments_for
from app.dubbing.render import Demucs
from app.dubbing.schemas import (
    Approve,
    CreateDub,
    CueEdit,
    Mix,
    MixEdit,
    Regenerate,
    Revision,
    VoicePreview,
)
from app.dubbing.source import check_current, load_dub_source, record_for
from app.dubbing.voice import Piper, TamilVerifier, select_voice, voice_options
from app.models import Job, Project, now
from app.repositories import active_job, require
from app.schemas import JobOut
from app.services.projects import job_data
from app.translation.models import TranslationRun
from app.translation.source import fingerprint


class RunOut(BaseModel):
    id: str
    project_id: str
    translation_id: str
    translation_revision: int
    revision: int
    status: str
    voice: str
    speaker_voices: dict[str, str]
    mix: Mix
    latest_job: JobOut | None
    current_render_id: str | None
    approved_render_id: str | None


def ensure_idle(session, project_id):
    if active_job(session, project_id):
        raise AppError("DUBBING_PROJECT_BUSY", "Wait for or cancel the active project job.", 409)


def check_revision(expected, actual):
    if actual != expected:
        raise AppError("DUBBING_REVISION_CONFLICT", "This item changed. Reload and try again.", 409)


def create_job(session, settings, run, operation, ids=None, force=False):
    job = Job(
        project_id=run.project_id,
        job_type="dubbing",
        max_retries=settings.dubbing_max_job_retries,
        checkpoint_json={
            "run_id": run.id,
            "operation": operation,
            "revision": run.revision,
            "segment_ids": ids or [],
            "force": force,
        },
    )
    session.add(job)
    session.flush()
    run.latest_job_id = job.id
    return job


def invalidate(run):
    run.revision += 1
    run.current_render_id = run.approved_render_id = None


def begin_run(session, settings, storage, project_id, body, *, automatic=False):
    ensure_idle(session, project_id)
    source = load_dub_source(
        session,
        storage,
        project_id,
        str(body.translation_id),
        body.expected_translation_revision,
        automatic=automatic,
    )
    if source["script"]["duration_ms"] > 900_000:
        raise AppError("DUBBING_DURATION_LIMIT", "Dubbing supports videos up to 15 minutes.", 422)
    assigned = {cue["speaker_id"] for cue in source["script"]["segments"]}
    if body.speaker_voices.keys() - assigned:
        raise AppError(
            "DUBBING_SPEAKER_INVALID", "Assign voices to speakers in the approved script.", 422
        )
    run = DubbingRun(
        project_id=project_id,
        translation_id=str(body.translation_id),
        translation_revision=body.expected_translation_revision,
        source=source,
        source_fingerprint=fingerprint(source),
        mix=body.mix.model_dump(),
        voice=body.voice,
        speaker_voices=body.speaker_voices,
    )
    session.add(run)
    session.flush()
    session.add_all(
        SpeechSegment(run_id=run.id, position=position)
        for position in range(len(source["script"]["segments"]))
    )
    session.flush()
    create_job(session, settings, run, "synthesize")
    return run


def routes_for(settings, database, storage, *, synthesizer=None, verifier=None, separator=None):
    router = APIRouter(tags=["Tamil dubbing"])
    voice = synthesizer if synthesizer is not None else Piper(settings)
    tamil = verifier if verifier is not None else TamilVerifier(settings)
    demucs = separator if separator is not None else Demucs(settings)

    def support(*, synthesis=False, background=None, identifiers=(VOICE,)):
        if not settings.dubbing_enabled:
            raise AppError("DUBBING_DISABLED", "Dubbing is disabled.", 409)
        if synthesis and any(
            (engine := select_voice(voice, identifier)) is None or not engine.ready()
            for identifier in identifiers
        ):
            raise AppError("TAMIL_TTS_NOT_PREPARED", "Prepare the local Piper Tamil voice.", 409)
        if synthesis and settings.dubbing_require_asr and not tamil.ready():
            raise AppError(
                "TAMIL_ASR_NOT_PREPARED",
                "Prepare multilingual Whisper for Tamil verification.",
                409,
            )
        if background == "separated" and not demucs.ready():
            raise AppError(
                "DUBBING_SEPARATOR_NOT_PREPARED",
                "Prepare Demucs or explicitly select another background mode.",
                409,
            )

    def run_data(session, run):
        job = session.get(Job, run.latest_job_id) if run.latest_job_id else None
        try:
            check_current(session, storage, run)
        except AppError:
            state = "stale"
        else:
            state = (
                "approved"
                if run.approved_render_id
                else "rendered"
                if run.current_render_id
                else "speech_ready"
                if all(cue.artifact_id for cue in segments_for(session, run.id))
                else "draft"
            )
        return {
            "id": run.id,
            "project_id": run.project_id,
            "translation_id": run.translation_id,
            "translation_revision": run.translation_revision,
            "revision": run.revision,
            "status": state,
            "mix": run.mix,
            "voice": run.voice,
            "speaker_voices": run.speaker_voices,
            "latest_job": job_data(job) if job else None,
            "current_render_id": run.current_render_id if state != "stale" else None,
            "approved_render_id": run.approved_render_id if state != "stale" else None,
        }

    @router.get("/dubbing/models")
    def models():
        return {
            "enabled": settings.dubbing_enabled,
            "tts_ready": bool(voice_options(voice)),
            "tts_provider": "piper",
            "tts_model": MODEL_REPO,
            "tamil_asr_ready": tamil.ready(),
            "tamil_asr_model": settings.dubbing_asr_model,
            "separation_ready": demucs.ready(),
            "separation_model": "htdemucs",
            "voices": voice_options(voice),
        }

    @router.post("/dubbing/models/prepare")
    def models_prepare():
        # Downloads are a local maintenance action, outside the web worker and its process credentials.
        return {
            **models(),
            "preparation_required": not voice.ready(),
            "guide": "docs/STEP_3_SETUP.md",
            "command": "scripts/prepare-dubbing.ps1",
        }

    @router.get("/dubbing/voices")
    def voices():
        return voice_options(voice)

    @router.post("/dubbing/voices/preview", response_class=FileResponse)
    def voice_preview(body: VoicePreview):
        support(synthesis=True, identifiers=(body.voice,))
        selected = select_voice(voice, body.voice)
        path = getattr(
            selected, "model", settings.model_cache_dir / "piper" / "voice.onnx"
        ).parent / ("preview.wav" if body.voice == VOICE else f"preview-{body.voice}.wav")
        if not path.is_file():
            raise AppError(
                "DUBBING_PREVIEW_NOT_PREPARED",
                "Run the local model preparation script to generate a voice preview.",
                409,
            )
        return FileResponse(path, media_type="audio/wav")

    @router.get("/projects/{project_id}/dubbing-readiness")
    def readiness(project_id: UUID):
        identifier = str(project_id)
        with database.read() as session:
            require(session, Project, identifier)
            candidates = []
            translations = session.scalars(
                select(TranslationRun)
                .where(
                    TranslationRun.project_id == identifier,
                    TranslationRun.approved_revision.is_not(None),
                )
                .order_by(TranslationRun.sequence.desc())
                .limit(30)
            )
            for translation in translations:
                try:
                    source = load_dub_source(
                        session, storage, identifier, translation.id, translation.approved_revision
                    )
                except AppError:
                    continue
                candidates.append(
                    {
                        "id": translation.id,
                        "sequence": translation.sequence,
                        "revision": translation.approved_revision,
                        "speakers": sorted(
                            {
                                cue["speaker_id"]
                                for cue in source["script"]["segments"]
                                if cue["speaker_id"]
                            }
                        ),
                    }
                )
            return {
                **models(),
                "translations": candidates,
                "busy": bool(active_job(session, identifier)),
            }

    @router.post("/projects/{project_id}/dubbing-runs", status_code=202, response_model=RunOut)
    def create(project_id: UUID, body: CreateDub):
        support(
            synthesis=True,
            background=body.mix.background,
            identifiers={body.voice, *body.speaker_voices.values()},
        )
        with database.write() as session:
            run = begin_run(session, settings, storage, str(project_id), body)
            return run_data(session, run)

    @router.get("/projects/{project_id}/dubbing-runs", response_model=list[RunOut])
    def history(project_id: UUID):
        with database.read() as session:
            require(session, Project, str(project_id))
            runs = session.scalars(
                select(DubbingRun)
                .where(DubbingRun.project_id == str(project_id))
                .order_by(DubbingRun.created_at.desc())
                .limit(100)
            )
            return [run_data(session, run) for run in runs]

    @router.get("/dubbing-runs/{run_id}", response_model=RunOut)
    def get_run(run_id: UUID):
        with database.read() as session:
            return run_data(session, require(session, DubbingRun, str(run_id)))

    @router.get("/dubbing-runs/{run_id}/segments")
    def get_segments(run_id: UUID):
        with database.read() as session:
            run = require(session, DubbingRun, str(run_id))
            rows = segments_for(session, run.id)
            plan = placements(run.source, rows, settings.dubbing_max_speed)
            return [
                {
                    "id": row.id,
                    "revision": row.revision,
                    "position": row.position,
                    "cue": run.source["script"]["segments"][row.position],
                    "artifact_id": row.artifact_id,
                    "reviewed": row.reviewed,
                    "verification": row.verification,
                    "speech_rate": row.speech_rate,
                    "voice_override": row.voice_override,
                    "start_override_ms": row.start_override_ms,
                    "placement": item.as_dict(),
                }
                for row, item in zip(rows, plan, strict=True)
            ]

    @router.patch("/speech-segments/{segment_id}", response_model=RunOut)
    def edit_cue(segment_id: UUID, body: CueEdit):
        with database.write() as session:
            row = require(session, SpeechSegment, str(segment_id))
            run = require(session, DubbingRun, row.run_id)
            check_current(session, storage, run)
            ensure_idle(session, run.project_id)
            check_revision(body.expected_revision, row.revision)
            if "voice_override" in body.model_fields_set:
                if body.voice_override == row.voice_override:
                    return run_data(session, run)
                cue = run.source["script"]["segments"][row.position]
                voice_id = body.voice_override or run.speaker_voices.get(
                    cue["speaker_id"], run.voice
                )
                support(synthesis=True, identifiers=(voice_id,))
                row.voice_override = body.voice_override
                row.artifact_id = row.measured_duration_ms = None
                row.verification = {}
                row.reviewed = False
                invalidate(run)
                create_job(session, settings, run, "synthesize", [row.id])
            elif "speech_rate" in body.model_fields_set:
                if body.speech_rate is None:
                    raise AppError("DUBBING_RATE_INVALID", "Choose a nonempty synthesis rate.", 422)
                if body.speech_rate == row.speech_rate:
                    return run_data(session, run)
                row.speech_rate = body.speech_rate
                row.artifact_id = row.measured_duration_ms = None
                row.verification = {}
                row.reviewed = False
                invalidate(run)
            elif "start_override_ms" in body.model_fields_set:
                if body.start_override_ms == row.start_override_ms:
                    return run_data(session, run)
                if (
                    body.start_override_ms is not None
                    and body.start_override_ms
                    >= run.source["script"]["segments"][row.position]["end_ms"]
                ):
                    raise AppError(
                        "DUBBING_START_INVALID",
                        "The cue start must precede the approved cue end.",
                        422,
                    )
                row.start_override_ms = body.start_override_ms
                row.reviewed = False
                invalidate(run)
            else:
                if row.artifact_id is None or body.reviewed is None:
                    raise AppError(
                        "DUBBING_REVIEW_NOT_AVAILABLE",
                        "Generate speech before reviewing this cue.",
                        409,
                    )
                if not body.reviewed:
                    run.approved_render_id = None
                row.reviewed = body.reviewed
            row.revision += 1
            return run_data(session, run)

    def regenerate_selected(session, run, ids):
        support(synthesis=True, identifiers={run.voice, *run.speaker_voices.values()})
        check_current(session, storage, run)
        ensure_idle(session, run.project_id)
        selected = [row for row in segments_for(session, run.id) if row.id in ids]
        if len(ids) != len(set(ids)) or len(ids) != len(selected):
            raise AppError("DUBBING_SELECTION_INVALID", "Select unique cues from this run.", 422)
        for row in selected:
            row.revision += 1
            row.artifact_id = row.measured_duration_ms = None
            row.verification = {}
            row.reviewed = False
        invalidate(run)
        create_job(session, settings, run, "synthesize", ids, force=True)
        return run_data(session, run)

    @router.post("/speech-segments/{segment_id}/regenerate", status_code=202, response_model=RunOut)
    def regenerate_cue(segment_id: UUID, body: Revision):
        with database.write() as session:
            row = require(session, SpeechSegment, str(segment_id))
            check_revision(body.expected_revision, row.revision)
            return regenerate_selected(session, require(session, DubbingRun, row.run_id), [row.id])

    @router.post("/dubbing-runs/{run_id}/regenerate", status_code=202, response_model=RunOut)
    def regenerate_run(run_id: UUID, body: Regenerate):
        with database.write() as session:
            run = require(session, DubbingRun, str(run_id))
            check_revision(body.expected_revision, run.revision)
            return regenerate_selected(session, run, [str(value) for value in body.segment_ids])

    @router.patch("/dubbing-runs/{run_id}/mix-settings", response_model=RunOut)
    def change_mix(run_id: UUID, body: MixEdit):
        support(background=body.mix.background)
        with database.write() as session:
            run = require(session, DubbingRun, str(run_id))
            check_current(session, storage, run)
            ensure_idle(session, run.project_id)
            check_revision(body.expected_revision, run.revision)
            if run.mix != body.mix.model_dump():
                run.mix = body.mix.model_dump()
                invalidate(run)
            return run_data(session, run)

    @router.post("/dubbing-runs/{run_id}/render", status_code=202, response_model=RunOut)
    def render(run_id: UUID, body: Revision):
        with database.write() as session:
            run = require(session, DubbingRun, str(run_id))
            support(background=run.mix["background"])
            check_current(session, storage, run)
            ensure_idle(session, run.project_id)
            check_revision(body.expected_revision, run.revision)
            if any(
                item.issue
                for item in placements(
                    run.source, segments_for(session, run.id), settings.dubbing_max_speed
                )
            ):
                raise AppError(
                    "DUBBING_TIMING_REVIEW",
                    "Resolve missing speech and timing issues before rendering.",
                    409,
                )
            create_job(session, settings, run, "render")
            return run_data(session, run)

    @router.post("/dubbing-runs/{run_id}/revalidate", status_code=202, response_model=RunOut)
    def revalidate(run_id: UUID, body: Revision):
        with database.write() as session:
            run = require(session, DubbingRun, str(run_id))
            check_current(session, storage, run)
            ensure_idle(session, run.project_id)
            check_revision(body.expected_revision, run.revision)
            if not run.current_render_id:
                raise AppError(
                    "DUBBING_RENDER_REQUIRED",
                    "Render the current revision before revalidating.",
                    409,
                )
            create_job(session, settings, run, "revalidate")
            return run_data(session, run)

    @router.post("/dubbing-runs/{run_id}/approve", response_model=RunOut)
    def approve(run_id: UUID, body: Approve):
        with database.write() as session:
            run = require(session, DubbingRun, str(run_id))
            check_current(session, storage, run)
            ensure_idle(session, run.project_id)
            check_revision(body.expected_revision, run.revision)
            if str(body.render_id) != run.current_render_id:
                raise AppError(
                    "DUBBING_RENDER_STALE", "Only the current render can be approved.", 409
                )
            current = require(session, DubbingRender, run.current_render_id)
            if current.run_revision != run.revision:
                raise AppError(
                    "DUBBING_RENDER_STALE", "Render the current settings before approving.", 409
                )
            if any(
                row.verification.get("status") != "matched" and not row.reviewed
                for row in segments_for(session, run.id)
            ):
                raise AppError(
                    "DUBBING_CUES_NEED_REVIEW",
                    "Listen to and review cues flagged by Tamil verification.",
                    409,
                )
            if current.report["warnings"] and not body.acknowledge_quality:
                raise AppError(
                    "DUBBING_QUALITY_REVIEW",
                    "Review and acknowledge the render warnings before approval.",
                    409,
                )
            for identifier in current.artifacts.values():
                record_for(storage, session, run.project_id, identifier)
            current.approved_at = current.approved_at or now()
            run.approved_render_id = current.id
            return run_data(session, run)

    @router.get("/dubbing-runs/{run_id}/renders")
    def renders(run_id: UUID):
        with database.read() as session:
            run = require(session, DubbingRun, str(run_id))
            current = run_data(session, run)["current_render_id"]
            items = session.scalars(
                select(DubbingRender)
                .where(DubbingRender.run_id == run.id)
                .order_by(DubbingRender.sequence.desc())
                .limit(50)
            )
            return [
                {
                    "id": item.id,
                    "sequence": item.sequence,
                    "revision": item.run_revision,
                    "mix": item.mix,
                    "approved_at": item.approved_at,
                    "historical": item.id != current,
                    "artifacts": item.artifacts,
                    "report": item.report,
                }
                for item in items
            ]

    @router.get("/dubbing-runs/{run_id}/artifacts")
    def artifacts(run_id: UUID):
        with database.read() as session:
            run = require(session, DubbingRun, str(run_id))
            state = run_data(session, run)
            render_id = state["current_render_id"]
            item = session.get(DubbingRender, render_id) if render_id else None
            return item.artifacts if item else {}

    @router.get("/dubbing-runs/{run_id}/quality")
    def quality(run_id: UUID):
        with database.read() as session:
            run = require(session, DubbingRun, str(run_id))
            state = run_data(session, run)
            item = (
                session.get(DubbingRender, state["current_render_id"])
                if state["current_render_id"]
                else None
            )
            rows = segments_for(session, run.id)
            return {
                "status": state["status"],
                "verification": [row.verification for row in rows],
                "render": item.report if item else None,
            }

    @router.get("/dubbing-runs/{run_id}/timeline")
    def timeline(run_id: UUID):
        with database.read() as session:
            run = require(session, DubbingRun, str(run_id))
            state = run_data(session, run)
            item = (
                session.get(DubbingRender, state["current_render_id"])
                if state["current_render_id"]
                else None
            )
            return {
                "actual": bool(item),
                "cues": item.report["timeline"]
                if item
                else [
                    row.as_dict()
                    for row in placements(
                        run.source, segments_for(session, run.id), settings.dubbing_max_speed
                    )
                ],
            }

    def serve_file(session, project_id, identifier, file_type):
        project = require(session, Project, project_id)
        if project.status.value == "deleting":
            raise AppError("PROJECT_NOT_FOUND", "Project is being deleted.", 404)
        record = record_for(storage, session, project_id, identifier, verify_hash=False)
        if record.media_type != file_type:
            raise AppError("DUBBING_ARTIFACT_INVALID", "Unexpected media type.", 409)
        path = storage.path(project_id, record.relative_path)
        return FileResponse(path, media_type=file_type, headers={"Cache-Control": "no-store"})

    @router.get("/renders/{render_id}/video", response_class=FileResponse)
    def stream_video(render_id: UUID):
        with database.read() as session:
            render = require(session, DubbingRender, str(render_id))
            run = require(session, DubbingRun, render.run_id)
            return serve_file(session, run.project_id, render.artifacts["VIDEO"], "video/mp4")

    @router.get("/renders/{render_id}/captions", response_class=FileResponse)
    def stream_captions(render_id: UUID):
        with database.read() as session:
            render = require(session, DubbingRender, str(render_id))
            run = require(session, DubbingRun, render.run_id)
            return serve_file(session, run.project_id, render.artifacts["VTT"], "text/vtt")

    @router.get("/speech-segments/{segment_id}/audio", response_class=FileResponse)
    def stream_cue(segment_id: UUID):
        with database.read() as session:
            cue = require(session, SpeechSegment, str(segment_id))
            run = require(session, DubbingRun, cue.run_id)
            return serve_file(session, run.project_id, cue.artifact_id, "audio/wav")

    return router
