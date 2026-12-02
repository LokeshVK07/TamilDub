# Translation prompts and structured output

`backend/app/translation/linguistics.py` contains the prompts for context, translation, localisation, semantic review, correction, consistency and back-translation. The prompt bundle is versioned in `source.py`. Change the version when modifying prompts that alter cached results. `schemas.py` defines the provider response shapes.

Source and draft data go in a separate JSON input. Each prompt marks transcript and glossary content as data and constrains refinement instructions to source-faithful wording. Provider calls use strict JSON Schema, zero SDK retries, no tools or file uploads, and `store=False`. The application validates every requested ID, ordering and coverage before allowing a result to enter the cache. Provider output is rendered as text and never executed. [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)

The context pass collects audience, tone, names and terms across bounded windows. For each cue the provider receives frozen profile rules, neighbouring dialogue and relevant glossary entries. High and Maximum modes use a distinct localisation pass. The verification pass uses its own instructions and request. The same model may serve multiple roles, so separate verification calls do not provide statistically independent evidence. Correction only targets cues with open critical or major findings and preserves the candidate with the stronger validation result.

Maximum mode back-translates flagged Tamil cues to supply an additional review input. A fluent back-translation can still mask an error. Context, prompt, glossary, model, schema and output caps are dependencies in the request cache key.
