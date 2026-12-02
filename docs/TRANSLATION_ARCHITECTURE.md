# Translation architecture

```mermaid
flowchart LR
    A[Approved English JSON] --> B[Verify checksum and freeze source]
    B --> C[Estimate and explicit consent]
    C --> D[Existing SQLite job lease]
    D --> E[Context and glossary]
    E --> F[Translate and localise]
    F --> G[Deterministic checks and separate semantic review]
    G --> H[Bounded targeted repair and consistency]
    H --> I[Persist bilingual cues and draft exports]
    I --> J[Human review and approval]
    J --> K[Approved Tamil and dubbing script]
    E <--> L[Metered provider and validated response checkpoints]
    F <--> L
    G <--> L
    H <--> L
```

The API never calls the translation provider. The existing SQLite worker dispatches transcription and translation, including regeneration and revalidation. A short write transaction reserves each request. Network work runs without an open database transaction. A second short transaction settles usage and checkpoints valid responses. Worker ownership gates cue writes and artifact publication.

The source snapshot is read from the exact approved Step 1 JSON and stored in the run. The pipeline analyses bounded English windows and merges section summaries hierarchically. Curated glossary entries take precedence over suggestions. Cue batches retain their source identifiers and receive nearby context plus applicable glossary terms. The bilingual editor can revalidate or regenerate selected cues through the same queue. Glossary refresh forks a separate translation and can carry forward unaffected cues when the English source is unchanged.

A cache key covers project scope, exact source and glossary fingerprints, requested cue and neighbouring context data, translation profile, prompts, output schema, model and token setting. Each job also keeps its own validated checkpoints when cross-run caching is off. Queue reclaims reuse saved results. A request with an uncertain outcome keeps its reservation and is protected against replay in that job. A request may have reached the provider even where a response was lost.

Draft revisions and approved revisions create versioned artifact records. Source or glossary changes make a run stale. Tamil edits clear the affected semantic verification and current approval. Historical revisions remain downloadable by explicit selection. [Provider cost controls](API_COST_CONTROL.md), [Step 3 handoff](STEP_3_HANDOFF.md)
