import hashlib
import json
import unicodedata

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import AppError
from app.models import Project, ProjectState, ReviewState
from app.repositories import artifact, require, segments
from app.services.transcript import fingerprint as text_fingerprint
from app.translation.models import GlossaryTerm
from app.translation.schemas import ApprovedSource

PROMPT_VERSION = "tamil-localisation-v1"


def fingerprint(value):
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def term_key(english):
    return " ".join(unicodedata.normalize("NFKC", english).casefold().split())


def glossary_rows(session, project_id):
    return list(
        session.scalars(
            select(GlossaryTerm)
            .where(GlossaryTerm.project_id == project_id)
            .order_by(GlossaryTerm.source_key)
        )
    )


def glossary_data(row):
    return {
        key: getattr(row, key)
        for key in ("id", "english", "tamil", "pronunciation", "notes", "locked", "revision")
    }


def glossary_snapshot(session, project_id):
    return [glossary_data(row) for row in glossary_rows(session, project_id)]


def load_source(session, storage, project_id, version=None, *, automatic=False):
    project = require(session, Project, project_id)
    approved = project.approved_transcript_version
    kind, approval = "REVIEWED_TRANSCRIPT", "approved"
    if (
        automatic
        and not approved
        and project.status in {ProjectState.TRANSCRIPT_READY, ProjectState.NEEDS_REVIEW}
    ):
        rows = segments(session, project_id)
        if any(row.quality_flags and row.review_status == ReviewState.PENDING for row in rows):
            raise AppError("SOURCE_NEEDS_REVIEW", "Review the flagged English cues first.", 409)
        kind, approval = "CURRENT_TRANSCRIPT", "auto_authorized"
        approved = project.transcript_version
    if not approved or project.status == ProjectState.DELETING:
        raise AppError(
            "SOURCE_NOT_APPROVED", "Approve the English transcript before translating.", 409
        )
    if version is not None and version != approved:
        raise AppError(
            "SOURCE_VERSION_STALE", "Choose the current approved English transcript.", 409
        )
    record = artifact(session, project_id, kind, approved)
    if not record or not storage.valid(
        project_id, record, record.input_fingerprint, verify_hash=True
    ):
        raise AppError(
            "INVALID_SOURCE_SNAPSHOT", "The approved transcript could not be verified.", 409
        )
    try:
        path = storage.path(project_id, record.relative_path)
        if path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Source exceeds the snapshot limit")
        content = json.loads(path.read_bytes())
        if approval == "auto_authorized":
            if content["approval_status"] != "unapproved":
                raise ValueError("Unexpected automatic source status")
            content["approval_status"] = approval
        source = ApprovedSource.model_validate(content)
        if (
            str(source.project_id) != project_id
            or source.transcript_version != approved
            or source.duration_ms != project.duration_ms
        ):
            raise ValueError("Mismatched source identity")
        prev_start = -1
        ids = set()
        for index, cue in enumerate(source.segments):
            if (
                cue.segment_index != index
                or cue.id in ids
                or cue.start_ms < prev_start
                or not cue.start_ms < cue.end_ms <= source.duration_ms
                or cue.source_text_fingerprint != text_fingerprint(cue.source_text)
            ):
                raise ValueError("Invalid source cue")
            ids.add(cue.id)
            prev_start = cue.start_ms
    except (OSError, KeyError, TypeError, ValueError, ValidationError) as exc:
        raise AppError(
            "INVALID_SOURCE_SNAPSHOT", "The approved transcript failed integrity checks.", 409
        ) from exc
    return source.model_dump(mode="json")


def dependency_state(session, storage, run, verify_source=False):
    project = require(session, Project, run.project_id)
    automatic = run.source.get("approval_status") == "auto_authorized"
    version = project.transcript_version if automatic else project.approved_transcript_version
    if version != run.source_version or project.duration_ms != run.source["duration_ms"]:
        return "source_changed"
    if verify_source:
        try:
            snapshot = load_source(
                session, storage, run.project_id, run.source_version, automatic=automatic
            )
        except AppError:
            return "source_changed"
        if (
            fingerprint(snapshot) != run.source_fingerprint
            or fingerprint(run.source) != run.source_fingerprint
        ):
            return "source_changed"
    if (
        fingerprint(glossary_snapshot(session, run.project_id)) != run.glossary_fingerprint
        or verify_source
        and fingerprint(run.glossary) != run.glossary_fingerprint
    ):
        return "glossary_changed"
    return "current"


def ensure_current(session, storage, run):
    if dependency_state(session, storage, run, verify_source=True) != "current":
        raise AppError(
            "STALE_TRANSLATION",
            "The English source or glossary changed. Start a new translation with the current approved source.",
            409,
        )
