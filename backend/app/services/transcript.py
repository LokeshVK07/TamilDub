import hashlib
import re
from pathlib import Path
from uuid import UUID, uuid5

from app.core.errors import AppError
from app.models import ProjectState, ReviewState
from app.repositories import put_artifact
from app.services.storage import atomic_write, json_bytes

DIALOGUE = {
    ProjectState.NEEDS_REVIEW,
    ProjectState.TRANSCRIPT_READY,
    ProjectState.TRANSCRIPT_APPROVED,
}


def fingerprint(value):
    if not isinstance(value, str):
        value = json_bytes(value).decode()
    return hashlib.sha256(value.encode()).hexdigest()


def timestamp(ms, separator="."):
    seconds, millis = divmod(ms, 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{millis:03}"


def subtitles(rows, vtt):
    blocks = []
    for index, row in enumerate(rows, 1):
        point = "." if vtt else ","
        timing = f"{timestamp(row.start_ms, point)} --> {timestamp(row.end_ms, point)}"
        text = " ".join(row.source_text.split()).replace("-->", "→")
        if vtt:
            text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        blocks.append(f"{timing}\n{text}" if vtt else f"{index}\n{timing}\n{text}")
    return ("WEBVTT\n\n" if vtt else "") + "\n\n".join(blocks) + "\n"


def split_dialogue(row):
    words = row["words"]
    same_text = " ".join("".join(w["text"] for w in words).split()) == " ".join(row["text"].split())
    if (
        row["end"] - row["start"] <= 12
        or not same_text
        or any(w["start"] is None or w["end"] is None or w["start"] >= w["end"] for w in words)
    ):
        yield row
        return
    start = 0
    for end in range(1, len(words)):
        part = words[start:end]
        duration = part[-1]["end"] - part[0]["start"]
        pause = words[end]["start"] - part[-1]["end"]
        if (
            duration >= 10
            or duration >= 3
            and (part[-1]["text"].strip().endswith((".", "?", "!")) or pause > 0.8)
        ):
            yield {
                **row,
                "start": row["start"] if start == 0 else part[0]["start"],
                "end": part[-1]["end"],
                "text": "".join(w["text"] for w in part),
                "words": part,
            }
            start = end
    part = words[start:]
    yield {
        **row,
        "start": row["start"] if start == 0 else part[0]["start"],
        "text": "".join(w["text"] for w in part),
        "words": part,
    }


def build_segments(settings, raw, metadata, job_id):
    valid = []
    invalid, empty = 0, 0
    offset, duration = metadata["audio_offset_ms"], metadata["duration_ms"]
    for raw_index, row in enumerate(raw["segments"]):
        if not row["text"].strip():
            empty += 1
            continue
        if (
            row["start"] is None
            or row["end"] is None
            or row["start"] < 0
            or row["end"] <= row["start"]
        ):
            invalid += 1
            continue
        for split_index, part in enumerate(split_dialogue(row)):
            start, end = (round(part[key] * 1000) + offset for key in ("start", "end"))
            if start >= duration or end <= 0 or end <= start:
                invalid += 1
                continue
            flags = []
            if start < 0 or end > duration:
                flags.append("TIMESTAMP_OUT_OF_BOUNDS")
                start, end = max(start, 0), min(end, duration)
            words = []
            for word in part["words"]:
                if word["start"] is None or word["end"] is None:
                    continue
                a, b = (round(word[key] * 1000) + offset for key in ("start", "end"))
                if 0 <= a < b <= duration:
                    words.append(
                        {
                            "start_ms": a,
                            "end_ms": b,
                            "text": word["text"],
                            "probability": word["probability"],
                        }
                    )
            if any(
                w["probability"] is not None
                and w["probability"] < settings.quality_word_probability
                for w in words
            ):
                flags.append("LOW_WORD_PROBABILITY")
            if not words and settings.whisper_word_timestamps:
                flags.append("MISSING_WORD_TIMESTAMPS")
            for key, predicate, flag in (
                ("avg_logprob", lambda x: x < settings.quality_avg_logprob, "LOW_AVERAGE_LOGPROB"),
                (
                    "no_speech_prob",
                    lambda x: x > settings.quality_no_speech_probability,
                    "HIGH_NO_SPEECH_PROBABILITY",
                ),
                (
                    "compression_ratio",
                    lambda x: x > settings.quality_compression_ratio,
                    "HIGH_COMPRESSION_RATIO",
                ),
            ):
                if part[key] is not None and predicate(part[key]):
                    flags.append(flag)
            if (end - start) / 1000 > settings.quality_long_segment_seconds:
                flags.append("LONG_SEGMENT")
            if not metadata["offset_verified"]:
                flags.append("AUDIO_TIMELINE_MISMATCH")
            selected = metadata["selected_audio_stream"]
            tag = next(
                (
                    s["tags"].get("language", "").lower()
                    for s in metadata["audio_streams"]
                    if s["index"] == selected
                ),
                "",
            )
            if tag not in {"", "en", "eng", "und", "mul", "zxx"}:
                flags.append("SUSPECTED_NON_ENGLISH")
            text = part["text"].strip()
            valid.append(
                {
                    "id": str(uuid5(UUID(job_id), f"{raw_index}:{split_index}")),
                    "start_ms": start,
                    "end_ms": end,
                    "original_text": part["text"],
                    "source_text": text,
                    "avg_logprob": part["avg_logprob"],
                    "no_speech_prob": part["no_speech_prob"],
                    "compression_ratio": part["compression_ratio"],
                    "words_json": words,
                    "raw_indices": [raw_index],
                    "quality_flags": flags,
                }
            )
    reordered = [row["start_ms"] for row in valid] != sorted(row["start_ms"] for row in valid)
    valid.sort(key=lambda row: row["start_ms"])
    overlap, high_water, coverage = 0, 0, 0
    for index, row in enumerate(valid):
        row["segment_index"] = index
        previous = valid[index - 1] if index else None
        if row["start_ms"] < high_water:
            row["quality_flags"].append("OVERLAPPING_SEGMENTS")
            overlap += 1
        if previous and _repeated_text(row["source_text"], previous["source_text"]):
            row["quality_flags"].append("SUSPICIOUS_REPETITION")
        if reordered:
            row["quality_flags"].append("ASR_TIMESTAMPS_REORDERED")
        coverage += max(0, row["end_ms"] - max(high_water, row["start_ms"]))
        high_water = max(high_water, row["end_ms"])
    voice = raw.get("voice_activity_duration_seconds")
    warning = []
    if invalid:
        warning.append("INVALID_ASR_TIMESTAMPS")
        for row in valid[:1]:
            row["quality_flags"].append("INVALID_ASR_TIMESTAMPS")
    if voice and voice - coverage / 1000 > max(3, voice * 0.4):
        warning.append("POSSIBLE_MISSING_SPEECH")
        if valid:
            valid[0]["quality_flags"].append("POSSIBLE_MISSING_SPEECH")
    if invalid and not valid and raw["segments"]:
        raise AppError(
            "INVALID_TRANSCRIPT",
            "The recogniser returned dialogue with unusable timestamps.",
            422,
            True,
        )
    return valid, {
        "model": raw["model"],
        "empty_segment_count": empty,
        "invalid_timestamp_count": invalid,
        "overlap_count": overlap,
        "voice_activity_duration_seconds": voice,
        "global_warnings": warning,
    }


def _repeated_text(current, previous):
    def normalise(text):
        return re.sub(r"[^\w ]", "", text.lower()).strip()

    first, second = normalise(current), normalise(previous)
    return len(first.split()) >= 3 and first == second


def segment_data(row, approved=False):
    return {
        "id": row.id,
        "segment_index": row.segment_index,
        "revision": row.revision,
        "start_ms": row.start_ms,
        "end_ms": row.end_ms,
        "original_text": row.original_text,
        "source_text": row.source_text,
        "speaker_id": row.speaker_id,
        "review_status": "approved"
        if approved
        else ("reviewed" if row.review_status == ReviewState.APPROVED else row.review_status.value),
        "quality_flags": row.quality_flags,
        "source_text_fingerprint": fingerprint(row.source_text),
        "words": row.words_json,
        "word_timing_origin": "asr",
        "raw_segment_indices": row.raw_indices,
        "diagnostics": {
            "avg_logprob": row.avg_logprob,
            "no_speech_prob": row.no_speech_prob,
            "compression_ratio": row.compression_ratio,
        },
    }


def state_for(rows):
    return (
        ProjectState.NEEDS_REVIEW
        if any(row.quality_flags and row.review_status == ReviewState.PENDING for row in rows)
        else ProjectState.TRANSCRIPT_READY
    )


def export(session, storage, project, rows, quality, generated_at):
    version = project.transcript_version
    approved = project.approved_transcript_version == version
    review_required = state_for(rows) == ProjectState.NEEDS_REVIEW
    contract = {
        "schema_version": 1,
        "project_id": project.id,
        "source_language": "en",
        "target_language": "ta",
        "transcript_version": version,
        "approval_status": "approved" if approved else "unapproved",
        "duration_ms": project.duration_ms,
        "timeline": {"unit": "milliseconds", "origin": "video_start"},
        "segments": [segment_data(row, approved) for row in rows],
    }
    flagged = [row for row in rows if row.quality_flags]
    warning_count = sum(len(row.quality_flags) for row in flagged)
    report = {
        **quality,
        "schema_version": 1,
        "project_id": project.id,
        "transcript_version": version,
        "total_segments": len(rows),
        "flagged_segments": len(flagged),
        "speech_detected": bool(rows),
        "warning_counts_by_severity": {"warning": warning_count, "fatal": 0},
        "review_required": review_required,
        "approval_status": contract["approval_status"],
        "validation_result": "no_speech" if not rows else ("warnings" if flagged else "passed"),
        "warnings": [{"segment_id": row.id, "flags": row.quality_flags} for row in flagged],
        "generated_at": generated_at,
    }
    payloads = {
        "CURRENT_TRANSCRIPT": (
            "transcripts/english_current.json",
            "application/json",
            json_bytes(contract),
        ),
        "TRANSCRIPTION_REPORT": (
            "quality/transcription_report.json",
            "application/json",
            json_bytes(report),
        ),
    }
    if rows:
        payloads.update(
            {
                "TRANSCRIPT_TEXT": (
                    "transcripts/english.txt",
                    "text/plain",
                    ("\n".join(r.source_text for r in rows) + "\n").encode(),
                ),
                "ENGLISH_SRT": (
                    "subtitles/english.srt",
                    "application/x-subrip",
                    subtitles(rows, False).encode(),
                ),
                "ENGLISH_VTT": (
                    "subtitles/english.vtt",
                    "text/vtt",
                    subtitles(rows, True).encode(),
                ),
            }
        )
    if approved:
        payloads["REVIEWED_TRANSCRIPT"] = (
            "transcripts/english_reviewed.json",
            "application/json",
            json_bytes(contract),
        )
    for kind, (relative, media_type, content) in payloads.items():
        path = storage.path(
            project.id, f"{Path(relative).parent}/revisions/{version}/{Path(relative).name}"
        )
        storage.space(len(content))
        atomic_write(path, content)
        put_artifact(
            session,
            storage.artifact(project.id, kind, path, media_type, version, fingerprint(contract)),
        )
