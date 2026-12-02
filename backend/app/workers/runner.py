import logging
import signal
import socket
import threading
from contextlib import suppress

from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.errors import AppError, Cancelled, LeaseLost
from app.database import Database
from app.dubbing.pipeline import DubbingPipeline
from app.models import uid
from app.pipelines.transcription_pipeline import Pipeline
from app.services.storage import Storage
from app.services.whisper_engine import WhisperEngine
from app.translation.pipeline import Dispatch, TranslationPipeline
from app.workers.job_queue import Queue
from app.workflow import Automation

LOGGER = logging.getLogger(__name__)


def execute_claim(queue, pipeline, claim, worker_id, stopping):
    finished = threading.Event()
    lease_error = []

    def heartbeat():
        while not finished.wait(queue.settings.worker_heartbeat_interval_seconds):
            try:
                queue.heartbeat(claim, worker_id)
            except (Cancelled, LeaseLost) as error:
                lease_error.append(error)
                return
            except OperationalError:
                LOGGER.warning("heartbeat_write_failed job=%s", claim.job_id)

    def check():
        if lease_error:
            raise lease_error[0]
        if stopping.is_set():
            raise AppError("WORKER_INTERRUPTED", "The worker stopped during processing.", 503, True)
        with queue.database.read() as session:
            queue.owned(session, claim)

    pulse = threading.Thread(target=heartbeat, daemon=True)
    pulse.start()
    try:
        pipeline.run(claim, check)
    except LeaseLost:
        LOGGER.warning("lease_lost job=%s", claim.job_id)
    except (AppError, Cancelled) as error:
        with suppress(LeaseLost):
            queue.failure(claim, error)
    except Exception as error:
        LOGGER.error("pipeline_error job=%s type=%s", claim.job_id, type(error).__name__)
        with suppress(LeaseLost):
            queue.failure(
                claim,
                AppError(
                    "PROCESSING_FAILED",
                    "An unexpected processing error occurred. See the worker log.",
                    500,
                    True,
                ),
            )
    finally:
        finished.set()
        pulse.join()


def serve(
    settings,
    engine=None,
    translation_provider=None,
    *,
    dubbing_synthesizer=None,
    dubbing_verifier=None,
):
    settings.initialize()
    queue = Queue(Database(settings), settings)
    storage = Storage(settings)
    english = engine or WhisperEngine(settings)
    pipeline = Dispatch(
        queue,
        Pipeline(settings, storage, queue, english),
        TranslationPipeline(queue, storage, translation_provider),
        DubbingPipeline(
            queue, storage, dubbing_synthesizer, dubbing_verifier, english_engine=english
        ),
    )
    automation = Automation(
        settings, queue.database, storage, voice=dubbing_synthesizer, verifier=dubbing_verifier
    )
    worker_id = f"{socket.gethostname()}:{uid()}"
    stopping = threading.Event()
    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        signals.append(signal.SIGBREAK)
    for signum in signals:
        signal.signal(signum, lambda *_: stopping.set())
    LOGGER.info("worker_started worker=%s", worker_id)
    while not stopping.is_set():
        try:
            automation.tick()
            claim = queue.claim(worker_id)
        except OperationalError:
            LOGGER.error("queue_unavailable Check the SQLite database and run Alembic migrations.")
            stopping.wait(max(2, settings.worker_poll_interval))
            continue
        if claim:
            execute_claim(queue, pipeline, claim, worker_id, stopping)
        else:
            stopping.wait(settings.worker_poll_interval)
    LOGGER.info("worker_stopped worker=%s", worker_id)


def main():
    settings = Settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    serve(settings)


if __name__ == "__main__":
    main()
