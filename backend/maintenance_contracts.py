"""Wire projections for maintenance, prior results and explanations.

Kept apart from the matching projections so both can grow independently. The
same rules apply. Name only what the renderer reads and leave responses as they are.
"""

from typing import Annotated, Literal, NotRequired, TypedDict

from fastapi import UploadFile
from pydantic import Field

from backend.api_contracts import ApiError, Count, Job, Key, MediaError, Success
from core.entity_ids import EntityId

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Flag = Annotated[int, Field(ge=0, le=1)]
# Bounded so a browser can hold every accepted value exactly.
SafeId = Annotated[int, Field(gt=0, le=2**53 - 1)]

# The dashboard reports invalid saved IDs through FastAPI's "detail" field.
ExplanationError = ApiError | MediaError


# -- Instructor profiles ------------------------------------------------------

class Instructor(TypedDict):
    instructor_id: Key
    first_name: str
    last_name: str
    primary_color_id: str | None
    secondary_color_id: str | None
    primary_style_id: str | None
    secondary_style_id: str | None
    is_team_captain: Flag
    can_teach_babies: Flag | None
    can_teach_adults: Flag | None
    can_teach_adapted: Flag | None
    profile_source: Annotated[int, Field(ge=0, le=2)]
    needs_update: bool
    updated_at: str | None
    updated_by: str | None


class InstructorList(Success):
    instructors: list[Instructor]


class InstructorSaved(Success):
    instructor: Instructor


class TraitCount(TypedDict):
    id: str | None
    name: str | None
    primary: Count
    secondary: Count


class Capabilities(TypedDict):
    can_teach_babies: Count
    can_teach_adults: Count
    can_teach_adapted: Count
    is_team_captain: Count


class StaffingStats(Success):
    total: Count
    complete: Count
    capabilities: Capabilities
    colors: list[TraitCount]
    styles: list[TraitCount]


ProfileField = Literal[
    "first_name", "last_name", "primary_color_id", "secondary_color_id", "primary_style_id",
    "secondary_style_id", "is_team_captain", "can_teach_babies", "can_teach_adults", "can_teach_adapted",
]


class ProfileUpload(TypedDict):
    file: UploadFile


class NewInstructor(TypedDict):
    instructor_id: Key
    first_name: str
    last_name: str
    primary_color_id: str | None
    secondary_color_id: str | None
    primary_style_id: str | None
    secondary_style_id: str | None
    is_team_captain: Flag
    can_teach_babies: Flag | None
    can_teach_adults: Flag | None
    can_teach_adapted: Flag | None


class ProfileChange(TypedDict):
    field: ProfileField
    old: str | int | None
    new: str | int


class ChangedInstructor(TypedDict):
    instructor_id: Key
    name: str
    current_name: str
    changes: list[ProfileChange]


class MissingInstructor(TypedDict):
    instructor_id: Key
    name: str


class ProfileImport(Success):
    csv: str
    version: Digest
    new: list[NewInstructor]
    changed: list[ChangedInstructor]
    unchanged: Count
    missing_from_csv: list[MissingInstructor]
    warnings: list[str]


class ProfileImportResult(Success):
    created: Count
    updated: Count
    history_id: SafeId | None


class ImportRecord(TypedDict):
    id: SafeId
    imported_at: str
    summary: str
    imported_by: str | None


class LastProfileImport(Success):
    last_import: ImportRecord | None


class ProfileUndo(Success):
    restored: Count
    removed: Count
    summary: str


PoolStatus = Literal[
    "no_pool", "demo_pool", "invalid_pool", "duplicate_ids", "database_unavailable",
    "references_unavailable", "empty_database", "csv_needs_profiles", "complete", "needs_completion",
]


class PoolReadiness(Success):
    status: PoolStatus
    mode: Literal["database", "csv"]
    selected_ids: list[Key]
    complete_ids: list[Key]
    missing_ids: list[Key]
    incomplete_ids: list[Key]
    duplicate_ids: list[Key]
    missing_fields: dict[str, list[str]]
    conflict_fields: dict[str, list[str]]


# -- Selected source files ----------------------------------------------------

class Trait(TypedDict):
    id: Key
    name: str
    retired: NotRequired[bool]


class SourceProfile(TypedDict):
    source_row_number: Annotated[int, Field(ge=2)]
    instructor_id: str
    name: str
    position: str
    primary_color_id: str | None
    secondary_color_id: str | None
    primary_style_id: str | None
    secondary_style_id: str | None
    can_teach_babies: bool | None
    can_teach_adults: bool | None
    can_teach_adapted: bool | None
    missing_fields: list[str]


class SourceProfiles(Success):
    source_file_name: str
    source_version: Digest
    instructors: list[SourceProfile]
    colors: list[Trait]
    styles: list[Trait]


class SwimmerRow(TypedDict):
    swimmer_id: Key
    first_name: str
    last_name: str
    dob: str
    age: str
    swimmer_type_id: str
    has_special_needs: Literal["", "0", "1"]
    special_needs_details: str


class NamedType(TypedDict):
    id: str
    name: str


class RunSwimmers(Success):
    version: Digest
    swimmers: list[SwimmerRow]
    types: list[NamedType]


# -- Settings -----------------------------------------------------------------

class InstructorSource(Success):
    use_db_instructors: bool
    instructor_count: Count


# -- Assessments --------------------------------------------------------------

class Assessment(TypedDict):
    assessment_id: SafeId
    swimmer_id: Key
    swimmer_type_id: Key
    type_name: str
    assessment_date: str | None
    updated_at: str
    origin: Literal["import", "manual", "linked", "restored"]
    active: Flag


class ListedAssessment(Assessment):
    name: str
    current: bool


class Assessments(TypedDict):
    types: list[NamedType]
    swimmers: Count
    assessed: Count
    assessments: list[ListedAssessment]


class AssessmentVersions(TypedDict):
    swimmer_id: Key
    versions: list[Assessment]


class AssessmentUpload(TypedDict):
    file: UploadFile
    decisions: str
    apply: NotRequired[Literal["1"]]
    version: NotRequired[Digest]


class AssessmentOutcome(TypedDict):
    line: Annotated[int, Field(ge=1)]
    status: Literal[
        "new", "newer", "dated", "duplicate", "older", "conflict", "removed", "suggested",
        "unmatched", "invalid", "empty", "use_file", "kept",
    ]
    swimmer_id: str
    message: str
    incoming: NotRequired[str]
    incoming_date: NotRequired[str]
    saved: NotRequired[str | None]
    saved_date: NotRequired[str]
    linked: NotRequired[bool]
    candidates: NotRequired[list[Key]]


class AssessmentImport(TypedDict):
    version: Digest
    outcomes: list[AssessmentOutcome]
    saving: Count
    applied: bool


# -- Teaching history ---------------------------------------------------------

class SavedTerm(TypedDict):
    id: SafeId
    label: str
    imported_at: str
    pairing_count: Count
    sources: list[str]
    version: Digest


class SavedTerms(Success):
    sessions: list[SavedTerm]


class HistoryPreviewRequest(TypedDict):
    file: NotRequired[UploadFile]
    decisions: str


class HistoryUpload(TypedDict):
    file: UploadFile
    decisions: str
    operator: NotRequired[str]


class HistoryUpdateRow(TypedDict):
    id: str
    status: Literal["new", "added", "duplicate", "conflict", "use_incoming", "kept"]
    swimmer_id: Key
    instructor_id: Key
    session: str
    kind: str
    stored: str
    incoming: str
    origin: NotRequired[str]
    verified: NotRequired[str]


class HistoryUpdate(Success):
    csv: str
    outcomes: list[HistoryUpdateRow]
    notices: list[str]


class HistoryUpdateResult(Success):
    imported: Count
    skipped: Count
    sessions: list[str]
    unresolved: Count


# -- Reference tables and rankings --------------------------------------------

ReferencePurpose = Literal["personality_colors", "instructor_styles", "swimmer_types"]
RankingPurpose = Literal["swimmer_type_color_rankings", "swimmer_type_style_rankings"]


class ReferenceRow(TypedDict):
    client_key: Key
    id: str
    fields: dict[str, str]
    retired: NotRequired[bool]


class ReferenceTable(Success):
    purpose: ReferencePurpose
    version: Digest
    path: str
    item_singular: str
    item_plural: str
    field_columns: list[str]
    title_field: str
    items: list[ReferenceRow]


class RankedItem(TypedDict):
    client_key: Key
    id: Key
    name: str
    rank: Annotated[int, Field(ge=1)]
    retired: NotRequired[bool]


class RankedType(TypedDict):
    id: Key
    name: str
    items: list[RankedItem]


class Rankings(Success):
    purpose: RankingPurpose
    version: Digest
    kind: Literal["color", "style"]
    item_singular: str
    item_plural: str
    rankings_path: str
    lookup_path: str
    swimmer_types: list[RankedType]


# -- Prior results and explanations -------------------------------------------
# Older saved runs keep their original shape, including integer IDs and absent evidence.

RunFile = Annotated[str, Field(pattern=r"^/jobs/job_[0-9a-f]{32}/[a-z_]+\.[a-z]+$")]


class RecordedShortage(TypedDict):
    message: str
    selected: NotRequired[list[EntityId]]
    open: NotRequired[list[EntityId]]


class RecordedSummary(TypedDict):
    assigned_swimmers: NotRequired[Count]
    unassigned_swimmers: NotRequired[Count]
    assigned_bookings: NotRequired[Count]
    unassigned_bookings: NotRequired[Count]
    assessed_swimmers: NotRequired[Count]
    unassessed_swimmers: NotRequired[Count]
    average_compatibility: NotRequired[float | None]
    shortage: NotRequired[RecordedShortage | None]


class RecordedMember(TypedDict):
    swimmer_id: EntityId
    score: float | None
    label: str
    action: str


class RecordedFlag(TypedDict):
    code: NotRequired[str]
    title: NotRequired[str]
    description: NotRequired[str]
    review_action_label: NotRequired[str | None]


class RecordedMatch(TypedDict):
    instructor_id: EntityId
    type: NotRequired[Literal["individual", "pair"]]
    class_id: NotRequired[EntityId | None]
    day_of_week: NotRequired[str]
    start_time: NotRequired[str]
    instructor_name: NotRequired[str]
    match_type: NotRequired[str]
    compatibility_score: NotRequired[float | None]
    assessed_count: NotRequired[Count]
    reason: NotRequired[str]
    reason_summary: NotRequired[str]
    explanation: NotRequired[str]
    review_label: NotRequired[str]
    review_severity: NotRequired[str | None]
    flag_summary: NotRequired[str]
    continuity_dispute: NotRequired[bool]
    member_review: NotRequired[list[RecordedMember]]
    flags: NotRequired[list[RecordedFlag]]
    swimmer_id: NotRequired[EntityId]
    swimmer_name: NotRequired[str]
    swimmer_1_id: NotRequired[EntityId]
    swimmer_1_name: NotRequired[str]
    swimmer_2_id: NotRequired[EntityId]
    swimmer_2_name: NotRequired[str]


class RecordedUnassigned(TypedDict):
    swimmer_id: EntityId
    class_id: NotRequired[EntityId | None]
    swimmer_name: NotRequired[str]
    reason: NotRequired[str]


class NoResult(Success):
    has_result: Literal[False]


class PriorResult(Success):
    has_result: Literal[True]
    run: Job
    summary: NotRequired[RecordedSummary]
    matches: list[RecordedMatch]
    unassigned: list[RecordedUnassigned]
    warnings: NotRequired[list[str]]
    result_files: dict[str, RunFile]


class RunDecisions(Success):
    run: str
    summary: RecordedSummary
    matches: list[RecordedMatch]
    unassigned: list[RecordedUnassigned]


class Component(TypedDict):
    label: str
    rank: int | None
    of: int
    weighted: float | None


class ComponentDetail(TypedDict, total=False):
    primary_color: Component
    secondary_color: Component
    primary_style: Component
    secondary_style: Component


class ScoreParts(TypedDict):
    score: float | None
    detail: ComponentDetail
    color_score: NotRequired[float]
    style_score: NotRequired[float]
    is_dia: NotRequired[bool]
    traits_missing: NotRequired[bool]


class Breakdown(ScoreParts):
    profile_missing: NotRequired[bool]
    assessed_count: NotRequired[Count]
    base_score: NotRequired[float | None]
    member_scores: NotRequired[list[ScoreParts]]


class ComparedInstructor(Breakdown):
    instructor_id: EntityId
    instructor_name: str


class Alternative(ComparedInstructor):
    eligible: bool
    blocked_by: list[str]


class DecisionDetail(Success):
    run: str
    match: RecordedMatch
    breakdown: Breakdown | None
    legacy_scoring: NotRequired[bool]


class DecisionAlternatives(Success):
    run: str
    current: ComparedInstructor
    alternatives: list[Alternative]
