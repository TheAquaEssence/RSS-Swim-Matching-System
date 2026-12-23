"""Wire projections for the guided import. Shared types stay in api_contracts.

As there, name only the fields the renderer reads. Older clients still receive all of them.
"""

from typing import Annotated, Literal, NotRequired, TypedDict

from fastapi import UploadFile
from pydantic import Field

from backend.api_contracts import Blocked, Count, HistoryOutcome, ImportSummary, Key, Ready, Success


class BlockedSource(Blocked):
    # Written for the operator by source_readiness. Never a raw conversion message.
    error: str


class RunFiles(TypedDict):
    classes: str
    swimmers: str
    instructors: str
    historical_pairings: str


class ImportSettings(TypedDict):
    source_readiness: Ready | BlockedSource
    last_selected_files: RunFiles
    use_db_instructors: bool


class ProfileSource(Success):
    use_db_instructors: bool


class PoolReadiness(Success):
    status: Literal["no_pool", "demo_pool", "invalid_pool", "duplicate_ids", "database_unavailable", "empty_database",
                    "references_unavailable", "csv_needs_profiles", "complete", "needs_completion"]
    mode: Literal["database", "csv"]
    selected_ids: list[Key]
    complete_ids: list[Key]
    missing_ids: list[Key]
    incomplete_ids: list[Key]
    duplicate_ids: list[Key]
    missing_fields: dict[str, list[str]]
    conflict_fields: dict[str, list[str]]


class Session(TypedDict):
    id: Annotated[int, Field(gt=0)]
    label: str
    pairing_count: Count
    sources: list[str]


class Sessions(Success):
    sessions: list[Session]


class HistoryUpload(TypedDict):
    # Without a file the server reads the history CSV selected for this run.
    file: NotRequired[UploadFile]
    decisions: NotRequired[str]


class HistoryUpdate(TypedDict):
    file: UploadFile
    decisions: str
    operator: NotRequired[str]


class HistoryPreview(Success):
    outcomes: list[HistoryOutcome]
    notices: list[str]
    csv: str


class HistorySaved(Success):
    imported: Count
    skipped: Count
    unresolved: Count
    sessions: list[str]


class AssessmentUpload(TypedDict):
    file: UploadFile
    decisions: NotRequired[str]
    apply: NotRequired[Literal["1"]]


class AssessmentOutcome(TypedDict):
    line: Count
    status: Literal["new", "newer", "dated", "duplicate", "older", "conflict", "removed", "suggested", "unmatched",
                    "invalid", "empty", "use_file", "kept"]
    swimmer_id: str
    message: str
    candidates: NotRequired[list[Key]]
    incoming: NotRequired[str]
    incoming_date: NotRequired[str]
    saved: NotRequired[str | None]
    saved_date: NotRequired[str]
    linked: NotRequired[bool]


class AssessmentReview(TypedDict):
    outcomes: list[AssessmentOutcome]
    saving: Count
    applied: bool


class AssessmentType(TypedDict):
    id: Key
    name: str


class SavedAssessment(TypedDict):
    swimmer_id: Key
    name: str
    type_name: str
    swimmer_type_id: str
    assessment_date: str | None
    active: Annotated[int, Field(ge=0, le=1)]
    current: bool


class Assessments(TypedDict):
    types: list[AssessmentType]
    swimmers: Count
    assessed: Count
    assessments: list[SavedAssessment]


class BookingCounts(TypedDict):
    usable: Count
    held: Count
    excluded: Count


class RetryFile(TypedDict):
    file: str
    records: Count
    eligible: Count
    recovered: Count
    unresolved: Count


class RetryResult(TypedDict):
    outcome: Literal["not_needed", "complete", "auth_lost", "no_source"]
    records_without_id: Count
    files: list[RetryFile]


class ReconciledSummary(ImportSummary):
    counts: BookingCounts
    # Null when the export predates grouped retries. It never means that nothing failed.
    retry: RetryResult | None
