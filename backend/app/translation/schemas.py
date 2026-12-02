from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Style = Literal["natural_spoken", "chennai_conversational", "educational", "professional", "formal"]
Region = Literal["tamil_nadu_general", "chennai"]
CodeSwitch = Literal["natural", "prefer_tamil", "preserve_technical"]
Quality = Literal["standard", "high", "maximum"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Strict):
    localization_style: Style = "natural_spoken"
    regional_profile: Region = "tamil_nadu_general"
    code_switching_policy: CodeSwitch = "natural"
    quality_mode: Quality = "high"


class EstimateIn(Profile):
    source_transcript_version: int = Field(ge=1)


class Consent(Strict):
    estimate_id: UUID
    approved_maximum_cost_usd: Decimal = Field(ge=0, le=1000, decimal_places=6)
    spend_confirmed: bool
    external_text_processing_confirmed: bool


class CreateIn(EstimateIn, Consent):
    pass


class Operation(Strict):
    expected_revision: int = Field(ge=1)
    segment_ids: list[UUID] = Field(default_factory=list, max_length=500)
    instructions: str = Field(default="", max_length=1000)
    use_current_glossary: bool = False


class OperationConsent(Operation, Consent):
    pass


class SegmentEdit(Strict):
    expected_revision: int = Field(ge=1)
    current_tamil_text: Text | None = None
    reviewed: bool | None = None
    resolution_note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def check_edit(self):
        if (self.current_tamil_text is None) == (self.reviewed is None):
            raise ValueError("Provide either a text edit or a review decision")
        return self


class Approval(Strict):
    expected_revision: int = Field(ge=1)


class GlossaryIn(Strict):
    english: ShortText
    tamil: ShortText
    pronunciation: str = Field(default="", max_length=160)
    notes: str = Field(default="", max_length=500)
    locked: bool = True


class GlossaryEdit(GlossaryIn):
    expected_revision: int = Field(ge=1)


class SourceSegment(BaseModel):
    id: UUID
    segment_index: int = Field(ge=0)
    revision: int = Field(ge=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    source_text: Text
    source_text_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    speaker_id: str | None


class Timeline(Strict):
    unit: Literal["milliseconds"]
    origin: Literal["video_start"]


class ApprovedSource(BaseModel):
    schema_version: Literal[1]
    project_id: UUID
    source_language: Literal["en"]
    target_language: Literal["ta"]
    transcript_version: int = Field(ge=1)
    approval_status: Literal["approved", "auto_authorized"]
    duration_ms: int = Field(gt=0)
    timeline: Timeline
    segments: list[SourceSegment] = Field(min_length=1, max_length=500)


class SuggestedTerm(Strict):
    english: str
    tamil: str
    pronunciation: str
    notes: str


class Context(Strict):
    summary: str
    audience: str
    tone: str
    recurring_entities: list[str]
    ambiguities: list[str]
    terms: list[SuggestedTerm]


class Hint(Strict):
    term: str
    spoken_as: str
    note: str


class Draft(Strict):
    segment_id: str
    tamil_text: str
    subtitle_text: str
    speech_text: str
    emotion: str | None
    pronunciation_hints: list[Hint]


class DraftBatch(Strict):
    segments: list[Draft]


class Finding(Strict):
    segment_id: str
    severity: Literal["critical", "major", "minor"]
    code: Literal[
        "MEANING",
        "OMISSION",
        "ADDITION",
        "NEGATION",
        "NUMBER",
        "ENTITY",
        "TERMINOLOGY",
        "TONE",
        "AMBIGUITY",
    ]
    explanation: str


class Verification(Strict):
    checked_ids: list[str]
    findings: list[Finding]


class BackTranslation(Strict):
    segment_id: str
    english: str


class BackTranslationBatch(Strict):
    segments: list[BackTranslation]


class Timing(Strict):
    estimated_duration_ms: int | None
    estimation_method: str | None
    status: Literal["unknown", "fits_estimate", "possible_overrun"]


class ScriptVerification(Strict):
    status: Literal["human_approved", "auto_authorized"]
    unresolved_critical_issues: Literal[0]


class DubbingSegment(Strict):
    segment_id: UUID
    translation_segment_id: UUID
    segment_index: int = Field(ge=0)
    source_segment_revision: int = Field(ge=1)
    translation_segment_revision: int = Field(ge=1)
    source_text_fingerprint: Digest
    translation_text_fingerprint: Digest
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    available_duration_ms: int = Field(gt=0)
    source_text: Text
    tamil_text: Text
    subtitle_text: Text
    speech_text: Text
    speaker_id: str | None
    emotion: str | None
    speaking_style: str
    pronunciation_hints: list[Hint]
    timing: Timing
    verification: ScriptVerification


class DubbingScript(Strict):
    schema_version: Literal[1]
    project_id: UUID
    translation_run_id: UUID
    source_language: Literal["en"]
    target_language: Literal["ta"]
    source_transcript_version: int = Field(ge=1)
    source_transcript_fingerprint: Digest
    translation_version: int = Field(ge=1)
    approved_translation_revision: int = Field(ge=1)
    approval_status: Literal["approved", "auto_authorized"]
    duration_ms: int = Field(gt=0)
    timeline: Timeline
    localization: Profile
    glossary_fingerprint: Digest
    segments: list[DubbingSegment] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def verify_timeline_and_fingerprints(self):
        start, source_ids, translation_ids = -1, set(), set()
        for position, cue in enumerate(self.segments):
            if (
                cue.segment_index != position
                or cue.segment_id in source_ids
                or cue.translation_segment_id in translation_ids
                or cue.start_ms < start
                or not cue.start_ms < cue.end_ms <= self.duration_ms
                or cue.available_duration_ms != cue.end_ms - cue.start_ms
                or sha256(cue.source_text.encode()).hexdigest() != cue.source_text_fingerprint
                or sha256(cue.tamil_text.encode()).hexdigest() != cue.translation_text_fingerprint
            ):
                raise ValueError(
                    "Dubbing script cue order, timestamps, IDs, or fingerprints are invalid"
                )
            start = cue.start_ms
            source_ids.add(cue.segment_id)
            translation_ids.add(cue.translation_segment_id)
        return self
