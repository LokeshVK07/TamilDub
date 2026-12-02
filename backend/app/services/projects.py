import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, update

from app.core.errors import AppError
from app.models import Project, ProjectState, ReviewState, Segment, now, uid
from app.repositories import active_job, artifact, latest_job, require, segments
from app.services import media, transcript
from app.services.storage import CHUNK, atomic_write, json_bytes
from app.translation.models import ApiUsage

LOGGER = logging.getLogger(__name__)
UPLOAD_LEASE_SECONDS = 900


class Projects:
    def __init__(self, settings, database, storage):
        self.settings = settings
        self.database = database
        self.storage = storage

    def create(self, name):
        with self.database.write() as session:
            project = Project(name=name)
            session.add(project)
            session.flush()
            LOGGER.info("project_created project=%s", project.id)
            return project

    def upload(self, project_id, data, original_filename, selected_stream):
        settings, storage = self.settings, self.storage
        original_name = (original_filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        declared = Path(original_name).suffix.lower().removeprefix(".")
        if (
            not original_name
            or len(original_name) > 255
            or any(ord(c) < 32 for c in original_name)
            or declared not in settings.extensions
        ):
            raise AppError(
                "UNSUPPORTED_MEDIA",
                "Select a file with one of the supported video extensions.",
                415,
            )
        token = uid()
        with self.database.write() as session:
            project = require(session, Project, project_id)
            if project.status == ProjectState.UPLOADING and project.upload_expires_at <= now():
                project.status = ProjectState.CREATED
            if project.status != ProjectState.CREATED:
                raise AppError(
                    "INVALID_PROJECT_STATE",
                    "This project already has a source or an active upload.",
                    409,
                )
            project.status = ProjectState.UPLOADING
            project.upload_token = token
            project.upload_expires_at = now() + UPLOAD_LEASE_SECONDS
        LOGGER.info("upload_started project=%s", project_id)
        temporary = source = metadata_file = None
        committed = False
        try:
            storage.space(settings.max_upload_bytes)
            temporary = storage.path(project_id, f"temporary/{token}.{declared}")
            temporary.parent.mkdir(parents=True, exist_ok=True)
            size, checksum = 0, hashlib.sha256()
            with temporary.open("xb") as handle:
                while chunk := data.read(CHUNK):
                    size += len(chunk)
                    if size > settings.max_upload_bytes:
                        raise AppError(
                            "UPLOAD_TOO_LARGE",
                            f"The maximum upload size is {settings.max_upload_size_mb} MiB.",
                            413,
                        )
                    storage.space(len(chunk))
                    handle.write(chunk)
                    checksum.update(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            if not size:
                raise AppError("INVALID_VIDEO", "The uploaded file is empty.", 422)
            info = media.inspect_video(settings, temporary, declared, selected_stream)
            fingerprint = checksum.hexdigest()
            # Upload-scoped paths prevent an expired upload from touching another upload's files.
            source = storage.path(project_id, f"input/{token}/source.{info['container_format']}")
            metadata_file = storage.path(project_id, f"metadata/{token}/video_info.json")
            source.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary, source)
            atomic_write(metadata_file, json_bytes(info))
            with self.database.write() as session:
                project = require(session, Project, project_id)
                if project.status != ProjectState.UPLOADING or project.upload_token != token:
                    raise AppError(
                        "UPLOAD_INTERRUPTED",
                        "The upload reservation expired. Retry the upload.",
                        409,
                    )
                fields = (
                    "duration_ms",
                    "file_size_bytes",
                    "width",
                    "height",
                    "video_codec",
                    "audio_codec",
                    "container_format",
                    "selected_audio_stream",
                )
                for key in fields:
                    setattr(project, key, info[key])
                project.original_filename = original_name
                project.media_metadata_json = info
                project.status = ProjectState.UPLOADED
                project.upload_token = project.upload_expires_at = None
                session.add_all(
                    [
                        storage.artifact(
                            project_id,
                            "SOURCE_VIDEO",
                            source,
                            media.CONTAINERS[declared],
                            0,
                            fingerprint,
                            fingerprint,
                        ),
                        storage.artifact(
                            project_id,
                            "VIDEO_METADATA",
                            metadata_file,
                            "application/json",
                            0,
                            fingerprint,
                        ),
                    ]
                )
            committed = True
            LOGGER.info("upload_validated project=%s bytes=%s", project_id, size)
            return project
        except OSError as exc:
            raise AppError(
                "UPLOAD_WRITE_FAILED",
                "Writing the upload failed. Check available storage and retry.",
                507,
                True,
            ) from exc
        finally:
            if not committed:
                with self.database.write() as session:
                    project = session.get(Project, project_id)
                    if project and project.upload_token == token:
                        project.status = ProjectState.CREATED
                        project.upload_token = project.upload_expires_at = None
                for path in (temporary, source, metadata_file):
                    if path is not None:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            LOGGER.warning("temporary_cleanup_failed project=%s", project_id)

    def recover_uploads(self):
        with self.database.write() as session:
            expired = session.scalars(
                select(Project).where(
                    Project.status == ProjectState.UPLOADING, Project.upload_expires_at <= now()
                )
            )
            for project in expired:
                token = project.upload_token
                paths = [f"metadata/{token}/video_info.json"]
                for ext in self.settings.extensions:
                    paths.extend((f"temporary/{token}.{ext}", f"input/{token}/source.{ext}"))
                for relative in paths:
                    try:
                        self.storage.path(project.id, relative).unlink(missing_ok=True)
                    except OSError:
                        LOGGER.warning("temporary_cleanup_failed project=%s", project.id)
                project.status = ProjectState.CREATED
                project.upload_token = project.upload_expires_at = None

    def delete(self, project_id):
        with self.database.write() as session:
            project = require(session, Project, project_id)
            if active_job(session, project.id) or project.status == ProjectState.UPLOADING:
                raise AppError(
                    "INVALID_PROJECT_STATE",
                    "Wait for the upload or cancel active processing before deleting.",
                    409,
                )
            project.status = ProjectState.DELETING
        try:
            self.storage.delete(project_id)
        except OSError as exc:
            raise AppError(
                "DELETE_FAILED",
                "Some files could not be removed. Close any player using the video and retry deletion.",
                409,
                True,
            ) from exc
        with self.database.write() as session:
            project = session.get(Project, project_id)
            if project is not None:
                session.execute(
                    update(ApiUsage)
                    .where(ApiUsage.project_id == project_id)
                    .values(
                        request_fingerprint="",
                        provider_request_id=None,
                    )
                )
                session.delete(project)
        LOGGER.info("project_deleted project=%s", project_id)

    def edit(self, segment_id, change):
        with self.database.write() as session:
            row = require(session, Segment, segment_id)
            project = require(session, Project, row.project_id)
            self._require_transcript(project)
            if row.revision != change.revision:
                raise AppError(
                    "REVISION_CONFLICT",
                    "This segment changed elsewhere. Reload the latest revision before saving.",
                    409,
                )
            value = change.source_text
            if value is not None and value != row.source_text:
                row.source_text = value
                row.review_status = ReviewState.PENDING
            elif "speaker_id" in change.model_fields_set and row.speaker_id != change.speaker_id:
                row.speaker_id = change.speaker_id
            elif change.reviewed is not None:
                review = ReviewState.REVIEWED if change.reviewed else ReviewState.PENDING
                if row.review_status == review:
                    return transcript.segment_data(
                        row, project.status == ProjectState.TRANSCRIPT_APPROVED
                    )
                row.review_status = review
            else:
                return transcript.segment_data(
                    row, project.status == ProjectState.TRANSCRIPT_APPROVED
                )
            quality = self._quality(session, project)
            rows = segments(session, project.id)
            row.revision += 1
            project.transcript_version += 1
            project.approved_transcript_version = None
            project.status = transcript.state_for(rows)
            transcript.export(
                session, self.storage, project, rows, quality, datetime.now(UTC).isoformat()
            )
            return transcript.segment_data(row)

    def approve(self, project_id, version):
        with self.database.write() as session:
            project = require(session, Project, project_id)
            self._require_transcript(project)
            if version != project.transcript_version:
                raise AppError(
                    "REVISION_CONFLICT", "The transcript changed. Reload it before approving.", 409
                )
            if project.approved_transcript_version == version:
                return project
            rows = segments(session, project.id)
            if not rows or transcript.state_for(rows) == ProjectState.NEEDS_REVIEW:
                raise AppError(
                    "REVIEW_REQUIRED", "Review every flagged segment before approval.", 409
                )
            quality = self._quality(session, project)
            project.transcript_version += 1
            project.approved_transcript_version = project.transcript_version
            project.status = ProjectState.TRANSCRIPT_APPROVED
            transcript.export(
                session, self.storage, project, rows, quality, datetime.now(UTC).isoformat()
            )
            return project

    def _quality(self, session, project):
        record = artifact(session, project.id, "TRANSCRIPTION_REPORT", project.transcript_version)
        if not record or not self.storage.valid(project.id, record, record.input_fingerprint):
            raise AppError(
                "ARTIFACT_INVALID", "The current quality report is missing or invalid.", 409
            )
        report = json.loads(self.storage.path(project.id, record.relative_path).read_bytes())
        return {
            key: report[key]
            for key in (
                "model",
                "empty_segment_count",
                "invalid_timestamp_count",
                "overlap_count",
                "voice_activity_duration_seconds",
                "global_warnings",
            )
        }

    @staticmethod
    def _require_transcript(project):
        if project.status not in transcript.DIALOGUE:
            raise AppError(
                "INVALID_PROJECT_STATE",
                "There is no editable transcript for this project yet.",
                409,
            )


def project_data(session, project, detail=False):
    fields = (
        "id",
        "name",
        "status",
        "source_language",
        "target_language",
        "original_filename",
        "duration_ms",
        "file_size_bytes",
        "width",
        "height",
        "video_codec",
        "audio_codec",
        "container_format",
        "selected_audio_stream",
        "transcript_version",
        "approved_transcript_version",
        "created_at",
        "updated_at",
        "preview_warning",
    )
    data = {key: getattr(project, key) for key in fields}
    if detail:
        job = latest_job(session, project.id, "transcription")
        data["latest_job"] = job_data(job) if job else None
        data["media_metadata"] = project.media_metadata_json
    return data


STAGE_MESSAGES = {
    "queued": "Waiting for the local worker",
    "validating": "Checking source and metadata",
    "extracting": "Extracting and validating the audio",
    "preview": "Preparing a browser-compatible video",
    "preparing_model": "Loading Faster Whisper",
    "transcribing": "Recognising English dialogue",
    "validating_transcript": "Checking dialogue and timestamps",
    "exporting": "Saving the transcript and subtitles",
    "completed": "Processing complete",
    "failed": "Processing stopped",
    "cancelled": "Processing cancelled",
}


def job_data(job):
    return {
        "job_id": job.id,
        "project_id": job.project_id,
        "status": job.status,
        "stage": job.stage,
        "progress": job.progress,
        "attempt_count": job.attempt_count,
        "max_retries": job.max_retries,
        "cancel_requested": job.cancel_requested,
        "can_retry": job.retryable and job.attempt_count <= job.max_retries,
        "message": job.error_message
        or (
            "Cancellation requested"
            if job.cancel_requested and job.status.value == "running"
            else STAGE_MESSAGES.get(
                job.stage, job.stage.removeprefix("translation_").replace("_", " ").capitalize()
            )
        ),
        "error": {"code": job.error_code, "message": job.error_message} if job.error_code else None,
    }
