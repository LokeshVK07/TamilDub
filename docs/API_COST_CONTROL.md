# OpenAI API costs and configuration

Configure translation on the backend. Add the key to the existing `backend/.env` or the process environment. Keep it out of frontend settings, Git, browser storage and logs. Set the per-job and UTC daily budget in USD, then restart both API and worker. The shipped budgets are zero, which blocks paid dispatch.

```dotenv
# Illustrative limits only. Choose your own values.
TRANSLATION_JOB_BUDGET_USD=0.25
TRANSLATION_DAILY_BUDGET_USD=1.00
```

The default role model is `gpt-5-mini-2025-08-07`. Its configured Standard baseline is USD 0.25 per million input tokens and USD 2.00 per million output tokens. Different models can be configured by role. To enable a model outside the baseline table, set `TRANSLATION_MODEL_PRICES` to a JSON map from model ID to its two verified Standard USD-per-million rates. Model access depends on the OpenAI project. If provider prices change, update the application pricing configuration before approving new work. [GPT-5 mini model and pricing](https://developers.openai.com/api/docs/models/gpt-5-mini), [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

The estimate is local and counts potential requests, correction rounds and retries. Its conservative upper figure uses configured token ceilings, while each actual request reserves a byte-based input bound plus the output cap. The authorisation binds to the exact source, glossary, profile, models, prices, operation and selection, expires after 20 minutes and can be used once. Explicit spending consent and external text processing consent are required.

The worker uses short SQLite transactions to compare pending reservations and settled charges with the user's confirmed amount and both configured budget caps. It does not assume provider prompt discounts. Completed requests reconcile to returned usage. Uncertain responses or a worker exit during a call retain the reservation. These records are local estimated usage, while the provider account is authoritative for invoicing. The UI shows known usage, uncertain usage and pending reservations. Deleted projects leave only anonymised operational spending records so deletion cannot reset the daily limit.

Cached validated replies skip external requests and spend. SDK retries are disabled. Limited application retries apply only to known retriable errors such as rate limits or structurally invalid completed output. The worker stops at the budget, request and token ceilings. Audio and video stay local. Approved dialogue, relevant glossary, context and drafts are sent as text. `store=False` requests non-storage of the Responses object; provider-side handling still follows its applicable data controls. [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

The optional test marked `live_openai` requires the explicit environment acknowledgement `TAMIL_DUB_LIVE_OPENAI_TEST=I_AUTHORISE_OPENAI_CHARGES`, an explicit `TAMIL_DUB_LIVE_TEST_CAP_USD`, and valid backend key and budget settings. Run `python -m pytest -m live_openai` only when explicitly authorising real charges. Routine tests use a fixture provider or SDK mock transport.
