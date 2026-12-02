import json
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal

from pydantic import ValidationError
from sqlalchemy import case, func, select

from app.core.errors import AppError, Cancelled, LeaseLost
from app.translation.config import CONTEXT_FAN_IN, PRICING_VERSION
from app.translation.models import ApiUsage, TranslationCheckpoint
from app.translation.source import fingerprint

MICROS = Decimal(1000000)


def micros(usd):
    return int((Decimal(usd) * MICROS).to_integral_value(rounding=ROUND_CEILING))


def dollars(amount):
    return format(Decimal(amount) / MICROS, ".6f")


def today():
    return datetime.now(UTC).date().isoformat()


def price(config, model):
    if not model:
        raise AppError("MODEL_NOT_CONFIGURED", "Configure the provider model for this stage.", 409)
    rates = config.translation_prices().get(model)
    if not rates or any(not rate.is_finite() or rate <= 0 or rate > 1000 for rate in rates):
        raise AppError(
            "UNKNOWN_MODEL_PRICING",
            "Configure positive standard input and output prices for every selected model.",
            409,
        )
    return rates


def cost(rates, input_tokens, output_tokens):
    return int(
        (input_tokens * rates[0] + output_tokens * rates[1]).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def readiness(config):
    if not config.translation_enabled:
        return "TRANSLATION_DISABLED"
    if not config.has_openai_key():
        return "OPENAI_API_KEY_MISSING"
    if not config.translation_job_budget_usd or not config.translation_daily_budget_usd:
        return "TRANSLATION_BUDGET_REQUIRED"
    for model in config.translation_models().values():
        try:
            price(config, model)
        except AppError as error:
            return error.code
    return None


def estimate_plan(config, mode, batches, context_count, operation, source_bytes):
    stages = {"verify": batches}
    rounds = config.translation_max_correction_rounds
    if operation != "revalidate":
        stages["translate"] = batches
        if mode != "standard":
            stages["localize"] = batches
    if operation == "generate":
        stages["context"] = context_count
        while context_count > 1:
            context_count = (context_count + CONTEXT_FAN_IN - 1) // CONTEXT_FAN_IN
            stages["context"] += context_count
    stages["correct"] = batches * rounds
    stages["verify"] += batches * rounds
    if mode != "standard":
        stages["consistency"] = batches
        stages["verify"] += batches * rounds
        stages["correct"] += batches * rounds
    if mode == "maximum":
        stages["backtranslate"] = batches
        stages["verify"] += batches
    stages = {key: count for key, count in stages.items() if count}
    models = config.translation_models()
    requests = sum(stages.values())
    cap_calls = requests * (1 + config.translation_max_request_retries)
    estimate = {
        "pricing_version": PRICING_VERSION,
        "planned_requests": requests,
        "max_estimated_requests": cap_calls,
        "estimated_input_tokens": min(
            config.translation_max_input_tokens, max(2500, source_bytes // max(batches, 1) + 2200)
        )
        * requests,
        "estimated_output_tokens": min(config.translation_max_output_tokens, 1600) * requests,
        "upper_cost_micros": None,
        "models": models,
        "rates": {},
    }
    try:
        rates = {role: price(config, model) for role, model in models.items()}
    except AppError:
        return estimate
    estimate["rates"] = {role: [str(rate) for rate in pair] for role, pair in rates.items()}
    estimate["upper_cost_micros"] = sum(
        count
        * (1 + config.translation_max_request_retries)
        * cost(
            rates[role], config.translation_max_input_tokens, config.translation_max_output_tokens
        )
        for role, count in stages.items()
    )
    return estimate


def balance(session, *conditions):
    consumed = case(
        (ApiUsage.status == "reserved", ApiUsage.reserved_micros), else_=ApiUsage.charged_micros
    )
    return int(session.scalar(select(func.coalesce(func.sum(consumed), 0)).where(*conditions)))


def available_daily(session, config):
    return max(
        0, micros(config.translation_daily_budget_usd) - balance(session, ApiUsage.day == today())
    )


def usage_summary(session, *conditions):
    records = list(
        session.scalars(select(ApiUsage).where(*conditions).order_by(ApiUsage.created_at))
    )
    reserved = sum(item.reserved_micros for item in records if item.status == "reserved")
    uncertain = sum(item.charged_micros for item in records if item.status == "uncertain")
    known = sum(
        item.charged_micros for item in records if item.status not in {"reserved", "uncertain"}
    )
    return {
        "request_count": len(records),
        "input_tokens": sum(item.input_tokens or 0 for item in records),
        "output_tokens": sum(item.output_tokens or 0 for item in records),
        "estimated_cost_usd": dollars(known),
        "uncertain_usage_usd": dollars(uncertain),
        "pending_reservations_usd": dollars(reserved),
        "estimated_total_usd": dollars(known + uncertain + reserved),
        "request_details": [
            {
                "stage": item.stage,
                "model": item.model,
                "status": item.status,
                "request_id": item.provider_request_id,
                "charged_usd": dollars(item.charged_micros),
                "input_tokens": item.input_tokens,
                "output_tokens": item.output_tokens,
            }
            for item in records
        ],
    }


class MeteredProvider:
    def __init__(self, queue, provider):
        self.queue = queue
        self.config = queue.settings
        self.provider = provider

    def complete(self, claim, run, stage, instructions, data, schema, validate, check):
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        shape = schema.model_json_schema()
        model = run.model_config["models"][stage]
        key = fingerprint(
            [
                run.source_fingerprint,
                run.glossary_fingerprint,
                run.prompt_version,
                stage,
                model,
                instructions,
                data,
                shape,
                self.config.translation_max_output_tokens,
            ]
        )
        scope = claim.job_id
        check()
        with self.queue.database.write() as session:
            job = self.queue.owned(session, claim)
            scopes = [scope, "project"] if self.config.translation_cache_enabled else [scope]
            saved = session.scalar(
                select(TranslationCheckpoint)
                .where(
                    TranslationCheckpoint.project_id == run.project_id,
                    TranslationCheckpoint.scope.in_(scopes),
                    TranslationCheckpoint.request_fingerprint == key,
                )
                .limit(1)
            )
            if saved is not None:
                job.checkpoint_json = {
                    **job.checkpoint_json,
                    "cache_hits": job.checkpoint_json.get("cache_hits", 0) + 1,
                }
                return validate(schema.model_validate(saved.result))
        code = readiness(self.config)
        if code:
            raise AppError(
                code,
                "Translation is unavailable. Check the backend provider and budget settings.",
                409,
            )
        rates = price(self.config, model)
        if tuple(Decimal(rate) for rate in run.model_config["rates"][stage]) != rates:
            raise AppError(
                "TRANSLATION_PRICING_CHANGED",
                "Provider pricing changed. Create a new authorised estimate.",
                409,
            )
        # UTF-8 bytes bound ordinary tokenisation. Allow extra capacity for provider framing.
        input_bound = (
            len((instructions + raw + json.dumps(shape, ensure_ascii=False)).encode()) + 1024
        )
        output_cap = self.config.translation_max_output_tokens
        if input_bound > self.config.translation_max_input_tokens:
            raise AppError(
                "TRANSLATION_INPUT_LIMIT",
                "A translation stage exceeded the configured input limit.",
                422,
            )
        reserved = cost(rates, input_bound, output_cap)
        for attempt in range(self.config.translation_max_request_retries + 1):
            check()
            usage_id = self._reserve(claim, run, stage, model, key, reserved)
            try:
                check()
            except (AppError, Cancelled, LeaseLost):
                with self.queue.database.write() as session:
                    usage = session.get(ApiUsage, usage_id)
                    usage.status = "not_sent"
                    usage.input_tokens = usage.output_tokens = 0
                raise
            reply = self.provider.complete(model, instructions, raw, shape, output_cap)
            parsed, failure = None, reply.error
            if failure is None:
                try:
                    parsed = schema.model_validate_json(reply.text or "")
                    result = validate(parsed)
                except (ValidationError, AppError) as exc:
                    failure = (
                        exc
                        if isinstance(exc, AppError)
                        else AppError(
                            "INVALID_TRANSLATION_RESPONSE",
                            "The provider returned invalid structured output.",
                            422,
                            True,
                        )
                    )
                    parsed = None
            self._settle(claim, run, usage_id, key, rates, reply, parsed, failure)
            check()
            if failure is None:
                return result
            if not failure.retryable or attempt >= self.config.translation_max_request_retries:
                # Per-request retry limits must not be multiplied by a user retry of this same job.
                raise AppError(failure.code, failure.message, failure.status) from failure
        raise AssertionError("Unreachable provider retry state")

    def _reserve(self, claim, run, stage, model, key, reserved):
        with self.queue.database.write() as session:
            job = self.queue.owned(session, claim)
            if session.scalar(
                select(ApiUsage.id)
                .where(
                    ApiUsage.job_id == job.id,
                    ApiUsage.request_fingerprint == key,
                    ApiUsage.status.in_(("reserved", "uncertain")),
                )
                .limit(1)
            ):
                raise AppError(
                    "PROVIDER_UNCERTAIN",
                    "A prior request has an uncertain outcome. Its reservation remains charged.",
                    409,
                )
            job_cap = min(
                job.checkpoint_json["authorised_micros"],
                micros(self.config.translation_job_budget_usd),
            )
            own = ApiUsage.job_id == job.id
            count = session.scalar(select(func.count()).select_from(ApiUsage).where(own))
            same_request = session.scalar(
                select(func.count())
                .select_from(ApiUsage)
                .where(own, ApiUsage.request_fingerprint == key)
            )
            if (
                count >= self.config.translation_max_requests
                or same_request > self.config.translation_max_request_retries
            ):
                raise AppError(
                    "TRANSLATION_REQUEST_LIMIT", "The translation request limit was reached.", 409
                )
            if balance(session, own) + reserved > job_cap:
                raise AppError(
                    "TRANSLATION_BUDGET_EXCEEDED",
                    "The next request would exceed the authorised job budget.",
                    409,
                )
            if reserved > available_daily(session, self.config):
                raise AppError(
                    "DAILY_BUDGET_EXCEEDED",
                    "The next request would exceed the daily translation budget.",
                    409,
                )
            usage = ApiUsage(
                project_id=run.project_id,
                run_id=run.id,
                job_id=job.id,
                day=today(),
                stage=stage,
                model=model,
                request_fingerprint=key,
                status="reserved",
                reserved_micros=reserved,
            )
            session.add(usage)
            session.flush()
            return usage.id

    def _settle(self, claim, run, usage_id, key, rates, reply, parsed, failure):
        with self.queue.database.write() as session:
            usage = session.get(ApiUsage, usage_id)
            usage.provider_request_id = reply.request_id
            usage.input_tokens, usage.output_tokens = reply.input_tokens, reply.output_tokens
            known = reply.input_tokens is not None and reply.output_tokens is not None
            usage.status = ("failed" if failure else "completed") if known else "uncertain"
            usage.charged_micros = (
                cost(rates, reply.input_tokens, reply.output_tokens)
                if known
                else usage.reserved_micros
            )
            if parsed is None:
                return
            try:
                self.queue.owned(session, claim, allow_cancel=True)
            except LeaseLost:
                return
            payload = parsed.model_dump(mode="json")
            reusable = session.scalar(
                select(TranslationCheckpoint.id).where(
                    TranslationCheckpoint.project_id == run.project_id,
                    TranslationCheckpoint.scope == "project",
                    TranslationCheckpoint.request_fingerprint == key,
                )
            )
            session.add(
                TranslationCheckpoint(
                    project_id=run.project_id,
                    scope=claim.job_id,
                    request_fingerprint=key,
                    result=payload,
                )
            )
            if self.config.translation_cache_enabled and not reusable:
                session.add(
                    TranslationCheckpoint(
                        project_id=run.project_id,
                        scope="project",
                        request_fingerprint=key,
                        result=payload,
                    )
                )
