from sqlalchemy import select

from app.core.errors import AppError
from app.models import ACTIVE, Artifact, Job, Project, Segment


def require(session, model, identifier):
    item = session.get(model, identifier)
    if item is None:
        name = model.__name__
        raise AppError(f"{name.upper()}_NOT_FOUND", f"{name} not found.", 404)
    return item


def latest_job(session, project_id, job_type=None):
    query = select(Job).where(Job.project_id == project_id)
    if job_type:
        query = query.where(Job.job_type == job_type)
    return session.scalar(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(1))


def active_job(session, project_id):
    return session.scalar(select(Job).where(Job.project_id == project_id, Job.status.in_(ACTIVE)))


def segments(session, project_id):
    return list(
        session.scalars(
            select(Segment).where(Segment.project_id == project_id).order_by(Segment.segment_index)
        )
    )


def artifact(session, project_id, kind, version=None):
    query = select(Artifact).where(Artifact.project_id == project_id, Artifact.type == kind)
    if version is not None:
        query = query.where(Artifact.version == version)
    return session.scalar(query.order_by(Artifact.version.desc()).limit(1))


def put_artifact(session, record):
    existing = artifact(session, record.project_id, record.type, record.version)
    if existing is None:
        session.add(record)
    else:
        for name in ("relative_path", "media_type", "size_bytes", "checksum", "input_fingerprint"):
            setattr(existing, name, getattr(record, name))
    return existing or record


def current_artifact(project: Project, record: Artifact):
    if record.type.startswith("TRANSLATION_"):
        return False
    if record.type == "REVIEWED_TRANSCRIPT":
        return record.version == project.approved_transcript_version
    if record.type in {
        "CURRENT_TRANSCRIPT",
        "TRANSCRIPT_TEXT",
        "ENGLISH_SRT",
        "ENGLISH_VTT",
        "TRANSCRIPTION_REPORT",
    }:
        return record.version == project.transcript_version
    return True
