from datetime import UTC, datetime
from textwrap import wrap

from app.services.storage import atomic_write, json_bytes
from app.services.transcript import fingerprint as text_fingerprint
from app.services.transcript import timestamp
from app.translation.budget import usage_summary
from app.translation.linguistics import summarize_issues, timing
from app.translation.models import ApiUsage, TranslationRevision
from app.translation.schemas import DubbingScript


def segment_data(row, source):
    return {
        "id": row.id,
        "source": source,
        "position": row.position,
        "revision": row.revision,
        "draft": row.draft,
        "issues": row.issues,
        "automatically_verified": row.verified,
        "human_reviewed": row.reviewed,
        "edited": row.edited,
        "corrections": row.corrections,
        "timing": timing(source, row.draft["speech_text"]),
    }


def _cue(text, vtt=False):
    value = " ".join(text.split()).replace("-->", "→")
    value = "\n".join(wrap(value, 44, break_long_words=False, break_on_hyphens=False))
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") if vtt else value


def subtitles(rows, vtt=False, bilingual=False):
    blocks = []
    separator = "." if vtt else ","
    for position, item in enumerate(rows, 1):
        source, draft = item["source"], item["draft"]
        header = f"{timestamp(source['start_ms'], separator)} --> {timestamp(source['end_ms'], separator)}"
        text = _cue(draft["subtitle_text"], vtt)
        if bilingual:
            text += "\n" + _cue(source["source_text"], vtt)
        blocks.append(f"{header}\n{text}" if vtt else f"{position}\n{header}\n{text}")
    return ("WEBVTT\n\n" if vtt else "") + "\n\n".join(blocks) + "\n"


def quality_report(run, rows, usage, dependency, approval):
    data = [segment_data(row, run.source["segments"][row.position]) for row in rows]
    counts = summarize_issues(rows)
    return {
        "project_id": run.project_id,
        "translation_run_id": run.id,
        "source_transcript_version": run.source_version,
        "translation_revision": run.revision,
        "prompt_version": run.prompt_version,
        "models": run.model_config["models"],
        "localization": run.profile,
        "source_segments": len(run.source["segments"]),
        "translated_segments": len(rows),
        "semantically_checked_segments": sum(row.verified for row in rows),
        "automatically_verified_segments": sum(
            row.verified
            and not any(
                item["severity"] in {"major", "critical"} and not item["resolved"]
                for item in row.issues
            )
            for row in rows
        ),
        "unchecked_segments": sum(not row.verified for row in rows),
        "reviewed_segments": sum(row.reviewed for row in rows),
        "human_edited_segments": sum(row.edited for row in rows),
        "automatically_corrected_segments": sum(row.corrections > 0 for row in rows),
        "flagged_segments": sum(any(not issue["resolved"] for issue in row.issues) for row in rows),
        "critical_issues": counts["critical"],
        "major_issues": counts["major"],
        "minor_issues": counts["minor"],
        "glossary_conflicts": sum(
            item["code"] == "GLOSSARY_CONFLICT" and not item["resolved"]
            for row in rows
            for item in row.issues
        ),
        "timing_risks": sum(row["timing"]["status"] == "possible_overrun" for row in data),
        "missing_segments": len(run.source["segments"]) - len(rows),
        "unexpected_segments": 0,
        "dependency_status": dependency,
        "approval_status": approval,
        "api_usage": {key: value for key, value in usage.items() if key != "request_details"},
        "generated_at": datetime.now(UTC).isoformat(),
    }


def dubbing_script(run, rows, approval="approved"):
    segments = []
    for row in rows:
        source, draft = row["source"], row["draft"]
        segments.append(
            {
                "segment_id": source["id"],
                "translation_segment_id": row["id"],
                "segment_index": source["segment_index"],
                "source_segment_revision": source["revision"],
                "translation_segment_revision": row["revision"],
                "source_text_fingerprint": source["source_text_fingerprint"],
                "translation_text_fingerprint": text_fingerprint(draft["tamil_text"]),
                "start_ms": source["start_ms"],
                "end_ms": source["end_ms"],
                "available_duration_ms": source["end_ms"] - source["start_ms"],
                "source_text": source["source_text"],
                "tamil_text": draft["tamil_text"],
                "subtitle_text": draft["subtitle_text"],
                "speech_text": draft["speech_text"],
                "speaker_id": source["speaker_id"],
                "emotion": draft["emotion"],
                "speaking_style": run.profile["localization_style"],
                "pronunciation_hints": draft["pronunciation_hints"],
                "timing": row["timing"],
                "verification": {
                    "status": "human_approved" if approval == "approved" else "auto_authorized",
                    "unresolved_critical_issues": 0,
                },
            }
        )
    value = DubbingScript.model_validate(
        {
            "schema_version": 1,
            "project_id": run.project_id,
            "translation_run_id": run.id,
            "source_language": "en",
            "target_language": "ta",
            "source_transcript_version": run.source_version,
            "source_transcript_fingerprint": run.source_fingerprint,
            "translation_version": run.sequence,
            "approved_translation_revision": run.revision,
            "approval_status": approval,
            "duration_ms": run.source["duration_ms"],
            "timeline": run.source["timeline"],
            "localization": run.profile,
            "glossary_fingerprint": run.glossary_fingerprint,
            "segments": segments,
        }
    )
    return value.model_dump(mode="json")


def publish(session, storage, run, rows, approved=False, dependency="current", *, automatic=False):
    run.revision += 1
    approval = "approved" if approved else "auto_authorized" if automatic else "draft"
    run.state = approval
    run.approved_revision = run.revision if approved else None
    run.approved_at = datetime.now(UTC).timestamp() if approved else None
    bilingual = [segment_data(row, run.source["segments"][row.position]) for row in rows]
    snapshot = {
        "schema_version": 1,
        "project_id": run.project_id,
        "translation_run_id": run.id,
        "source_transcript_version": run.source_version,
        "source_transcript_fingerprint": run.source_fingerprint,
        "translation_version": run.sequence,
        "translation_revision": run.revision,
        "approval_status": approval,
        "localization": run.profile,
        "glossary_fingerprint": run.glossary_fingerprint,
        "glossary": run.glossary,
        "timeline": run.source["timeline"],
        "segments": bilingual,
    }
    tamil = {
        **snapshot,
        "segments": [
            {
                **{key: item[key] for key in ("id", "revision", "draft", "issues", "timing")},
                **{
                    key: item["source"][key]
                    for key in ("segment_index", "start_ms", "end_ms", "speaker_id")
                },
            }
            for item in bilingual
        ],
    }
    usage = usage_summary(session, ApiUsage.run_id == run.id)
    quality = quality_report(run, rows, usage, dependency, approval)
    text = "\n".join(item["draft"]["tamil_text"] for item in bilingual) + "\n"
    paired = (
        "\n\n".join(
            item["source"]["source_text"] + "\n" + item["draft"]["tamil_text"] for item in bilingual
        )
        + "\n"
    )
    outputs = {
        "TAMIL_JSON": ("tamil_current.json", "application/json", json_bytes(tamil)),
        "TAMIL_TXT": ("tamil.txt", "text/plain", text.encode()),
        "BILINGUAL_TXT": ("bilingual.txt", "text/plain", paired.encode()),
        "BILINGUAL_JSON": ("bilingual.json", "application/json", json_bytes(snapshot)),
        "TAMIL_SRT": ("tamil.srt", "application/x-subrip", subtitles(bilingual).encode()),
        "TAMIL_VTT": ("tamil.vtt", "text/vtt", subtitles(bilingual, vtt=True).encode()),
        "BILINGUAL_SRT": (
            "bilingual.srt",
            "application/x-subrip",
            subtitles(bilingual, bilingual=True).encode(),
        ),
        "QUALITY_REPORT": ("translation_report.json", "application/json", json_bytes(quality)),
        "TIMING_REPORT": (
            "timing_report.json",
            "application/json",
            json_bytes([{"segment_id": row["source"]["id"], **row["timing"]} for row in bilingual]),
        ),
        "USAGE_SUMMARY": ("api_usage_summary.json", "application/json", json_bytes(usage)),
    }
    if approved:
        outputs["APPROVED_TAMIL_JSON"] = (
            "tamil_approved.json",
            "application/json",
            json_bytes(tamil),
        )
    if approved or automatic:
        outputs["DUBBING_SCRIPT"] = (
            "dubbing_script.json",
            "application/json",
            json_bytes(dubbing_script(run, bilingual, approval)),
        )
    storage.space(sum(len(payload) for _, _, payload in outputs.values()))
    records = {}
    for kind, (filename, media_type, payload) in outputs.items():
        relative = f"translations/{run.id}/revisions/{run.revision}/{filename}"
        path = storage.path(run.project_id, relative)
        atomic_write(path, payload)
        record = storage.artifact(
            run.project_id,
            f"TRANSLATION_{run.id}_{kind}",
            path,
            media_type,
            run.revision,
            run.source_fingerprint,
        )
        session.add(record)
        session.flush()
        records[kind] = {"id": record.id, "filename": filename, "checksum": record.checksum}
    session.add(
        TranslationRevision(
            run_id=run.id,
            revision=run.revision,
            approval=approval,
            snapshot=snapshot,
            exports=records,
        )
    )
