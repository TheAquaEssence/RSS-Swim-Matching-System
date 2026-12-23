"""Wire projections for the evidence behind reviewed bookings. Shared types stay in api_contracts.

As there, name only the fields the renderer reads.
"""

from typing import Literal, TypedDict

from backend.api_contracts import Count, Key, MemberNeeds, Need, Source, Version


class PastTeaching(TypedDict):
    instructor_id: Key
    term: str
    evidence: str
    state: Literal["counted", "link", "missed", "unknown", "excluded"]
    # First and last dated lessons. Null when the source gave no lesson dates.
    first: str | None
    last: str | None
    covers: Count
    corrected: bool


class TeachingHistory(TypedDict):
    # inactive: lessons are recorded, but none sets a current instructor.
    state: Literal["confirmed", "disputed", "unverified", "inactive", "absent"]
    instructor_id: Key | None
    counts: dict[str, Count]
    explanation: str
    records: list[PastTeaching]
    ordered: bool


class SwimmerEvidence(MemberNeeds):
    swimmer_id: Key
    name: str
    personality: str | None
    corrected: list[str]
    history: TeachingHistory


class SlotEvidence(TypedDict):
    index: Count
    # Keyed by booking. The same swimmer can need different staff on different lesson dates.
    bookings: dict[str, list[SwimmerEvidence]]


class InstructorProfile(TypedDict):
    # Blank when neither this run nor the saved profiles name the instructor.
    name: str
    supplied: bool
    captain: bool
    qualifications: list[str]
    unrecorded: list[str]
    colors: list[str]
    styles: list[str]


class ReviewEvidence(TypedDict):
    version: Version
    source: Source
    terms: list[str]
    slots: list[SlotEvidence]
    instructors: dict[str, InstructorProfile]


class InstructorOption(TypedDict):
    instructor_id: Key
    eligible: bool
    missing: list[Need]
    # Missing permissions that nobody recorded either way.
    unknown: list[Need]
    # What this instructor teaches in the slot now.
    booking: Key | None
    locked: bool


class InstructorOptions(TypedDict):
    version: Version
    slot: Count
    booking: Key
    instructors: list[InstructorOption]


class ReportCounts(TypedDict):
    bookings: Count
    assigned: Count
    unassigned: Count
    held: Count
    # Pending, failed, blocked and unsupported bookings.
    unmatched: Count
    # Bookings in slots that are not finalized.
    draft: Count


class ReportRow(TypedDict):
    # The heading above this row in the PDF.
    section: str
    # Every column of the CSV, before the spreadsheet formula guard.
    values: dict[str, str]


class ReportPreview(TypedDict):
    version: Version
    slots: list[Count]
    fields: list[str]
    counts: ReportCounts
    outcome: Literal["draft", "incomplete", "finalized"]
    rows: list[ReportRow]
