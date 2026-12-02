import math
import shutil
from base64 import urlsafe_b64encode
from uuid import UUID

import numpy as np
from sqlalchemy import func, select

from app.core.errors import AppError
from app.dubbing.audio import normalize_speech, read_pcm
from app.dubbing.models import DubbingRender, DubbingRun, SpeechSegment
from app.dubbing.render import Demucs, build_render, ffmpeg, local_input
from app.dubbing.source import check_current, record_for
from app.dubbing.voice import Piper, TamilVerifier, select_voice
from app.models import Artifact, Project
from app.repositories import require
from app.translation.source import fingerprint


def segments_for(session, run_id):
    return list(
        session.scalars(
            select(SpeechSegment)
            .where(SpeechSegment.run_id == run_id)
            .order_by(SpeechSegment.position)
        )
    )


def attempt_name(claim):
    return urlsafe_b64encode(UUID(claim.token).bytes).decode("ascii").rstrip("=")


class DubbingPipeline:
    def __init__(
        self,
        queue,
        storage,
        synthesizer=None,
        verifier=None,
        separator=None,
        *,
        english_engine=None,
    ):
        self.queue, self.storage = queue, storage
        self.settings = queue.settings
        self.synthesizer = synthesizer if synthesizer is not None else Piper(queue.settings)
        self.verifier = verifier if verifier is not None else TamilVerifier(queue.settings)
        self.separator = separator if separator is not None else Demucs(queue.settings)
        self.english_engine = english_engine

    def run(self, claim, check):
        with self.queue.database.read() as session:
            job = self.queue.owned(session, claim)
            params = job.checkpoint_json
            run = require(session, DubbingRun, params["run_id"])
            check_current(session, self.storage, run)
            self._check_revision(run, params)
            rows = segments_for(session, run.id)
        check()
        if params["operation"] == "synthesize":
            self._synthesize(claim, check, run, rows, params)
        elif params["operation"] == "render":
            self._render(claim, check, run, rows, params)
        elif params["operation"] == "revalidate":
            self._revalidate(claim, check, run, params)
        else:
            raise AppError("DUBBING_JOB_UNKNOWN", "Unknown dubbing operation.", 422)

    @staticmethod
    def _check_revision(run, params):
        if run.revision != params["revision"]:
            raise AppError(
                "DUBBING_REVISION_CONFLICT",
                "The dubbing run changed after this job was queued.",
                409,
            )

    def _complete(self, session, claim, run, params):
        job = self.queue.owned(session, claim)
        self._check_revision(run, params)
        check_current(session, self.storage, run)
        project = require(session, Project, run.project_id)
        self.queue.complete(session, job, project, project.status)

    def _synthesize(self, claim, check, run, rows, params):
        ids = set(params.get("segment_ids") or [row.id for row in rows])
        selected = [row for row in rows if row.id in ids]
        voices = {}
        verifier = self.verifier.identity()
        for index, row in enumerate(selected):
            check()
            cue = run.source["script"]["segments"][row.position]
            voice_id = row.voice_override or run.speaker_voices.get(cue["speaker_id"], run.voice)
            if voice_id not in voices:
                engine = select_voice(self.synthesizer, voice_id)
                if engine is None:
                    raise AppError(
                        "TAMIL_TTS_NOT_PREPARED", "Prepare the selected Tamil voice.", 409
                    )
                voices[voice_id] = (engine, engine.identity())
            engine, identity = voices[voice_id]
            text = normalize_speech(cue["speech_text"], cue["pronunciation_hints"])
            key = fingerprint(
                [
                    identity,
                    verifier,
                    cue["segment_id"],
                    text,
                    row.speech_rate,
                    self.settings.dubbing_max_segment_graphemes,
                    "piper-cue-v1",
                ]
            )
            prior = self._reuse(claim, run, row, key, force=params.get("force", False))
            if not prior:
                path = self.storage.path(
                    run.project_id, f"dub/{run.id}/{row.position}-{attempt_name(claim)}.wav"
                )
                self.storage.space(8 * 1024 * 1024)
                engine.synthesize(text, row.speech_rate, path, check)
                samples, rate = read_pcm(path, max_seconds=120, required_channels=1, audible=True)
                measured = math.ceil(len(samples) * 1000 / rate)
                peak = float(np.max(np.abs(samples)))
                verification = {
                    **self.verifier.verify(path, text, check),
                    "sample_rate": rate,
                    "sample_count": len(samples),
                    "peak_dbfs": round(20 * math.log10(peak), 2),
                    "voice": identity,
                }
                check()
                with self.queue.database.write() as session:
                    self.queue.owned(session, claim)
                    persisted = require(session, DubbingRun, run.id)
                    self._check_revision(persisted, params)
                    current = require(session, SpeechSegment, row.id)
                    record = self.storage.artifact(
                        run.project_id,
                        f"DUBBING_SPEECH_{row.id}",
                        path,
                        "audio/wav",
                        current.revision,
                        key,
                    )
                    session.add(record)
                    session.flush()
                    current.artifact_id = record.id
                    current.measured_duration_ms, current.verification = measured, verification
                    current.reviewed = False
            self.queue.update(claim, "dubbing_speech", 5 + 90 * (index + 1) // len(selected))
        with self.queue.database.write() as session:
            persisted = require(session, DubbingRun, run.id)
            self._complete(session, claim, persisted, params)

    def _reuse(self, claim, run, cue, fingerprint_key, *, force=False):
        with self.queue.database.write() as session:
            self.queue.owned(session, claim)
            target = require(session, SpeechSegment, cue.id)
            if target.artifact_id:
                record = session.get(Artifact, target.artifact_id)
                if self.storage.valid(run.project_id, record, fingerprint_key):
                    return True
                # Invalid checkpoints must get a fresh artifact version.
                target.revision += 1
                target.artifact_id = None
                target.measured_duration_ms = None
                target.reviewed = False
            if force:
                return False
            cached = session.execute(
                select(Artifact, SpeechSegment)
                .join(SpeechSegment, SpeechSegment.artifact_id == Artifact.id)
                .where(
                    Artifact.project_id == run.project_id,
                    Artifact.input_fingerprint == fingerprint_key,
                    Artifact.type.startswith("DUBBING_SPEECH_"),
                    SpeechSegment.id != cue.id,
                )
                .limit(5)
            ).all()
            for record, source in cached:
                if self.storage.valid(run.project_id, record, fingerprint_key):
                    target.artifact_id = record.id
                    target.measured_duration_ms, target.verification = (
                        source.measured_duration_ms,
                        source.verification,
                    )
                    target.reviewed = False
                    return True
        return False

    def _render(self, claim, check, run, rows, params):
        with self.queue.database.read() as session:
            self.queue.owned(session, claim)
            video = record_for(
                self.storage, session, run.project_id, run.source["video_id"], "SOURCE_VIDEO"
            )
            original = record_for(
                self.storage, session, run.project_id, run.source["audio_id"], "ORIGINAL_AUDIO"
            )
            speech = [
                record_for(self.storage, session, run.project_id, row.artifact_id) for row in rows
            ]
        video_path = self.storage.path(run.project_id, video.relative_path)
        original_path = self.storage.path(run.project_id, original.relative_path)
        speech_paths = [self.storage.path(run.project_id, item.relative_path) for item in speech]
        relative = f"dub/{run.id}/{attempt_name(claim)}"
        folder = self.storage.path(run.project_id, relative)
        folder.mkdir(parents=True, exist_ok=False)
        self.storage.space(video.size_bytes * 2 + original.size_bytes * 5 + 12 * 1024 * 1024)
        try:
            report, files = build_render(
                self.settings,
                self.separator,
                run.source,
                run.mix,
                rows,
                speech_paths,
                video_path,
                original_path,
                folder,
                check,
                lambda stage, value: self.queue.update(claim, stage, value),
                english_engine=self.english_engine,
            )
        finally:
            temp = self.storage.path(run.project_id, f"{relative}/tmp")
            if temp.exists():
                shutil.rmtree(temp)
        check()
        with self.queue.database.write() as session:
            self.queue.owned(session, claim)
            persisted = require(session, DubbingRun, run.id)
            maximum = session.scalar(
                select(func.max(DubbingRender.sequence)).where(DubbingRender.run_id == run.id)
            )
            sequence = (maximum or 0) + 1
            refs = {}
            for kind, (path, media_type) in files.items():
                item = self.storage.artifact(
                    run.project_id,
                    f"DUBBING_{run.id}_{kind}",
                    path,
                    media_type,
                    sequence,
                    run.source_fingerprint,
                )
                session.add(item)
                session.flush()
                refs[kind] = item.id
            finished = DubbingRender(
                run_id=run.id,
                sequence=sequence,
                run_revision=run.revision,
                report=report,
                artifacts=refs,
                mix=run.mix,
            )
            session.add(finished)
            session.flush()
            persisted.current_render_id = finished.id
            persisted.approved_render_id = None
            self._complete(session, claim, persisted, params)

    def _revalidate(self, claim, check, run, params):
        with self.queue.database.read() as session:
            render = require(session, DubbingRender, run.current_render_id)
            records = {
                kind: record_for(self.storage, session, run.project_id, artifact_id)
                for kind, artifact_id in render.artifacts.items()
            }
        check()
        video = self.storage.path(run.project_id, records["VIDEO"].relative_path)
        ffmpeg(
            self.settings,
            ["-xerror", *local_input(video), "-map", "0:v:0", "-map", "0:a", "-f", "null", "-"],
            "DUBBING_VIDEO_DECODE_FAILED",
            check,
        )
        with self.queue.database.write() as session:
            self._complete(session, claim, require(session, DubbingRun, run.id), params)
