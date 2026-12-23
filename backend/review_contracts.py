"""Wire projections for the evidence behind reviewed bookings. Shared types stay in api_contracts.

As there, name only the fields the renderer reads.
"""

from typing import Literal, TypedDict

from backend.api_contracts import Count, Key, Source, Version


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


class SwimmerEvidence(TypedDict):
    swimmer_id: Key
    name: str
    dob: str | None
    age_months: Count | None
    age_source: Literal["dob", "age", "unknown"]
    needs: list[Literal["baby", "adult", "adapted"]]
    adapted: Literal["required", "none", "unknown"]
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
