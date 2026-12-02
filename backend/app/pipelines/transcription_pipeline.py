import json
import logging
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import delete

from app.core.errors import AppError
from app.models import Artifact, Project, ProjectState, Segment
from app.repositories import artifact, put_artifact, require
from app.services import media, transcript
from app.services.storage import atomic_write, json_bytes

LOGGER = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, settings, storage, queue, engine):
        self.settings = settings
        self.storage = storage
        self.queue = queue
        self.engine = engine

    def run(self, claim, check):
        queue, storage, settings = self.queue, self.storage, self.settings
        database, project_id = queue.database, claim.project_id
        with database.read() as session:
            job = queue.owned(session, claim)
            project = require(session, Project, project_id)
            source = artifact(session, project_id, "SOURCE_VIDEO")
            info = artifact(session, project_id, "VIDEO_METADATA")
            checkpoints = job.checkpoint_json
        if not source or not storage.valid(project_id, source, source.input_fingerprint):
            raise AppError(
                "ARTIFACT_INVALID", "The immutable source video is missing or has changed.", 422
            )
        if not info or not storage.valid(project_id, info, source.checksum):
            raise AppError("ARTIFACT_INVALID", "The validated source metadata is unavailable.", 422)
        check()
        queue.update(
            claim, "extracting", 10, {"validated_inputs": [source.checksum, info.checksum]}
        )
        input_path = storage.path(project_id, source.relative_path)
        meta = project.media_metadata_json
        selected = next(
            s for s in meta["audio_streams"] if s["index"] == meta["selected_audio_stream"]
        )
        work = f"runs/{claim.job_id}/{claim.token}"
        generated = {}
        durations = {}

        def checkpoint(kind, relative, media_type, fingerprint, produce):
            record = checkpoints.get(kind)
            if record and storage.valid(project_id, SimpleNamespace(**record), fingerprint):
                path = storage.path(project_id, record["relative_path"])
                registered = Artifact(
                    project_id=project_id,
                    type=kind,
                    version=0,
                    **{k: v for k, v in record.items() if k != "duration"},
                )
                duration = record.get("duration")
            else:
                path = storage.path(project_id, f"{work}/{relative}")
                try:
                    duration = produce(path)
                    check()
                    registered = storage.artifact(
                        project_id, kind, path, media_type, 0, fingerprint
                    )
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
                record = {
                    key: getattr(registered, key)
                    for key in (
                        "relative_path",
                        "media_type",
                        "size_bytes",
                        "checksum",
                        "input_fingerprint",
                    )
                }
                record["duration"] = duration
                queue.update(claim, stages[kind][0], stages[kind][1], {kind: record})
            durations[kind] = duration
            generated[kind] = registered
            return path

        stages = {
            "ORIGINAL_AUDIO": ("extracting", 18),
            "SPEECH_AUDIO": ("extracting", 25),
            "BROWSER_PREVIEW": ("preview", 30),
            "RAW_TRANSCRIPT": ("transcribing", 85),
            "VALIDATED_SEGMENTS": ("validating_transcript", 92),
        }

        def extract_with_space(path, source_path, speech, reserve_bytes):
            storage.space(reserve_bytes)
            return media.extract(settings, source_path, path, meta, speech, check)

        original = checkpoint(
            "ORIGINAL_AUDIO",
            "audio/original.wav",
            "audio/wav",
            transcript.fingerprint([source.checksum, selected["index"], "pcm_s24le-v1"]),
            lambda path: extract_with_space(
                path,
                input_path,
                False,
                int(
                    (meta["duration_ms"] / 1000 + 3)
                    * selected["sample_rate"]
                    * selected["channels"]
                    * 3
                ),
            ),
        )
        speech = checkpoint(
            "SPEECH_AUDIO",
            "audio/speech_16k.wav",
            "audio/wav",
            transcript.fingerprint([generated["ORIGINAL_AUDIO"].checksum, "16khz-mono-v1"]),
            lambda path: extract_with_space(
                path, original, True, (meta["duration_ms"] + 3000) * 32
            ),
        )
        warning = None
        if not meta["browser_compatible"] and settings.generate_preview:
            try:
                queue.update(claim, "preview", 25)
                storage.space(source.size_bytes)
                checkpoint(
                    "BROWSER_PREVIEW",
                    "preview/preview.mp4",
                    "video/mp4",
                    transcript.fingerprint([source.checksum, selected["index"], "h264-aac-v1"]),
                    lambda path: media.preview(settings, input_path, path, meta, check),
                )
            except AppError as error:
                warning = "Preview conversion failed. Use the original download if your browser cannot play it."
                LOGGER.warning("preview_failed project=%s code=%s", project_id, error.code)

        def recognise(path):
            queue.update(claim, "preparing_model", 35)
            self.engine.prepare()
            check()
            queue.update(claim, "transcribing", 40)
            duration = durations["SPEECH_AUDIO"]
            last_progress = 40

            def progress(seconds):
                nonlocal last_progress
                value = min(84, 40 + int(max(0, seconds) / duration * 44))
                if value > last_progress:
                    queue.update(claim, "transcribing", value)
                    last_progress = value

            result = self.engine.transcribe(speech, progress, check)
            atomic_write(
                path,
                json_bytes(
                    {
                        **result,
                        "schema_version": 1,
                        "project_id": project_id,
                        "timeline": {
                            "unit": "seconds",
                            "origin": "extracted_audio_start",
                            "video_offset_ms": meta["audio_offset_ms"],
                        },
                    }
                ),
            )

        raw = checkpoint(
            "RAW_TRANSCRIPT",
            "transcripts/english_raw.json",
            "application/json",
            transcript.fingerprint(
                [
                    generated["SPEECH_AUDIO"].checksum,
                    info.checksum,
                    self.engine.identity(),
                    "raw-v1",
                ]
            ),
            recognise,
        )
        queue.update(claim, "validating_transcript", 85)

        def validate(path):
            rows, quality = transcript.build_segments(
                settings, json.loads(raw.read_bytes()), meta, claim.job_id
            )
            atomic_write(path, json_bytes({"rows": rows, "quality": quality}))

        criteria = settings.model_dump(
            include={name for name in type(settings).model_fields if name.startswith("quality_")}
        )
        checked = checkpoint(
            "VALIDATED_SEGMENTS",
            "transcripts/validated_segments.json",
            "application/json",
            transcript.fingerprint([generated["RAW_TRANSCRIPT"].checksum, criteria, "segment-v1"]),
            validate,
        )
        result = json.loads(checked.read_bytes())
        check()
        queue.update(claim, "exporting", 92)
        with database.write() as session:
            job = queue.owned(session, claim)
            project = require(session, Project, project_id)
            session.execute(delete(Segment).where(Segment.project_id == project_id))
            project.transcript_version += 1
            project.approved_transcript_version = None
            project.preview_warning = warning
            rows = [Segment(project_id=project_id, **row) for row in result["rows"]]
            session.add_all(rows)
            for kind, record in generated.items():
                if kind == "VALIDATED_SEGMENTS":
                    continue
                if kind == "RAW_TRANSCRIPT":
                    record.version = project.transcript_version
                put_artifact(session, record)
            session.flush()
            transcript.export(
                session, storage, project, rows, result["quality"], datetime.now(UTC).isoformat()
            )
            job.checkpoint_json = {
                **job.checkpoint_json,
                "published_transcript_version": project.transcript_version,
                "subtitles_generated": bool(rows),
                "quality_report_generated": True,
            }
            state = transcript.state_for(rows) if rows else ProjectState.NO_SPEECH
            queue.owned(session, claim)
            queue.complete(session, job, project, state)
