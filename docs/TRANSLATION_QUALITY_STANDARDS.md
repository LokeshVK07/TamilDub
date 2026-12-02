# Translation quality standards

Accuracy takes precedence over style. Preserve who did what, numbers and units, timing boundaries, modality, negation, conditional facts, named entities, technical concepts, intent and emotional tone. Review spoken Tamil for natural clauses, appropriate respect, clear code-switching and faithful contextual adaptation.

Deterministic validation checks ID coverage and ordering, Tamil script, numeric tokens including Tamil digits, protected identifiers, locked terminology and common negation patterns. Numeric matching is conservative and expects preserved numerals in the main and subtitle strings. The semantic pass checks both variants and the speech form for meaning shifts. Maximum mode can back-translate flagged cues as additional evidence. Automated checks may miss context-sensitive issues and can also flag valid Tamil paraphrases.

A review requires complete verified source coverage, current dependencies, and no unresolved critical or major findings. A known critical issue requires corrected text and revalidation. A major finding can be resolved by a reviewer with a written explanation. Reviewers must inspect possible speech overrun cues. Timing estimates are text heuristics, with actual alignment deferred to measured audio in Step 3.

| Human evaluation dimension | Suggested gate |
| --- | --- |
| Factual faithfulness | No critical meaning, number, name or negation errors in approved cues |
| Naturalness and register | Native speaker judges phrasing and respect as appropriate for the intended audience |
| Terminology | Key terms and deliberate code-switching stay consistent throughout the project |
| Subtitle quality | Verify punctuation, cue coverage, readable line breaks and timeline |
| Speech readiness | Verify pronunciation hints and inspect flagged duration risks |

Start native-speaker evaluation with the [versioned dialogue fixtures](../backend/tests/fixtures/translation_evaluation_v1.json). They include intentionally incorrect candidates for automated factual checks. For each cue, record a 1–5 rating for the applicable dimensions above. Use 1 for unusable, 2 for major corrections, 3 for adequate after edits, 4 for good with minor fixes and 5 for natural, faithful and production-ready. Record severity, why a cue failed, an acceptable alternative and reviewer comments. Keep critical factual errors visible regardless of average score. The automated suite exercises structure and operational gates with fixtures. Live provider quality and native Tamil evaluation remain unmeasured.
