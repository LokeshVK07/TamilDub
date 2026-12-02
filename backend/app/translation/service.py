import re
from contextlib import nullcontext

from sqlalchemy import delete, func, select

from app.core.errors import AppError
from app.models import Job, Project, ProjectState, now
from app.repositories import active_job, require
from app.services.projects import job_data
from app.translation.budget import available_daily, dollars, estimate_plan, micros, readiness
from app.translation.exports import publish, segment_data
from app.translation.linguistics import factual_issues, timing
from app.translation.models import (
    GlossaryTerm,
    TranslationEstimate,
    TranslationRun,
    TranslationSegment,
)
from app.translation.schemas import Profile
from app.translation.source import (
    PROMPT_VERSION,
    dependency_state,
    ensure_current,
    fingerprint,
    glossary_data,
    glossary_snapshot,
    load_source,
    term_key,
)

ESTIMATE_TTL = 20 * 60


def batches(cues, count, max_bytes=3500):
    result, group, size = [], [], 0
    for cue in cues:
        n = len(cue["source_text"].encode()) + 80
        if group and (len(group) >= count or size + n > max_bytes):
            result.append(group)
            group, size = [], 0
        group.append(cue)
        size += n
    return result + ([group] if group else [])


def ordered_rows(session, run_id):
    return list(
        session.scalars(
            select(TranslationSegment)
            .where(TranslationSegment.run_id == run_id)
            .order_by(TranslationSegment.position)
        )
    )


def require_run(session, run_id):
    row = session.get(TranslationRun, str(run_id))
    if row is None:
        raise AppError("TRANSLATION_NOT_FOUND", "Translation run not found.", 404)
    return row


def check_revision(run, revision):
    if run.revision != revision:
        raise AppError(
            "TRANSLATION_REVISION_CONFLICT",
            "Reload the latest translation before changing it.",
            409,
        )


def ensure_idle(session, project_id):
    if active_job(session, project_id):
        raise AppError(
            "TRANSLATION_ALREADY_RUNNING", "Wait for the active project job to finish.", 409
        )


def selected_cues(source, ids):
    target = {str(value) for value in ids}
    if len(target) != len(ids):
        raise AppError("INVALID_SEGMENT_SELECTION", "Select each cue only once.", 422)
    rows = [row for row in source["segments"] if not target or row["id"] in target]
    if not rows or target and len(rows) != len(target):
        raise AppError(
            "INVALID_SEGMENT_SELECTION", "The selected cues do not belong to this source.", 422
        )
    return rows


def run_data(session, storage, run):
    job = session.get(Job, run.latest_job_id) if run.latest_job_id else None
    dependency = dependency_state(
        session, storage, run, verify_source=run.state in {"approved", "auto_authorized"}
    )
    effective = run.state if dependency == "current" else "stale"
    return {
        "id": run.id,
        "project_id": run.project_id,
        "sequence": run.sequence,
        "source_version": run.source_version,
        "source_fingerprint": run.source_fingerprint,
        "revision": run.revision,
        "approved_revision": run.approved_revision if effective == "approved" else None,
        "approved_at": run.approved_at,
        "profile": run.profile,
        "status": effective,
        "dependency_status": dependency,
        "job": job_data(job) if job else None,
        "source_segment_count": len(run.source["segments"]),
        "cache_hits": job.checkpoint_json.get("cache_hits", 0) if job else 0,
        "run_glossary": (run.context or {}).get("effective_glossary", run.glossary),
    }


class Translations:
    def __init__(self, settings, database, storage):
        self.settings, self.database, self.storage = settings, database, storage

    def _dependencies(self, session, project_id, body, operation, run_id=None, *, automatic=False):
        if run_id:
            run = require_run(session, run_id)
            rebase = body.use_current_glossary
            if rebase:
                if (
                    operation != "regenerate"
                    or dependency_state(session, self.storage, run, verify_source=True)
                    != "glossary_changed"
                ):
                    raise AppError(
                        "GLOSSARY_REFRESH_UNAVAILABLE",
                        "This operation requires a changed glossary and the same approved English source.",
                        409,
                    )
            else:
                ensure_current(session, self.storage, run)
            check_revision(run, body.expected_revision)
            if run.revision < 1:
                raise AppError(
                    "TRANSLATION_INCOMPLETE",
                    "Complete a first translation before operating on selected cues.",
                    409,
                )
            source, glossary, profile = run.source, run.glossary, run.profile
            existing = {row.source_id for row in ordered_rows(session, run.id)}
            if (operation == "revalidate" or rebase) and len(existing) != len(source["segments"]):
                raise AppError(
                    "TRANSLATION_INCOMPLETE",
                    "Complete all translation segments before revalidation.",
                    409,
                )
            if (
                run.prompt_version != PROMPT_VERSION
                or run.model_config["models"] != self.settings.translation_models()
            ):
                raise AppError(
                    "TRANSLATION_CONFIGURATION_CHANGED",
                    "Create a new run to use the changed models or prompts.",
                    409,
                )
            if rebase:
                glossary = glossary_snapshot(session, project_id)
                previous = {term_key(term["english"]): term for term in run.glossary}
                current = {term_key(term["english"]): term for term in glossary}
                changed = [
                    key
                    for key in previous.keys() | current.keys()
                    if previous.get(key) != current.get(key)
                ]
                affected = {
                    cue["id"]
                    for cue in source["segments"]
                    if any(
                        re.search(
                            r"(?<!\w)" + re.escape(key) + r"(?!\w)", term_key(cue["source_text"])
                        )
                        for key in changed
                    )
                }
                chosen = [str(value) for value in body.segment_ids]
                if chosen and not affected.issubset(chosen):
                    raise AppError(
                        "GLOSSARY_REFRESH_INCOMPLETE",
                        "Regenerate all cues affected by the changed glossary, or clear the selection to include them automatically.",
                        409,
                    )
                cues = selected_cues(source, chosen or sorted(affected))
            else:
                cues = selected_cues(source, body.segment_ids)
            selection = [cue["id"] for cue in cues]
            instructions = body.instructions
        else:
            source = load_source(
                session,
                self.storage,
                project_id,
                body.source_transcript_version,
                automatic=automatic,
            )
            glossary = glossary_snapshot(session, project_id)
            profile = {key: getattr(body, key) for key in Profile.model_fields}
            cues, selection, instructions = source["segments"], [], ""
        count = len(batches(cues, self.settings.translation_batch_target_segments))
        context_count = len(batches(source["segments"], 48, max_bytes=8500))
        plan = estimate_plan(
            self.settings,
            profile["quality_mode"],
            count,
            context_count,
            operation,
            sum(len(row["source_text"].encode()) for row in cues),
        )
        limits = self.settings.model_dump(
            mode="json",
            include={
                "translation_max_input_tokens",
                "translation_max_output_tokens",
                "translation_max_requests",
                "translation_batch_target_segments",
                "translation_context_neighbor_segments",
                "translation_max_correction_rounds",
                "translation_max_request_retries",
                "translation_job_budget_usd",
                "translation_daily_budget_usd",
            },
        )
        identity = fingerprint(
            [
                source,
                glossary,
                profile,
                PROMPT_VERSION,
                operation,
                str(run_id) if run_id else None,
                getattr(body, "expected_revision", None),
                getattr(body, "use_current_glossary", False),
                selection,
                instructions,
                plan,
                limits,
            ]
        )
        return source, glossary, profile, selection, instructions, plan, identity

    def estimate(self, project_id, body, operation="generate", run_id=None, *, automatic=False):
        with self.database.write() as session:
            _, _, _, _, _, plan, identity = self._dependencies(
                session, project_id, body, operation, run_id, automatic=automatic
            )
            session.execute(
                delete(TranslationEstimate).where(
                    TranslationEstimate.project_id == project_id,
                    TranslationEstimate.expires_at <= now(),
                )
            )
            existing = session.scalar(
                select(TranslationEstimate)
                .where(
                    TranslationEstimate.project_id == project_id,
                    TranslationEstimate.fingerprint == identity,
                    TranslationEstimate.used.is_(False),
                    TranslationEstimate.expires_at > now(),
                )
                .limit(1)
            )
            if not existing:
                pending = session.scalar(
                    select(func.count())
                    .select_from(TranslationEstimate)
                    .where(
                        TranslationEstimate.project_id == project_id,
                        TranslationEstimate.used.is_(False),
                    )
                )
                if pending >= 100:
                    raise AppError(
                        "TRANSLATION_ESTIMATE_LIMIT",
                        "Wait for old unused estimates to expire.",
                        429,
                    )
                existing = TranslationEstimate(
                    project_id=project_id,
                    fingerprint=identity,
                    plan=plan,
                    expires_at=now() + ESTIMATE_TTL,
                )
                session.add(existing)
                session.flush()
            code = readiness(self.settings)
            available = min(
                micros(self.settings.translation_job_budget_usd),
                available_daily(session, self.settings),
            )
            upper = plan["upper_cost_micros"]
            return {
                "estimate_id": existing.id,
                "expires_at": existing.expires_at,
                "settings_fingerprint": identity,
                **{
                    key: val
                    for key, val in plan.items()
                    if key not in {"upper_cost_micros", "rates"}
                },
                "upper_estimated_cost_usd": dollars(upper) if upper is not None else None,
                "available_budget_usd": dollars(available),
                "blocker": code,
                "can_authorize": code is None
                and available > 0
                and plan["planned_requests"] <= self.settings.translation_max_requests,
                "maximum_request_limit": self.settings.translation_max_requests,
            }

    def start(
        self,
        project_id,
        body,
        consent,
        operation="generate",
        run_id=None,
        *,
        automatic=False,
        transaction=None,
    ):
        with (
            nullcontext(transaction) if transaction is not None else self.database.write()
        ) as session:
            project = require(session, Project, project_id)
            if project.status == ProjectState.DELETING:
                raise AppError("PROJECT_NOT_FOUND", "This project is being deleted.", 404)
            ensure_idle(session, project_id)
            code = readiness(self.settings)
            if code:
                raise AppError(
                    code,
                    "Check translation availability in the backend provider and budget settings.",
                    409,
                )
            source, glossary, profile, selection, instructions, plan, identity = self._dependencies(
                session, project_id, body, operation, run_id, automatic=automatic
            )
            estimate = session.get(TranslationEstimate, str(consent.estimate_id))
            if (
                not estimate
                or estimate.project_id != project_id
                or estimate.fingerprint != identity
                or estimate.used
                or estimate.expires_at <= now()
            ):
                raise AppError(
                    "TRANSLATION_ESTIMATE_STALE",
                    "Request a fresh estimate for these exact settings.",
                    409,
                )
            amount = micros(consent.approved_maximum_cost_usd)
            if (
                not consent.spend_confirmed
                or not consent.external_text_processing_confirmed
                or not amount
            ):
                raise AppError(
                    "TRANSLATION_BUDGET_REQUIRED",
                    "Confirm the spending cap and external text processing.",
                    409,
                )
            if plan["planned_requests"] > self.settings.translation_max_requests:
                raise AppError(
                    "TRANSLATION_REQUEST_LIMIT",
                    "This operation would exceed the configured request count.",
                    409,
                )
            if amount > micros(self.settings.translation_job_budget_usd):
                raise AppError(
                    "TRANSLATION_BUDGET_EXCEEDED",
                    "The confirmed amount exceeds the configured job cap.",
                    409,
                )
            if amount > available_daily(session, self.settings):
                raise AppError(
                    "DAILY_BUDGET_EXCEEDED",
                    "The confirmed amount exceeds the available UTC daily budget.",
                    409,
                )
            origin = require_run(session, run_id) if run_id else None
            rebase = bool(origin and getattr(body, "use_current_glossary", False))
            if origin and not rebase:
                run = origin
                if plan["rates"] != run.model_config["rates"]:
                    raise AppError(
                        "TRANSLATION_PRICING_CHANGED",
                        "Create a new run after a provider pricing change.",
                        409,
                    )
            else:
                max_sequence = session.scalar(
                    select(func.max(TranslationRun.sequence)).where(
                        TranslationRun.project_id == project_id
                    )
                )
                run = TranslationRun(
                    project_id=project_id,
                    sequence=(max_sequence or 0) + 1,
                    source_version=source["transcript_version"],
                    source_fingerprint=fingerprint(source),
                    source=source,
                    glossary_fingerprint=fingerprint(glossary),
                    glossary=glossary,
                    profile=profile,
                    model_config={
                        "models": plan["models"],
                        "rates": plan["rates"],
                        "pricing_version": plan["pricing_version"],
                    },
                    prompt_version=PROMPT_VERSION,
                )
                session.add(run)
                session.flush()
                if rebase:
                    context = origin.context or {}
                    curated = {term_key(item["english"]): item for item in glossary}
                    for item in context.get("terms", []):
                        if term_key(item["english"]) and item["tamil"]:
                            curated.setdefault(
                                term_key(item["english"]),
                                {**item, "locked": False, "origin": "suggested"},
                            )
                    run.context = {**context, "effective_glossary": list(curated.values())}
                    session.add_all(
                        [
                            TranslationSegment(
                                run_id=run.id,
                                source_id=row.source_id,
                                position=row.position,
                                draft=row.draft,
                                issues=row.issues,
                                verified=row.verified,
                                reviewed=row.reviewed,
                                edited=row.edited,
                                corrections=row.corrections,
                            )
                            for row in ordered_rows(session, origin.id)
                        ]
                    )
            job = Job(
                project_id=project_id,
                job_type="translation",
                max_retries=self.settings.max_job_retries,
                checkpoint_json={
                    "run_id": run.id,
                    "operation": operation,
                    "segment_ids": selection,
                    "instructions": instructions,
                    "authorised_micros": amount,
                    "estimate_id": estimate.id,
                },
            )
            session.add(job)
            session.flush()
            run.latest_job_id = job.id
            estimate.used = True
            return run_data(session, self.storage, run)

    def edit(self, segment_id, change):
        with self.database.write() as session:
            row = require(session, TranslationSegment, str(segment_id))
            run = require_run(session, row.run_id)
            ensure_idle(session, run.project_id)
            ensure_current(session, self.storage, run)
            if row.revision != change.expected_revision:
                raise AppError(
                    "TRANSLATION_REVISION_CONFLICT", "This cue changed. Reload before saving.", 409
                )
            source = run.source["segments"][row.position]
            if change.current_tamil_text is not None:
                from app.translation.linguistics import clean_text

                value = clean_text(change.current_tamil_text)
                if value == row.draft["tamil_text"]:
                    return segment_data(row, source)
                row.draft = {
                    **row.draft,
                    "tamil_text": value,
                    "speech_text": value,
                    "subtitle_text": value,
                    "pronunciation_hints": [],
                    "emotion": None,
                }
                row.verified, row.reviewed, row.edited = False, False, True
                row.issues = factual_issues(
                    source, row.draft, (run.context or {}).get("effective_glossary", run.glossary)
                )
            else:
                substantive = [
                    item
                    for item in row.issues
                    if not item["resolved"] and item["severity"] in {"major", "critical"}
                ]
                if change.reviewed and (
                    not row.verified or any(item["severity"] == "critical" for item in substantive)
                ):
                    raise AppError(
                        "TRANSLATION_NEEDS_REVIEW",
                        "Revalidate this cue and correct critical issues before review.",
                        409,
                    )
                if change.reviewed and substantive and not change.resolution_note.strip():
                    raise AppError(
                        "TRANSLATION_REVIEW_NOTE_REQUIRED",
                        "Document how the major finding was resolved.",
                        422,
                    )
                row.reviewed = change.reviewed
                row.issues = [
                    {
                        **item,
                        "resolved": bool(change.reviewed),
                        "resolution_note": change.resolution_note.strip()
                        if change.reviewed
                        else "",
                    }
                    if item["severity"] != "critical"
                    else item
                    for item in row.issues
                ]
            row.revision += 1
            rows = ordered_rows(session, run.id)
            if len(rows) != len(run.source["segments"]):
                raise AppError(
                    "TRANSLATION_INCOMPLETE", "Complete the first translation before editing.", 409
                )
            publish(session, self.storage, run, rows)
            return segment_data(row, source)

    def approve(self, run_id, revision, *, automatic=False, transaction=None):
        with (
            nullcontext(transaction) if transaction is not None else self.database.write()
        ) as session:
            run = require_run(session, run_id)
            ensure_idle(session, run.project_id)
            ensure_current(session, self.storage, run)
            check_revision(run, revision)
            if run.state == "approved" or automatic and run.state == "auto_authorized":
                return run_data(session, self.storage, run)
            rows = ordered_rows(session, run.id)
            source = run.source["segments"]
            if run.state not in {"draft", "auto_authorized"} or [row.source_id for row in rows] != [
                cue["id"] for cue in source
            ]:
                raise AppError(
                    "TRANSLATION_INCOMPLETE", "The translation must cover every source cue.", 409
                )
            blocking = (
                {"critical", "major", "minor"}
                if run.profile["quality_mode"] == "maximum"
                else {"critical", "major"}
            )
            for cue, row in zip(source, rows, strict=True):
                if not row.verified or any(
                    issue["severity"] in blocking and not issue["resolved"] for issue in row.issues
                ):
                    raise AppError(
                        "TRANSLATION_NEEDS_REVIEW",
                        "Revalidate edits and resolve the required review findings before approval.",
                        409,
                    )
                if (
                    timing(cue, row.draft["speech_text"])["status"] == "possible_overrun"
                    and not row.reviewed
                ):
                    raise AppError(
                        "TRANSLATION_NEEDS_REVIEW",
                        "Review cues flagged for possible speech overrun.",
                        409,
                    )
            publish(session, self.storage, run, rows, approved=not automatic, automatic=automatic)
            return run_data(session, self.storage, run)

    def save_term(self, project_id, body, term_id=None):
        with self.database.write() as session:
            project = require(session, Project, project_id)
            ensure_idle(session, project_id)
            if project.status == ProjectState.DELETING:
                raise AppError("PROJECT_NOT_FOUND", "This project is being deleted.", 404)
            key = term_key(body.english)
            existing = session.scalar(
                select(GlossaryTerm).where(
                    GlossaryTerm.project_id == project_id, GlossaryTerm.source_key == key
                )
            )
            if existing and existing.id != term_id:
                raise AppError(
                    "GLOSSARY_CONFLICT", "A glossary entry already uses this English term.", 409
                )
            limit = session.scalar(
                select(func.count())
                .select_from(GlossaryTerm)
                .where(GlossaryTerm.project_id == project_id)
            )
            if not term_id and limit >= 100:
                raise AppError(
                    "GLOSSARY_LIMIT", "The project glossary is limited to 100 terms.", 422
                )
            row = (
                require(session, GlossaryTerm, term_id)
                if term_id
                else GlossaryTerm(project_id=project_id)
            )
            if term_id and row.revision != body.expected_revision:
                raise AppError(
                    "GLOSSARY_CONFLICT", "Reload the current glossary term before changing it.", 409
                )
            for key_name, value in body.model_dump(exclude={"expected_revision"}).items():
                setattr(row, key_name, value)
            row.source_key = key
            row.revision = row.revision + 1 if term_id else 1
            session.add(row)
            session.flush()
            return glossary_data(row)
