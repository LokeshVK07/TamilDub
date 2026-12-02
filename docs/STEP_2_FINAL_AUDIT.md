# Step 2 final audit

The Step 3 integration reruns the English approval and bilingual review flows through the real API and worker with deterministic recognition and translation fixtures. The shared translation resolver validates the current upstream approval and glossary. The new worker additionally checks the exact exported dubbing script, its hash and the selected source media before starting a run and before publication.

Step 2 exports source-linked cues, timestamps, separate Tamil display and speech text, pronunciation hints and approval metadata. Tests cover malformed provider output, spending reservation, charge uncertainty, explicit external processing consent, revalidation, and stale approval invalidation. The OpenAI Responses API transport is mocked for normal regression. Default budgets are zero. GitHub authorization does not provide authorization for paid API calls.

Live provider access and cost, naturalness and factual fidelity across representative Tamil dialogue, and native-speaker review remain open. See the [Step 2 implementation](STEP_2_IMPLEMENTATION.md) and [Step 2 test report](STEP_2_TEST_REPORT.md).
