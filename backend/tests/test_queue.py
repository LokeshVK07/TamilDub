from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.core.errors import Cancelled, LeaseLost
from app.models import Job, JobState, Project, ProjectState, now
from app.workers.job_queue import Queue
from app.workers.runner import execute_claim


def _uploaded(database):
    with database.write() as session:
        project = Project(
            name="Queue fixture", original_filename="fixture.mp4", status=ProjectState.UPLOADED
        )
        session.add(project)
        session.flush()
        return project.id


def test_workers_race_and_recover(local, settings):
    _, database = local
    queue = Queue(database, settings)
    job = queue.enqueue(_uploaded(database))
    with ThreadPoolExecutor(2) as pool:
        claims = list(pool.map(queue.claim, ["first", "second"]))
    first = next(claim for claim in claims if claim)
    assert claims.count(None) == 1
    queue.update(first, "extracting", 25, {"verified": True})
    with database.write() as session:
        session.get(Job, job.id).lease_expires_at = now() - 1
    assert queue.claim("recovery") is None
    with database.write() as session:
        state = session.get(Job, job.id)
        assert state.status == JobState.QUEUED
        assert state.checkpoint_json == {"verified": True}
        state.available_at = now() - 1
    second = queue.claim("recovery")
    assert second.token != first.token
    with pytest.raises(LeaseLost):
        queue.update(first, "exporting", 99)
    with database.read() as session:
        assert session.get(Job, job.id).attempt_count == 2


def test_cancel_queued_running_and_finish(local, settings):
    _, database = local
    queue = Queue(database, settings)
    first = queue.enqueue(_uploaded(database))
    assert queue.cancel(first.id).status == JobState.CANCELLED
    second = queue.enqueue(_uploaded(database))
    claim = queue.claim("worker")

    class Pipeline:
        def run(self, owner, check):
            check()
            queue.cancel(owner.job_id)
            with pytest.raises(Cancelled):
                queue.update(owner, "transcribing", 60)
            check()

    execute_claim(queue, Pipeline(), claim, "worker", Event())
    with database.read() as session:
        assert session.get(Job, second.id).status == JobState.CANCELLED
        assert session.get(Project, second.project_id).status == ProjectState.CANCELLED
    assert queue.retry(second.id).status == JobState.QUEUED
