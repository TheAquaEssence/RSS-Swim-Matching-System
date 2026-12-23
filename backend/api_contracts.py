"""Wire projections for the renderer. Keep the existing strict request readers and JSONResponse bodies.

The client reads only the fields named here. Older clients still receive all fields.
"""

from functools import cache
from typing import Annotated, Literal, NotRequired, TypedDict

from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, WithJsonSchema

from backend.services.review_actions import ReviewAction
from backend.services.run_history import Edit
from backend.services.slot_review import Choice

Source = Literal["database", "csv", "none"]
Count = Annotated[int, Field(ge=0)]
Key = Annotated[str, Field(min_length=1)]
Job = Annotated[str, Field(pattern=r"^job_[0-9a-f]{32}$")]
Version = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


# Describe the accepted choices while preserving the existing 400/404 responses
# from the report handler for unsupported options.
ReportKind = Annotated[str, WithJsonSchema(TypeAdapter(Literal["assignment", "analysis", "unassigned"]).json_schema())]
Extension = Annotated[str, WithJsonSchema(TypeAdapter(Literal["csv", "pdf"]).json_schema())]
Layout = Annotated[str, WithJsonSchema(TypeAdapter(Literal["time", "instructor"]).json_schema())]
Audience = Annotated[str, WithJsonSchema(TypeAdapter(Literal["management", "individual"]).json_schema())]


class ApiError(TypedDict):
    error: str
    ok: NotRequired[Literal[False]]
    error_kind: NotRequired[str]


class Existing(TypedDict):
    class_id: Key
    instructors: list[tuple[str, str]]


class ChoiceRequired(TypedDict):
    ok: Literal[False]
    error_kind: Literal["assignment_choice_required"]
    error: str
    assignment_fingerprint: Key
    existing_assignments: list[Existing]


class MediaError(TypedDict):
    detail: str


class Success(TypedDict):
    ok: Literal[True]


class Cancelled(TypedDict):
    ok: Literal[False]
    cancelled: Literal[True]


class FileSelected(Success):
    retry_summary: NotRequired[str]
    warnings: NotRequired[list[str]]
    review_only: NotRequired[Literal[True]]


class BundleUpload(TypedDict):
    file: UploadFile
    operator: NotRequired[str]


class ImportResult(Success):
    format_version: Literal[1, 2, 3]
    retry_summary: str | None
    exporter_version: str
    row_counts: dict[str, Count]
    roster_counts: dict[str, Count]
    instructors_added: Count
    existing_instructors_preserved: Count
    staff_supplemented_from_classes: Count
    pairings_imported: Count
    pairings_skipped: Count
    sessions: list[str]
    warnings: list[str]


class HeldImport(Success):
    format_version: Literal[3]
    review_only: Literal[True]
    retry_summary: str
    held_classes: Count
    warnings: list[str]


class WeeklyUpload(TypedDict):
    bundle: UploadFile
    choice: Choice
    mode: NotRequired[Literal["shared", "weekly"]]
    monday: NotRequired[str]
    availability: NotRequired[UploadFile]
    profiles: NotRequired[UploadFile]
    profileSource: NotRequired[Literal["file", "saved"]]
    history: NotRequired[UploadFile]
    history_source: NotRequired[Source]
    selected_session_ids: NotRequired[str]


class Coverage(TypedDict):
    source: Source
    terms: list[str]
    slots: Count
    swimmers: Count
    covered: Count
    links: Count
    message: str


class Relationship(TypedDict):
    swimmer_id: Key
    instructor_id: Key
    session: str
    evidence: str
    state: Literal["counted", "link", "other"]
    linked: bool
    action: Literal["", "count", "exclude"]
    count: str


class Relationships(TypedDict):
    rows: list[Relationship]
    summary: Coverage


class HistoryOutcome(TypedDict):
    swimmer_id: Key
    instructor_id: Key
    session: str
    id: str
    status: Literal["use_incoming", "kept", "conflict", "duplicate", "added", "new"]
    kind: str
    stored: str
    incoming: str
    origin: NotRequired[str]
    verified: NotRequired[str]


class Corrections(TypedDict):
    outcomes: list[HistoryOutcome]


class ImportItem(TypedDict):
    code: str
    title: str
    count: Count
    source: str
    assumption: str
    action: str
    bookings: list[tuple[Count, Key]]


class ImportGroup(TypedDict):
    code: str
    title: str
    items: list[ImportItem]


class ImportSummary(TypedDict):
    groups: list[ImportGroup]


class Member(TypedDict):
    swimmer_id: Key
    score: float | None
    label: str
    action: str
    flags: list[str]


class Shortage(TypedDict):
    term: str | None
    affected: list[Key]
    selected: list[Key]
    open: list[Key]
    message: str


class Scores(TypedDict):
    assessed_swimmers: Count
    unassessed_swimmers: Count
    average_compatibility: float | None
    assigned_swimmers: Count
    unassigned_swimmers: Count
    assigned_bookings: Count
    unassigned_bookings: Count
    capacity_shortage: Count
    usable_instructors: Count
    shortage: NotRequired[Shortage]


class HistoryFact(TypedDict):
    instructor_id: Key
    counts: dict[str, Count]
    familiar: list[Key]


class Match(TypedDict):
    class_id: Key
    instructor_id: Key
    instructor_name: str
    match_type: Literal["pre-assigned", "continuity", "compatibility"]
    compatibility_score: float | None
    assessed_count: Count
    reason: str
    flag_codes: list[str]
    member_review: list[Member]
    history_facts: dict[str, HistoryFact]


class Pair(Match):
    type: Literal["pair"]
    swimmer_1_id: Key
    swimmer_2_id: Key


class Individual(Match):
    type: Literal["individual"]
    swimmer_id: Key


class UnassignedGroup(TypedDict):
    class_id: Key
    ids: list[Key]
    reason: str
    reason_code: str


class Unassigned(TypedDict):
    swimmer_id: Key
    class_id: NotRequired[Key]
    reason: str
    flag_codes: list[str]


class RunHistory(TypedDict):
    source: Source
    session_ids: list[int]


class Generation(Success):
    summary: Scores
    matches: list[Pair | Individual]
    unassigned: list[Unassigned]
    unassigned_groups: list[UnassignedGroup]
    warnings: list[str]
    history: RunHistory
    result_files: dict[str, Annotated[str, Field(pattern=r"^/jobs/job_[0-9a-f]{32}/[a-z_]+\.[a-z]+$")]]


class Issue(TypedDict):
    code: str
    level: Literal["block", "required", "suggested", "info"]
    text: str
    acknowledged: bool


class Decision(TypedDict):
    code: Literal["fairness", "familiarity", "familiarity_reassignment"]
    alternative_instructor_id: Key
    alternative_score: float | None
    minimum: NotRequired[float]
    original_minimum: NotRequired[float]
    average: NotRequired[float]
    maximum_average: NotRequired[float]
    gap: NotRequired[float]
    threshold: NotRequired[float]


class Booking(TypedDict):
    instructor: str
    name: str
    score: float | None
    members: list[Member]
    fit: str
    origin: Literal["pre-assigned", "continuity", "compatibility", "unassigned", "Staff lock", "Manual choice"]
    reason: str
    issues: list[Issue]
    lock: Literal["", "Keep", "Manual choice", "Staff lock", "Confirmed"]
    original: list[tuple[str, str]]
    decisions: list[Decision]
    tied: bool
    history: dict[str, HistoryFact]
    reason_code: str
    missing: dict[str, list[str]]
    eligible: Count | None
    competing: list[Key]


class Change(TypedDict):
    slot: Count
    booking: Key
    swimmer: Key
    field: str
    before: str
    after: str
    conflict: bool


class HeldRoster(TypedDict):
    ids: list[Key]
    reason: str


class Times(TypedDict):
    days: list[str] | str
    start: str
    end: str


class Schedule(TypedDict):
    source: Times
    applied: Times
    problem: str
    reason: str
    confirm_uniform: bool
    confirmed_uniform: bool


class SlotBase(TypedDict):
    date: str
    start: str
    classes: Count
    enrolled: Count
    available: Count
    bookings: Count
    assigned_groups: Count
    messages: list[str]


class DatedSlot(SlotBase):
    status: Literal["ready", "review", "complete"]
    exported: bool


class Slot(SlotBase):
    index: Count
    weekday: str
    term: str
    weekdays: NotRequired[list[str]]
    through: NotRequired[str]
    end: NotRequired[str]
    schedules: NotRequired[dict[str, Schedule]]
    suggestions: NotRequired[dict[str, list[Key]]]
    placed: NotRequired[list[Key]]
    names: NotRequired[dict[str, str]]
    types: NotRequired[dict[str, str]]
    held_rosters: NotRequired[dict[str, HeldRoster]]
    blocked_members: NotRequired[dict[str, list[Key]]]
    lesson: NotRequired[str]
    problem: NotRequired[str]
    category: NotRequired[str]
    profile_ids: NotRequired[list[Key]]
    linked_instructors: NotRequired[dict[str, list[Key]]]
    overlaps: NotRequired[list[Count]]
    choices: NotRequired[dict[str, Choice]]
    conflicts: NotRequired[dict[str, str]]
    corrections: NotRequired[dict[str, dict[str, str]]]
    invalid: NotRequired[dict[str, str]]


class PendingSlot(Slot):
    exported: Literal[False]
    status: Literal["ready", "review", "unprocessed", "unsupported", "blocked"]
    membership: NotRequired[dict[str, list[Key]]]
    existing: NotRequired[list[Existing]]


class ReviewedSlot(Slot):
    exported: Literal[True]
    status: Literal["complete", "review"]
    membership: dict[str, list[Key]]
    existing: list[Existing]
    results: dict[str, Booking]
    stale: bool
    finalized: bool
    changes: list[Change]
    review_state: str
    score_summary: Scores
    held: Count
    shortage: Count
    other_unassigned: Count


class Conflict(TypedDict):
    field: str
    stored: str
    incoming: str
    applied: str
    choice: str
    labels: list[str]


class StaffReview(TypedDict):
    instructor_id: Key
    name: str
    missing: list[str]
    filled: dict[str, str]
    conflicts: list[Conflict]


class Personality(TypedDict):
    id: Key
    name: str


class Totals(TypedDict):
    existing: Count
    eligible: Count
    locked: Count
    blocked: Count
    selected: Count


class Week(TypedDict):
    id: Job
    error: NotRequired[Literal["Weekly processing stopped. Check local storage and resume the remaining slots."]]
    phase: Literal["preview", "running", "stopping", "paused", "finished"]
    active: NotRequired[Count]
    monday: str
    pool: list[Key]
    saved: bool
    warnings: list[str]
    history: bool
    history_source: Source
    selected_session_ids: list[int]


class DatedWeek(Week):
    shared: Literal[False]
    choice: Choice
    slots: list[DatedSlot]


class Workspace(Week):
    shared: Literal[True]
    choice: Choice | None
    version: Version
    slots: list[PendingSlot | ReviewedSlot]
    types: list[Personality]
    staff: dict[str, str]
    source_job: NotRequired[Job]
    staff_review: NotRequired[list[StaffReview]]
    history_edits: NotRequired[list[Edit]]
    history_summary: NotRequired[Coverage]
    revision: NotRequired[Version]
    totals: NotRequired[Totals]
    readonly: NotRequired[bool]
    can_undo: NotRequired[bool]


class NoWorkspace(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Exclusion(TypedDict):
    slot: Count
    bookings: list[Key]
    reason: str


Need = Literal["baby", "adult", "adapted"]


class MemberNeeds(TypedDict):
    dob: str | None
    age_months: Count | None
    age_source: Literal["dob", "age", "unknown"]
    needs: list[Need]
    adapted: Literal["required", "none", "unknown"]


class MemberChange(TypedDict):
    swimmer_id: Key
    before: MemberNeeds
    after: MemberNeeds


class WarningChange(TypedDict):
    code: str
    # Null when the warning does not apply on that side.
    before: str | None
    after: str | None


class RequirementChange(TypedDict):
    booking: Key
    members: list[MemberChange]
    warnings: list[WarningChange]


class ProposedSlot(TypedDict):
    index: Count
    affected: list[Key]
    # Both members of each booking whose swimmer details differ, on that booking's own dates.
    requirements: list[RequirementChange]
    proposed: PendingSlot | ReviewedSlot
    alternative: ReviewedSlot | None


class Proposal(TypedDict):
    token: Version
    action: ReviewAction
    selected: Count
    eligible: Count
    excluded: list[Exclusion]
    slots: list[ProposedSlot]
    fields: list[Change]


class SourceState(TypedDict):
    selected: bool
    synthetic: bool


class Pool(TypedDict):
    mode: Literal["database", "csv"]
    usable: Count
    incomplete: Count
    disputed: Count


class Ready(TypedDict):
    status: Literal["partial", "ready"]
    can_generate: Literal[True]
    sources: dict[str, SourceState]
    group_count: Count
    incomplete_groups: list[UnassignedGroup]
    unregistered_swimmer_ids: list[Key]
    existing_assignment_count: Count
    pool: Pool


class Blocked(TypedDict):
    error: NotRequired[str]
    status: Literal["blocked"]
    can_generate: Literal[False]
    sources: NotRequired[dict[str, SourceState]]
    error_kind: str


class Settings(TypedDict):
    source_readiness: Ready | Blocked
    use_db_instructors: bool
    deselected_session_ids: list[int]
    last_selected_files: dict[str, str]
    default_files: dict[str, str]


_operations: dict[str, tuple] = {}


def operation(name, result, body=None, *, multipart=False, required=True, files=(), diagnostics=False, error=ApiError):
    """Record the types alongside their routes. Defer schema work until OpenAPI is requested.

    Set ``diagnostics`` only where every 400 and 409 message is written for the operator and names
    rows, columns or IDs without repeating other source values. The client may then show it.
    """
    _operations[name] = (result, body, multipart, required, files, error)
    extra = {"x-renderer": True, **({"x-diagnostics": True} if diagnostics else {})}
    return {"operation_id": name, "openapi_extra": extra}


def document(application):
    """Document custom JSON/multipart readers and raw responses without changing route execution."""
    original = application.openapi

    def openapi():
        if application.openapi_schema is not None:
            return application.openapi_schema
        spec = original()
        components = spec.setdefault("components", {}).setdefault("schemas", {})

        def define(name, value):
            # Contracts live in several modules and share one namespace here.
            if components.setdefault(name, value) != value:
                raise ValueError(f"Two wire types are named {name}")

        @cache
        def schema(model):
            value = TypeAdapter(model).json_schema(ref_template="#/components/schemas/{model}")
            for name, item in value.pop("$defs", {}).items():
                define(name, item)
            if isinstance(model, type):
                name = model.__name__
                define(name, value)
                return {"$ref": "#/components/schemas/" + name}
            return value

        def content(model, media="application/json"):
            return {"content": {media: {"schema": schema(model)}}}

        for path in spec["paths"].values():
            for route in path.values():
                if not route.get("x-renderer"):
                    continue
                result, body, multipart, required, files, failure = _operations[route["operationId"]]
                responses = route["responses"]
                if body:
                    media = "multipart/form-data" if multipart else "application/json"
                    route["requestBody"] = dict(content(body, media), required=required)
                    if not multipart:
                        responses["415"] = dict(content(MediaError), description="Expected JSON")
                if files:
                    responses["200"]["content"] = {
                        media: {"schema": {"type": "string", "format": "binary"}} for media in files
                    }
                else:
                    responses["200"].update(content(result))
                for code in ("400", "401", "404", "409", "429", "500"):
                    error = ChoiceRequired if result is Generation and code == "409" else failure
                    responses[code] = dict(content(error), description="Request failed")
        return spec

    application.openapi = openapi
