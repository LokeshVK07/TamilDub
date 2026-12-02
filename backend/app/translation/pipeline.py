import re

from sqlalchemy import select

from app.core.errors import AppError
from app.models import Project
from app.repositories import require
from app.translation.budget import MeteredProvider
from app.translation.config import CONTEXT_FAN_IN
from app.translation.exports import publish
from app.translation.linguistics import (
    INSTRUCTIONS,
    SECURITY,
    clean_text,
    factual_issues,
    issue,
    profile_rules,
    validate_ids,
)
from app.translation.models import TranslationSegment
from app.translation.provider import OpenAIProvider
from app.translation.schemas import BackTranslationBatch, Context, DraftBatch, Verification
from app.translation.service import batches, ordered_rows, require_run, selected_cues
from app.translation.source import PROMPT_VERSION, dependency_state, term_key


def compact_source(cue):
    return {
        "segment_id": cue["id"],
        "text": cue["source_text"],
        "speaker": cue["speaker_id"],
        "available_ms": cue["end_ms"] - cue["start_ms"],
    }


def preserve_draft(raw):
    value = raw.model_dump(mode="json")
    for field in ("tamil_text", "speech_text", "subtitle_text"):
        value[field] = clean_text(value[field])
    value["emotion"] = value["emotion"][:80] if value["emotion"] else None
    value["pronunciation_hints"] = [
        {key: text[:160] for key, text in hint.items()}
        for hint in value["pronunciation_hints"][:12]
        if hint["term"].strip() and hint["spoken_as"].strip()
    ]
    return value


def _merge_context_terms(context, curated):
    terms = {term_key(item["english"]): item for item in curated}
    for term in context["terms"]:
        key = term_key(term["english"])
        if key and term["tamil"].strip() and key not in terms:
            terms[key] = {**term, "locked": False, "origin": "suggested"}
    return list(terms.values())


def compact_context(context):
    return {
        "summary": context.summary[:1100],
        "audience": context.audience[:150],
        "tone": context.tone[:150],
        "recurring_entities": [value[:80] for value in context.recurring_entities[:18]],
        "ambiguities": [value[:160] for value in context.ambiguities[:12]],
        "terms": [
            {key: str(val)[:160] for key, val in item.model_dump().items()}
            for item in context.terms[:20]
        ],
    }


def glossary_for(cues, glossary):
    combined = "\n".join(cue["source_text"] for cue in cues)
    matching = [
        {
            key: value
            for key, value in term.items()
            if key in {"english", "tamil", "pronunciation", "locked", "origin"}
        }
        for term in glossary
        if re.search(r"(?<!\w)" + re.escape(term["english"]) + r"(?!\w)", combined, re.I)
    ]
    return matching[:32]


def active_severity(issues, minimum=("major", "critical")):
    return any(item["severity"] in minimum and not item["resolved"] for item in issues)


class TranslationPipeline:
    def __init__(self, queue, storage, provider=None):
        self.queue, self.storage = queue, storage
        self.settings = queue.settings
        self.provider = MeteredProvider(
            queue, provider if provider is not None else OpenAIProvider(self.settings)
        )

    def run(self, claim, check):
        queue = self.queue
        with queue.database.read() as session:
            job = queue.owned(session, claim)
            state = job.checkpoint_json
            run = require_run(session, state["run_id"])
            operation = state["operation"]
            if run.prompt_version != PROMPT_VERSION:
                raise AppError(
                    "TRANSLATION_CONFIGURATION_CHANGED",
                    "This job uses an older translation prompt. Start a fresh run.",
                    409,
                )
            if dependency_state(session, self.storage, run, verify_source=True) == "source_changed":
                raise AppError(
                    "SOURCE_VERSION_STALE",
                    "The approved English source changed before this job ran.",
                    409,
                )
            existing = {row.source_id: row.draft for row in ordered_rows(session, run.id)}
        check()
        source = run.source["segments"]
        selected = selected_cues(run.source, state["segment_ids"])
        groups = batches(selected, self.settings.translation_batch_target_segments)
        mode = run.profile["quality_mode"]
        context = (
            run.context if operation != "generate" else self._context(claim, run, source, check)
        )
        if not context:
            raise AppError("TRANSLATION_INCOMPLETE", "Translation context is missing.", 409)
        glossary = context["effective_glossary"]
        context_summary = {
            key: value
            for key, value in context.items()
            if key not in {"effective_glossary", "terms"}
        }
        final = dict(existing)
        for index, group in enumerate(groups):
            progress = 12 + 60 * index // len(groups)
            base = self._payload(
                run, group, source, context_summary, glossary, state["instructions"]
            )
            if operation == "revalidate":
                candidates = {cue["id"]: final[cue["id"]] for cue in group}
            else:
                candidates = self._draft(claim, run, "translate", group, base, progress, check)
                if mode != "standard":
                    candidates = self._draft(
                        claim,
                        run,
                        "localize",
                        group,
                        {**base, "drafts": candidates},
                        progress,
                        check,
                    )
            findings = self._verify(
                claim, run, "verify", group, {**base, "drafts": candidates}, progress, check
            )
            notes = self._issues(group, candidates, glossary, findings)
            counts = {cue["id"]: 0 for cue in group}
            if operation != "revalidate":
                candidates, notes, causes = self._correct(
                    claim, run, group, base, glossary, candidates, notes, counts, progress, check
                )
                counts.update(causes)
            if mode == "maximum":
                risky = [
                    cue
                    for cue in group
                    if active_severity(notes[cue["id"]], ("major", "critical", "minor"))
                ]
                if risky:
                    risky_ids = [cue["id"] for cue in risky]

                    def check_back(response):
                        validate_ids([item.segment_id for item in response.segments], risky_ids)
                        return {
                            item.segment_id: clean_text(item.english) for item in response.segments
                        }

                    back = self._call(
                        claim,
                        run,
                        "backtranslate",
                        {key: candidates[key] for key in risky_ids},
                        BackTranslationBatch,
                        check_back,
                        progress,
                        check,
                    )
                    review = self._verify(
                        claim,
                        run,
                        "verify",
                        risky,
                        {
                            **base,
                            "requested": [compact_source(cue) for cue in risky],
                            "drafts": {key: candidates[key] for key in risky_ids},
                            "back_translation": back,
                        },
                        progress,
                        check,
                    )
                    for row in review:
                        self._add_findings(notes, [row], "back_translation_review")
            self._save_batch(claim, run, group, candidates, notes, counts, operation)
            final.update(candidates)
            queue.update(claim, "translation_batch_saved", 12 + 60 * (index + 1) // len(groups))

        if mode != "standard":
            self._consistency(
                claim, run, groups, source, glossary, context_summary, final, operation, check
            )
        check()
        queue.update(claim, "translation_exporting", 96)
        with queue.database.write() as session:
            job = queue.owned(session, claim)
            persisted = require_run(session, run.id)
            rows = ordered_rows(session, run.id)
            if [row.source_id for row in rows] != [cue["id"] for cue in source]:
                raise AppError(
                    "INCOMPLETE_TRANSLATION_BATCH", "The translation is missing source cues.", 409
                )
            current = (
                dependency_state(session, self.storage, persisted, verify_source=True) == "current"
            )
            publish(
                session,
                self.storage,
                persisted,
                rows,
                dependency="current" if current else "source_or_glossary_changed",
            )
            queue.owned(session, claim)
            project = require(session, Project, run.project_id)
            queue.complete(session, job, project, project.status)

    def _context(self, claim, run, source, check):
        groups = batches(source, 48, max_bytes=8500)
        sections = [
            self._call(
                claim,
                run,
                "context",
                {
                    "section": index + 1,
                    "sections": len(groups),
                    "dialogue": [compact_source(cue) for cue in group],
                },
                Context,
                compact_context,
                4 + 6 * index // len(groups),
                check,
            )
            for index, group in enumerate(groups)
        ]
        level = sections
        while len(level) > 1:
            next_level = []
            for position in range(0, len(level), CONTEXT_FAN_IN):
                chunk = level[position : position + CONTEXT_FAN_IN]
                summaries = [
                    {key: value for key, value in section.items() if key != "terms"}
                    for section in chunk
                ]
                if len(chunk) == 1:
                    next_level.extend(chunk)
                else:
                    next_level.append(
                        self._call(
                            claim,
                            run,
                            "context",
                            {"section_contexts": summaries},
                            Context,
                            compact_context,
                            11,
                            check,
                        )
                    )
            level = next_level
        unified = level[0]
        merged = [*unified["terms"], *(term for section in sections for term in section["terms"])]
        unified = {
            **unified,
            "terms": list({term_key(term["english"]): term for term in reversed(merged)}.values())[
                :64
            ],
        }
        unified["effective_glossary"] = _merge_context_terms(unified, run.glossary)
        with self.queue.database.write() as session:
            self.queue.owned(session, claim)
            require_run(session, run.id).context = unified
        return unified

    def _payload(self, run, group, source, context, glossary, directions=""):
        window = self.settings.translation_context_neighbor_segments
        first, last = group[0]["segment_index"], group[-1]["segment_index"]
        selected = {cue["id"] for cue in group}
        nearby = [
            cue
            for cue in source[max(first - window, 0) : last + window + 1]
            if cue["id"] not in selected
        ]
        # A disjoint selective operation can span the whole transcript. Keep only the closest context.
        nearby = sorted(
            nearby,
            key=lambda cue: min(
                abs(cue["segment_index"] - item["segment_index"]) for item in group
            ),
        )[: window * 2]
        return {
            "profile": run.profile,
            "context": context,
            "requested": [compact_source(cue) for cue in group],
            "neighboring_dialogue": [
                {**compact_source(cue), "text": cue["source_text"][:700]} for cue in nearby
            ],
            "glossary": glossary_for(group, glossary),
            "user_refinement_preferences": directions,
        }

    def _call(self, claim, run, stage, data, schema, validate, progress, check):
        self.queue.update(claim, "translation_" + stage, progress)
        instructions = " ".join([SECURITY, INSTRUCTIONS[stage], *profile_rules(run.profile)])
        return self.provider.complete(
            claim, run, stage, instructions, data, schema, validate, check
        )

    def _draft(self, claim, run, stage, group, data, progress, check):
        expected = [cue["id"] for cue in group]

        def validate(result):
            validate_ids([value.segment_id for value in result.segments], expected)
            return {value.segment_id: preserve_draft(value) for value in result.segments}

        return self._call(claim, run, stage, data, DraftBatch, validate, progress, check)

    def _verify(self, claim, run, stage, group, data, progress, check):
        expected = [cue["id"] for cue in group]

        def validate(result):
            validate_ids(result.checked_ids, expected)
            if any(item.segment_id not in expected for item in result.findings) or len(
                result.findings
            ) > 6 * len(expected):
                raise AppError(
                    "INVALID_TRANSLATION_RESPONSE",
                    "Verification referenced an unexpected cue or too many findings.",
                    422,
                    True,
                )
            return result.findings

        return self._call(claim, run, stage, data, Verification, validate, progress, check)

    @staticmethod
    def _add_findings(notes, findings, origin):
        for value in findings:
            record = issue(value.code, value.severity, clean_text(value.explanation, 900), origin)
            if record not in notes[value.segment_id]:
                notes[value.segment_id].append(record)

    def _issues(self, group, drafts, glossary, findings):
        notes = {cue["id"]: factual_issues(cue, drafts[cue["id"]], glossary) for cue in group}
        self._add_findings(notes, findings, "semantic_review")
        return notes

    def _correct(self, claim, run, group, base, glossary, drafts, notes, counts, progress, check):
        maximum = self.settings.translation_max_correction_rounds
        for _ in range(maximum):
            candidates = [
                cue
                for cue in group
                if active_severity(notes[cue["id"]]) and counts[cue["id"]] < maximum
            ]
            if not candidates:
                break
            ids = [cue["id"] for cue in candidates]
            details = {
                **base,
                "requested": [compact_source(cue) for cue in candidates],
                "drafts": {key: drafts[key] for key in ids},
                "findings": {key: notes[key] for key in ids},
            }
            fixed = self._draft(claim, run, "correct", candidates, details, progress, check)
            verification = self._verify(
                claim, run, "verify", candidates, {**details, "drafts": fixed}, progress, check
            )
            corrected = self._issues(candidates, fixed, glossary, verification)
            for key in ids:
                counts[key] += 1
                if severity_rank(corrected[key]) <= severity_rank(notes[key]):
                    drafts[key], notes[key] = fixed[key], corrected[key]
        return drafts, notes, counts

    def _save_batch(self, claim, run, group, drafts, notes, counts, operation):
        with self.queue.database.write() as session:
            self.queue.owned(session, claim)
            persisted = require_run(session, run.id)
            current = {
                row.source_id: row
                for row in session.scalars(
                    select(TranslationSegment).where(
                        TranslationSegment.run_id == run.id,
                        TranslationSegment.source_id.in_([cue["id"] for cue in group]),
                    )
                )
            }
            for cue in group:
                key = cue["id"]
                row = current.get(key)
                values = {
                    "draft": drafts[key],
                    "issues": notes[key],
                    "verified": True,
                    "reviewed": False,
                }
                if row is not None:
                    if any(getattr(row, field) != value for field, value in values.items()):
                        row.revision += 1
                    row.corrections = max(row.corrections, counts[key])
                    if operation == "regenerate":
                        row.edited = False
                    for field, value in values.items():
                        setattr(row, field, value)
                else:
                    session.add(
                        TranslationSegment(
                            run_id=run.id,
                            source_id=key,
                            position=cue["segment_index"],
                            corrections=counts[key],
                            **values,
                        )
                    )
            persisted.state = "partial"
            persisted.approved_revision = persisted.approved_at = None

    def _consistency(self, claim, run, groups, source, glossary, context, final, operation, check):
        for index, group in enumerate(groups):
            base = self._payload(run, group, source, context, glossary)
            ids = {cue["id"] for cue in group}
            anchors = [cue for cue in source if cue["id"] not in ids and cue["id"] in final]
            anchors.sort(
                key=lambda cue: min(
                    abs(cue["segment_index"] - item["segment_index"]) for item in group
                )
            )
            # Include previous occurrences of recurring glossary terms alongside local anchors.
            relevant = base["glossary"]
            recurring = [
                cue
                for cue in anchors
                if any(
                    term["english"].casefold() in cue["source_text"].casefold() for term in relevant
                )
            ]
            refs = list({cue["id"]: cue for cue in [*anchors[:4], *recurring[:6]]}.values())
            local_drafts = {cue["id"]: final[cue["id"]] for cue in group}
            progress = 73 + 20 * index // len(groups)
            findings = self._verify(
                claim,
                run,
                "consistency",
                group,
                {
                    **base,
                    "drafts": local_drafts,
                    "cross_segment_references": [
                        {
                            "english": cue["source_text"][:500],
                            "tamil": final[cue["id"]]["tamil_text"][:500],
                        }
                        for cue in refs
                    ],
                },
                progress,
                check,
            )
            if findings:
                with self.queue.database.read() as session:
                    rows = {
                        row.source_id: row
                        for row in ordered_rows(session, run.id)
                        if row.source_id in ids
                    }
                    notes = {key: rows[key].issues for key in ids}
                    counts = {key: rows[key].corrections for key in ids}
                self._add_findings(notes, findings, "consistency")
                if operation != "revalidate":
                    local_drafts, notes, counts = self._correct(
                        claim,
                        run,
                        group,
                        base,
                        glossary,
                        local_drafts,
                        notes,
                        counts,
                        progress,
                        check,
                    )
                self._save_batch(claim, run, group, local_drafts, notes, counts, operation)
                final.update(local_drafts)
            self.queue.update(
                claim, "translation_consistency_checked", 73 + 20 * (index + 1) // len(groups)
            )


def severity_rank(notes):
    return tuple(
        sum(item["severity"] == severity for item in notes)
        for severity in ("critical", "major", "minor")
    )


class Dispatch:
    def __init__(self, queue, transcription, translation, dubbing=None):
        self.queue, self.transcription, self.translation = queue, transcription, translation
        self.dubbing = dubbing

    def run(self, claim, check):
        with self.queue.database.read() as session:
            job_type = self.queue.owned(session, claim).job_type
        if job_type == "transcription":
            self.transcription.run(claim, check)
        elif job_type == "translation":
            self.translation.run(claim, check)
        elif job_type == "dubbing" and self.dubbing is not None:
            self.dubbing.run(claim, check)
        else:
            raise AppError(
                "UNSUPPORTED_JOB_TYPE", "The worker does not support this job type.", 409
            )
