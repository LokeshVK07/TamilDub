import logging
from contextlib import nullcontext
from dataclasses import dataclass

from sqlalchemy import delete, select

from app.core.errors import AppError, Cancelled, LeaseLost
from app.models import Job, JobState, Project, ProjectState, Worker, now, uid
from app.repositories import active_job, latest_job, require

LOGGER = logging.getLogger(__name__)
STARTABLE = {
    ProjectState.UPLOADED,
    ProjectState.NO_SPEECH,
    ProjectState.FAILED,
    ProjectState.CANCELLED,
}


@dataclass(frozen=True)
class Claim:
    job_id: str
    project_id: str
    token: str


class Queue:
    def __init__(self, database, settings):
        self.database = database
        self.settings = settings

    def enqueue(self, project_id, *, transaction=None):
        with (
            nullcontext(transaction) if transaction is not None else self.database.write()
        ) as session:
            project = require(session, Project, project_id)
            if active_job(session, project_id):
                raise AppError(
                    "DUPLICATE_ACTIVE_JOB", "A transcription job is already active.", 409
                )
            if (
                project.status not in STARTABLE
                or not project.original_filename
                or project.transcript_version > 0
                and project.status != ProjectState.NO_SPEECH
            ):
                raise AppError(
                    "INVALID_PROJECT_STATE",
                    "Upload a source video before starting transcription. Existing dialogue is preserved.",
                    409,
                )
            previous = latest_job(session, project_id)
            if previous and previous.status == JobState.FAILED:
                raise AppError("USE_RETRY", "Use the failed job’s retry action.", 409)
            job = Job(project_id=project_id, max_retries=self.settings.max_job_retries)
            session.add(job)
            project.status = ProjectState.QUEUED
            session.flush()
            LOGGER.info("job_queued project=%s job=%s", project_id, job.id)
            return job

    def retry(self, job_id):
        with self.database.write() as session:
            job = require(session, Job, job_id)
            project = require(session, Project, job.project_id)
            latest = latest_job(session, project.id)
            if latest.id != job.id or active_job(session, project.id):
                raise AppError(
                    "DUPLICATE_ACTIVE_JOB",
                    "Retry the latest job after active processing stops.",
                    409,
                )
            if (
                job.status not in (JobState.FAILED, JobState.CANCELLED)
                or not job.retryable
                or job.attempt_count > job.max_retries
            ):
                raise AppError(
                    "RETRY_UNAVAILABLE", "This job has no eligible retries remaining.", 409
                )
            self._requeue(job, project, delay=0)
            return job

    def cancel(self, job_id):
        with self.database.write() as session:
            job = require(session, Job, job_id)
            if job.status not in (JobState.QUEUED, JobState.RUNNING):
                raise AppError("INVALID_JOB_STATE", "This job has already ended.", 409)
            job.cancel_requested = True
            if job.status == JobState.QUEUED:
                self._end(
                    job,
                    require(session, Project, job.project_id),
                    JobState.CANCELLED,
                    ProjectState.CANCELLED,
                    "JOB_CANCELLED",
                    "Processing was cancelled.",
                    True,
                )
            return job

    def claim(self, worker_id):
        with self.database.write() as session:
            timestamp = now()
            self._presence(session, worker_id, timestamp)
            self._recover(session, timestamp)
            running = session.scalar(select(Job.id).where(Job.status == JobState.RUNNING).limit(1))
            if running:
                return None
            job = session.scalar(
                select(Job)
                .where(
                    Job.status == JobState.QUEUED,
                    Job.available_at <= timestamp,
                )
                .order_by(Job.created_at, Job.id)
                .limit(1)
            )
            if job is None:
                return None
            job.status = JobState.RUNNING
            job.worker_id, job.claim_token = worker_id, uid()
            job.heartbeat_at = timestamp
            job.lease_expires_at = timestamp + self.settings.worker_stale_timeout_seconds
            job.started_at = timestamp
            job.attempt_count += 1
            job.stage = "validating"
            if job.job_type == "transcription":
                require(session, Project, job.project_id).status = ProjectState.PROCESSING
            LOGGER.info(
                "job_claimed project=%s job=%s worker=%s attempt=%s",
                job.project_id,
                job.id,
                worker_id,
                job.attempt_count,
            )
            return Claim(job.id, job.project_id, job.claim_token)

    def owned(self, session, claim, allow_cancel=False):
        job = session.get(Job, claim.job_id)
        if (
            not job
            or job.status != JobState.RUNNING
            or job.claim_token != claim.token
            or job.lease_expires_at <= now()
        ):
            raise LeaseLost()
        if job.cancel_requested and not allow_cancel:
            raise Cancelled()
        return job

    def heartbeat(self, claim, worker_id):
        with self.database.write() as session:
            job = self.owned(session, claim)
            timestamp = now()
            job.heartbeat_at = timestamp
            job.lease_expires_at = timestamp + self.settings.worker_stale_timeout_seconds
            self._presence(session, worker_id, timestamp)

    def update(self, claim, stage, progress, checkpoint=None):
        with self.database.write() as session:
            job = self.owned(session, claim)
            if job.stage != stage:
                LOGGER.info("job_stage project=%s job=%s stage=%s", job.project_id, job.id, stage)
            job.stage = stage
            job.progress = max(job.progress, progress)
            if checkpoint:
                job.checkpoint_json = {**job.checkpoint_json, **checkpoint}

    def failure(self, claim, error):
        with self.database.write() as session:
            job = self.owned(session, claim, allow_cancel=True)
            project = require(session, Project, job.project_id)
            if job.cancel_requested or isinstance(error, Cancelled):
                self._end(
                    job,
                    project,
                    JobState.CANCELLED,
                    ProjectState.CANCELLED,
                    "JOB_CANCELLED",
                    "Processing was cancelled.",
                    True,
                )
            elif error.code == "WORKER_INTERRUPTED" and job.attempt_count <= job.max_retries:
                self._requeue(job, project, delay=min(30, 2**job.attempt_count))
            else:
                self._end(
                    job,
                    project,
                    JobState.FAILED,
                    ProjectState.FAILED,
                    error.code,
                    error.message,
                    error.retryable,
                )

    def complete(self, session, job, project, state):
        if state == ProjectState.NO_SPEECH:
            self._end(
                job,
                project,
                JobState.COMPLETED,
                state,
                "NO_SPEECH_DETECTED",
                "No intelligible English dialogue was recognised. Listen to the source and consider retrying with another model.",
            )
        else:
            self._end(job, project, JobState.COMPLETED, state)
        job.progress = 100

    def _presence(self, session, worker_id, timestamp):
        session.execute(
            delete(Worker).where(
                Worker.heartbeat_at < timestamp - self.settings.worker_stale_timeout_seconds
            )
        )
        worker = session.get(Worker, worker_id)
        if worker:
            worker.heartbeat_at = timestamp
        else:
            session.add(Worker(id=worker_id, heartbeat_at=timestamp))

    def _recover(self, session, timestamp):
        jobs = session.scalars(
            select(Job).where(Job.status == JobState.RUNNING, Job.lease_expires_at <= timestamp)
        )
        for job in jobs:
            project = require(session, Project, job.project_id)
            if job.cancel_requested:
                self._end(
                    job,
                    project,
                    JobState.CANCELLED,
                    ProjectState.CANCELLED,
                    "JOB_CANCELLED",
                    "Processing was cancelled.",
                    True,
                )
            elif job.attempt_count <= job.max_retries:
                self._requeue(job, project, delay=min(30, 2**job.attempt_count))
            else:
                self._end(
                    job,
                    project,
                    JobState.FAILED,
                    ProjectState.FAILED,
                    "WORKER_INTERRUPTED",
                    "The worker stopped and the job has used its retry allowance.",
                )

    @staticmethod
    def _requeue(job, project, delay):
        job.status, job.stage, job.progress = JobState.QUEUED, "queued", 0
        job.worker_id = job.claim_token = job.lease_expires_at = job.heartbeat_at = None
        job.error_code = job.error_message = job.completed_at = None
        job.cancel_requested = job.retryable = False
        job.available_at = now() + delay
        if job.job_type == "transcription":
            project.status = ProjectState.QUEUED
        LOGGER.info("job_requeued project=%s job=%s delay=%s", project.id, job.id, delay)

    @staticmethod
    def _end(job, project, status, project_status, code=None, message=None, retryable=False):
        job.status, job.stage = status, status.value
        job.claim_token = job.lease_expires_at = None
        job.completed_at = now()
        job.error_code, job.error_message, job.retryable = code, message, retryable
        if job.job_type == "transcription":
            project.status = project_status
        LOGGER.info(
            "job_ended project=%s job=%s state=%s code=%s", project.id, job.id, status, code
        )
