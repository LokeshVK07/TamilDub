from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import AppError
from app.models import Artifact, Project, ProjectState
from app.repositories import artifact, require
from app.translation.models import TranslationRevision, TranslationRun
from app.translation.schemas import DubbingScript
from app.translation.source import ensure_current, fingerprint


def record_for(storage, session, project_id, artifact_id, kind=None, *, verify_hash=True):
    record = session.get(Artifact, artifact_id)
    if (
        not record
        or record.project_id != project_id
        or kind
        and record.type != kind
        or not storage.valid(project_id, record, record.input_fingerprint, verify_hash=verify_hash)
    ):
        raise AppError(
            "DUBBING_ARTIFACT_INVALID", "A required dubbing file is missing or has changed.", 409
        )
    return record


def load_dub_source(session, storage, project_id, translation_id, revision, *, automatic=False):
    project = require(session, Project, project_id)
    translation = session.get(TranslationRun, translation_id)
    if (
        not translation
        or translation.project_id != project_id
        or project.status == ProjectState.DELETING
    ):
        raise AppError(
            "DUBBING_SOURCE_NOT_FOUND",
            "The approved Tamil source was not found for this project.",
            404,
        )
    approval = translation.state
    approved = approval == "approved" and translation.approved_revision == revision
    authorised = automatic and approval == "auto_authorized"
    if not (approved or authorised) or translation.revision != revision:
        raise AppError(
            "DUBBING_SOURCE_NOT_APPROVED", "Use the exact current approved Tamil revision.", 409
        )
    ensure_current(session, storage, translation)
    approved = session.scalar(
        select(TranslationRevision).where(
            TranslationRevision.run_id == translation_id,
            TranslationRevision.revision == revision,
            TranslationRevision.approval == approval,
        )
    )
    script_info = approved.exports.get("DUBBING_SCRIPT") if approved else None
    if not script_info:
        raise AppError("DUBBING_SCRIPT_MISSING", "The approved dubbing script is missing.", 409)
    script_record = record_for(
        storage,
        session,
        project_id,
        script_info["id"],
        f"TRANSLATION_{translation_id}_DUBBING_SCRIPT",
    )
    try:
        path = storage.path(project_id, script_record.relative_path)
        if (
            script_record.checksum != script_info["checksum"]
            or path.stat().st_size > 8 * 1024 * 1024
        ):
            raise ValueError("unexpected artifact")
        data = DubbingScript.model_validate_json(path.read_bytes()).model_dump(mode="json")
    except (OSError, ValueError, ValidationError) as error:
        raise AppError(
            "DUBBING_SCRIPT_INVALID", "The approved dubbing script failed validation.", 409
        ) from error
    if (
        data["approval_status"] != approval
        or data["project_id"] != project_id
        or data["translation_run_id"] != translation_id
        or data["approved_translation_revision"] != revision
        or data["source_transcript_fingerprint"] != translation.source_fingerprint
        or data["source_transcript_version"] != translation.source_version
        or data["glossary_fingerprint"] != translation.glossary_fingerprint
        or data["duration_ms"] != project.duration_ms
    ):
        raise AppError(
            "DUBBING_SCRIPT_INVALID",
            "The dubbing script does not match the current approved source.",
            409,
        )
    video = artifact(session, project_id, "SOURCE_VIDEO")
    audio = artifact(session, project_id, "ORIGINAL_AUDIO")
    if not video or not audio or not project.media_metadata_json:
        raise AppError(
            "DUBBING_MEDIA_MISSING", "Original video or selected audio is unavailable.", 409
        )
    record_for(storage, session, project_id, video.id, "SOURCE_VIDEO", verify_hash=False)
    record_for(storage, session, project_id, audio.id, "ORIGINAL_AUDIO", verify_hash=False)
    return {
        "script": data,
        "script_digest": script_record.checksum,
        "video_id": video.id,
        "video_digest": video.checksum,
        "audio_id": audio.id,
        "audio_digest": audio.checksum,
        "media": project.media_metadata_json,
    }


def check_current(session, storage, run):
    source = load_dub_source(
        session,
        storage,
        run.project_id,
        run.translation_id,
        run.translation_revision,
        automatic=run.source["script"]["approval_status"] == "auto_authorized",
    )
    if (
        fingerprint(source) != run.source_fingerprint
        or fingerprint(run.source) != run.source_fingerprint
    ):
        raise AppError(
            "DUBBING_SOURCE_STALE", "The original media or approved script changed.", 409
        )
