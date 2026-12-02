from pathlib import PurePosixPath
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app.core.errors import AppError
from app.models import Artifact, Job, Project, ProjectState, now
from app.repositories import artifact, current_artifact, require, segments
from app.schemas import (
    Approve,
    ArtifactOut,
    JobOut,
    ProjectCreate,
    ProjectDetail,
    ProjectOut,
    ProjectPage,
    SegmentChange,
    SegmentOut,
    TranscriptOut,
)
from app.services.projects import job_data, project_data
from app.services.transcript import segment_data


def router_for(projects, queue):
    router = APIRouter()
    database, storage = projects.database, projects.storage

    @router.post("/projects", status_code=201, response_model=ProjectOut)
    def create(body: ProjectCreate):
        return project_data(None, projects.create(body.name))

    @router.get("/projects", response_model=ProjectPage)
    def list_projects(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
        with database.read() as session:
            query = select(Project).order_by(Project.updated_at.desc(), Project.id)
            rows = session.scalars(query.offset(offset).limit(limit))
            return {
                "items": [project_data(session, p) for p in rows],
                "total": session.scalar(select(func.count(Project.id))),
            }

    @router.get("/projects/{project_id}", response_model=ProjectDetail)
    def get_project(project_id: UUID):
        with database.read() as session:
            project = require(session, Project, str(project_id))
            if project.status != ProjectState.UPLOADING or project.upload_expires_at > now():
                return project_data(session, project, detail=True)
        projects.recover_uploads()
        with database.read() as session:
            return project_data(session, require(session, Project, str(project_id)), detail=True)

    @router.delete("/projects/{project_id}", status_code=204)
    def delete_project(project_id: UUID):
        projects.recover_uploads()
        projects.delete(str(project_id))
        return Response(status_code=204)

    @router.post("/projects/{project_id}/upload", response_model=ProjectOut)
    def upload(
        project_id: UUID,
        file: UploadFile = File(),
        audio_stream: int | None = Form(default=None, ge=0),
    ):
        projects.recover_uploads()
        return project_data(
            None, projects.upload(str(project_id), file.file, file.filename, audio_stream)
        )

    @router.post("/projects/{project_id}/transcribe", status_code=202, response_model=JobOut)
    def transcribe(project_id: UUID):
        return job_data(queue.enqueue(str(project_id)))

    @router.get("/jobs/{job_id}", response_model=JobOut)
    def get_job(job_id: UUID):
        with database.read() as session:
            return job_data(require(session, Job, str(job_id)))

    @router.post("/jobs/{job_id}/retry", status_code=202, response_model=JobOut)
    def retry(job_id: UUID):
        return job_data(queue.retry(str(job_id)))

    @router.post("/jobs/{job_id}/cancel", response_model=JobOut)
    def cancel(job_id: UUID):
        return job_data(queue.cancel(str(job_id)))

    @router.get("/projects/{project_id}/segments", response_model=TranscriptOut)
    def get_segments(project_id: UUID):
        with database.read() as session:
            project = require(session, Project, str(project_id))
            approved = project.status == ProjectState.TRANSCRIPT_APPROVED
            return {
                "project_id": project.id,
                "status": project.status,
                "transcript_version": project.transcript_version,
                "approved_transcript_version": project.approved_transcript_version,
                "segments": [segment_data(s, approved) for s in segments(session, project.id)],
            }

    @router.patch("/segments/{segment_id}", response_model=SegmentOut)
    def edit(segment_id: UUID, body: SegmentChange):
        return projects.edit(str(segment_id), body)

    @router.post("/projects/{project_id}/approve", response_model=ProjectOut)
    def approve(project_id: UUID, body: Approve):
        return project_data(None, projects.approve(str(project_id), body.transcript_version))

    @router.get("/projects/{project_id}/artifacts", response_model=list[ArtifactOut])
    def artifacts(project_id: UUID, version: int | None = Query(default=None, ge=0)):
        with database.read() as session:
            project = require(session, Project, str(project_id))
            if project.status == ProjectState.DELETING:
                return []
            raw = artifact(session, project.id, "RAW_TRANSCRIPT") if version is None else None
            records = session.scalars(
                select(Artifact)
                .where(
                    Artifact.project_id == project.id,
                    ~Artifact.type.startswith("TRANSLATION"),
                    ~Artifact.type.startswith("DUBBING"),
                )
                .order_by(Artifact.type, Artifact.version.desc())
            )
            return [
                record
                for record in records
                if (
                    record.version == version
                    if version is not None
                    else (
                        record is raw
                        if record.type == "RAW_TRANSCRIPT"
                        else current_artifact(project, record)
                    )
                )
                and storage.valid(project.id, record, record.input_fingerprint, verify_hash=False)
            ]

    def file_response(project, record, attachment=False):
        if (
            project.status == ProjectState.DELETING
            or not record
            or not storage.valid(
                project.id,
                record,
                record.input_fingerprint,
                verify_hash=record.type.startswith("TRANSLATION_")
                or record.type.startswith("DUBBING_")
                or record.type == "REVIEWED_TRANSCRIPT",
            )
        ):
            raise AppError("ARTIFACT_NOT_FOUND", "This project file is unavailable.", 404)
        name = (
            project.original_filename
            if record.type == "SOURCE_VIDEO"
            else PurePosixPath(record.relative_path).name
        )
        return FileResponse(
            storage.path(project.id, record.relative_path),
            media_type=record.media_type,
            filename=name if attachment else None,
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/artifacts/{artifact_id}/download", response_class=FileResponse)
    def download(artifact_id: UUID):
        with database.read() as session:
            record = require(session, Artifact, str(artifact_id))
            project = require(session, Project, record.project_id)
            return file_response(project, record, attachment=True)

    @router.get("/projects/{project_id}/video", response_class=FileResponse)
    def video(project_id: UUID, original: bool = False):
        with database.read() as session:
            project = require(session, Project, str(project_id))
            preview = None if original else artifact(session, project.id, "BROWSER_PREVIEW")
            if preview and not storage.valid(
                project.id, preview, preview.input_fingerprint, verify_hash=False
            ):
                preview = None
            return file_response(project, preview or artifact(session, project.id, "SOURCE_VIDEO"))

    @router.get("/projects/{project_id}/subtitles", response_class=FileResponse)
    def subtitle_track(project_id: UUID):
        with database.read() as session:
            project = require(session, Project, str(project_id))
            return file_response(
                project, artifact(session, project.id, "ENGLISH_VTT", project.transcript_version)
            )

    return router
