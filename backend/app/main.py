import logging
import os
import shutil
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1 import router_for
from app.core.config import Settings
from app.core.errors import AppError
from app.database import Database
from app.dubbing.api import routes_for as dubbing_routes
from app.models import Worker, now, uid
from app.schemas import RuntimeOut
from app.services.projects import Projects
from app.services.storage import Storage
from app.services.whisper_engine import configured_model, model_ready
from app.translation.api import routes_for as translation_routes
from app.workers.job_queue import Queue
from app.workflow import Automation
from app.workflow import routes_for as workflow_routes

VERSION = "0.1.0"
LOGGER = logging.getLogger(__name__)
PREFIX = "/api/v1"


def error_response(status, code, message, request_id, details=None):
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": request_id,
            }
        },
    )


class RequestBoundary:
    def __init__(self, app, settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.monotonic()
        headers = dict(scope["headers"])
        state = scope.setdefault("state", {})
        identifier = state["request_id"] = uid()
        method = scope["method"]
        upload = (
            method == "POST"
            and scope["path"].startswith(PREFIX + "/projects/")
            and scope["path"].endswith("/upload")
        )
        limit = self.settings.max_upload_bytes + 1024 * 1024 if upload else 64 * 1024
        origin = headers.get(b"origin")
        if (
            method in {"POST", "PATCH", "DELETE", "PUT"}
            and origin
            and origin.decode("latin1")
            not in {
                self.settings.frontend_url,
                f"http://127.0.0.1:{self.settings.app_port}",
                f"http://localhost:{self.settings.app_port}",
            }
        ):
            await error_response(
                403, "ORIGIN_NOT_ALLOWED", "This origin cannot modify local projects.", identifier
            )(scope, receive, send)
            return
        try:
            declared = int(headers.get(b"content-length", b"0"))
        except ValueError:
            declared = -1
        if declared < 0 or declared > limit:
            await error_response(
                413,
                "UPLOAD_TOO_LARGE" if upload else "REQUEST_TOO_LARGE",
                "The request exceeds the configured size limit.",
                identifier,
            )(scope, receive, send)
            return

        seen = 0

        async def bounded_receive():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > limit:
                state["body_too_large"] = True
                if upload:
                    raise MultiPartException("Request too large")
                raise AppError(
                    "REQUEST_TOO_LARGE", "The request exceeds the configured size limit.", 413
                )
            return message

        async def add_headers(message):
            if message["type"] == "http.response.start":
                response_headers = message.setdefault("headers", [])
                response_headers.extend(
                    [
                        (b"x-request-id", identifier.encode()),
                        (b"x-content-type-options", b"nosniff"),
                    ]
                )
                LOGGER.info(
                    "request request_id=%s method=%s status=%s duration_ms=%d",
                    identifier,
                    method,
                    message["status"],
                    (time.monotonic() - start) * 1000,
                )
            await send(message)

        await self.app(scope, bounded_receive, add_headers)


def create_app(settings=None, *, dubbing_synthesizer=None, dubbing_verifier=None):
    settings = settings or Settings()
    database = Database(settings)
    storage = Storage(settings)
    projects = Projects(settings, database, storage)

    @asynccontextmanager
    async def lifespan(_app):
        logging.basicConfig(
            level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
        )
        settings.initialize()
        try:
            await run_in_threadpool(projects.recover_uploads)
        except SQLAlchemyError:
            LOGGER.warning("database_not_ready Run the Alembic migration.")
        yield
        database.engine.dispose()

    app = FastAPI(title=settings.app_name, version=VERSION, lifespan=lifespan)
    app.state.database = database
    app.add_middleware(RequestBoundary, settings=settings)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])
    origins = list(
        dict.fromkeys(
            [settings.frontend_url, "http://127.0.0.1:5173"]
            if settings.frontend_url == "http://localhost:5173"
            else [settings.frontend_url]
        )
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "DELETE", "PATCH"],
        allow_headers=["Content-Type", "Range"],
        expose_headers=["X-Request-ID", "Content-Range"],
    )

    @app.exception_handler(AppError)
    async def application_error(request: Request, exc: AppError):
        return error_response(exc.status, exc.code, exc.message, request.state.request_id)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(map(str, err["loc"])), "type": err["type"]} for err in exc.errors()
        ]
        return error_response(
            422,
            "VALIDATION_ERROR",
            "Check the submitted fields.",
            request.state.request_id,
            details,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        if getattr(request.state, "body_too_large", False):
            return error_response(
                413,
                "UPLOAD_TOO_LARGE",
                "The upload exceeds the configured limit.",
                request.state.request_id,
            )
        return error_response(
            exc.status_code,
            "HTTP_ERROR",
            "The request could not be processed.",
            request.state.request_id,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        identifier = getattr(request.state, "request_id", uid())
        LOGGER.error("request_failed request_id=%s error_type=%s", identifier, type(exc).__name__)
        return error_response(
            500,
            "INTERNAL_ERROR",
            "An unexpected server error occurred. Check the local API log.",
            identifier,
        )

    @app.get(PREFIX + "/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": VERSION}

    @app.get(PREFIX + "/ready", response_model=RuntimeOut, responses={503: {"model": RuntimeOut}})
    def ready(response: Response):
        db_ready = worker_ready = False
        try:
            with database.read() as session:
                db_ready = (
                    session.execute(text("SELECT version_num FROM alembic_version")).scalar()
                    is not None
                )
                worker_ready = (
                    session.scalar(
                        select(Worker.id)
                        .where(
                            Worker.heartbeat_at > now() - settings.worker_stale_timeout_seconds,
                        )
                        .limit(1)
                    )
                    is not None
                )
        except SQLAlchemyError:
            db_ready = False
        try:
            prepared = model_ready(settings)
            model = configured_model(settings).name
        except (OSError, AppError):
            prepared, model = False, "Unavailable"
        checks = {
            "database": db_ready,
            "storage": storage.root.is_dir() and os.access(storage.root, os.W_OK),
            "ffmpeg": bool(shutil.which(settings.ffmpeg_path)),
            "ffprobe": bool(shutil.which(settings.ffprobe_path)),
            "worker": worker_ready,
            "model_prepared": prepared,
        }
        available = all(checks.values())
        if not available:
            response.status_code = 503
        return {
            **checks,
            "status": "ready" if available else "degraded",
            "version": VERSION,
            "model": model,
            "device": settings.whisper_device,
            "compute_type": settings.whisper_compute_type,
            "max_upload_size_mb": settings.max_upload_size_mb,
            "max_video_duration_seconds": settings.max_video_duration_seconds,
            "allowed_video_extensions": settings.extensions,
        }

    app.include_router(router_for(projects, Queue(database, settings)), prefix=PREFIX)
    app.include_router(translation_routes(settings, database, storage), prefix=PREFIX)
    app.include_router(
        workflow_routes(
            Automation(
                settings, database, storage, voice=dubbing_synthesizer, verifier=dubbing_verifier
            )
        ),
        prefix=PREFIX,
    )
    app.include_router(
        dubbing_routes(
            settings, database, storage, synthesizer=dubbing_synthesizer, verifier=dubbing_verifier
        ),
        prefix=PREFIX,
    )
    return app


app = create_app()
