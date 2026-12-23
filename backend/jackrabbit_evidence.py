"""Strict wire types for the agreed Jackrabbit v3 evidence contract."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[0-9]+$")]
Count = Annotated[int, Field(ge=0)]
Status = Literal["captured", "blank", "failed", "not_captured"]
CollectionStatus = Literal["complete", "empty", "incomplete", "failed", "not_captured"]
Day = Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def require(condition):
    if not condition:
        raise ValueError("Invalid Jackrabbit evidence. Check the schema, IDs and capture counts.")


def unique(items):
    require(len(items) == len(set(items)))


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Page(Wire):
    from_: Count | None = Field(alias="from")
    to: Count | None
    total: Count | None
    visible: Count
    captured: Count
    unidentified: Count


class Coverage(Wire):
    name: Literal["students", "classes"] = Field(alias="list")
    status: Literal["all_pages", "partial", "unknown", "not_captured"]
    pages: list[Page]
    page_filters: Literal["unknown"]


class Scope(Wire):
    files: list[str]
    instructor_filter: list[Id] | None
    lists: list[Coverage]


class StatusOnly(Wire):
    status: Status


Reason = Literal[
    "",
    "auth",
    "access",
    "http",
    "network",
    "timeout",
    "stopped",
    "missing_field",
    "invalid_response",
    "invalid_identity",
    "changed_during_read",
    "duplicate_rows",
    "count_mismatch",
    "row_mismatch",
    "missing_value",
    "invalid_value",
    "unreadable",
    "unverified_count",
    "source_not_open",
]


class Presence(StatusOnly):
    reason: Reason


class DateField(Presence):
    value: str | None
    original: str | None

    @model_validator(mode="after")
    def consistent(self):
        require((self.status == "captured") == (self.value is not None))
        if self.value is not None:
            require(self.original and date.fromisoformat(self.value).isoformat() == self.value)
        return self


class Age(Wire):
    status: Status
    years: Annotated[float, Field(ge=0, le=120)] | None
    months: Annotated[Count, Field(le=11)] | None
    precision: Literal["years", "months", "decimal_years"] | None
    original: str | None
    reference_date: str | None
    reference_date_status: Literal["unknown", "captured"]

    @model_validator(mode="after")
    def consistent(self):
        known = self.status == "captured"
        require(known == (self.years is not None) == (self.precision is not None))
        require((self.precision == "months") == (self.months is not None))
        if known and self.precision != "decimal_years":
            require(self.years.is_integer())
        require((self.reference_date_status == "captured") == (self.reference_date is not None))
        if self.reference_date is not None:
            require(date.fromisoformat(self.reference_date).isoformat() == self.reference_date)
        return self


class Skill(Wire):
    skill_record_id: Id
    program: str
    level_label: str
    subskill_label: str
    date_started: DateField
    date_tested: DateField
    date_attained: DateField
    class_id: Id | None
    class_link: Literal["captured", "blank", "invalid"]
    is_subskill: bool


class Capture(Wire):
    status: CollectionStatus
    reason: Reason


class Skills(Capture):
    records_expected: Count | None
    pages_read: Count
    records: list[Skill]


class Student(Wire):
    student_id: Id
    dob: DateField
    reported_age: Age
    special_needs: StatusOnly
    disabilities: Presence
    skills: Skills = Skills(status="not_captured", reason="", records_expected=None, pages_read=0, records=[])

    @model_validator(mode="after")
    def consistent(self):
        skills = self.skills
        require((skills.status == "complete") == bool(skills.records))
        if skills.status in ("empty", "complete"):
            require(skills.records_expected == len(skills.records))
        unique([s.skill_record_id for s in skills.records])
        for skill in skills.records:
            require((skill.class_link == "captured") == (skill.class_id is not None))
            require(skill.is_subskill == bool(skill.subskill_label))
        return self


class Source(Presence):
    value: str | None
    origin: Literal["class_list"] | None

    @model_validator(mode="after")
    def consistent(self):
        require((self.status == "captured") == (self.origin == "class_list") == bool(self.value))
        return self


class ListedDate(DateField):
    origin: Literal["class_list"] | None


class Size(Presence):
    value: Count | None
    original: str | None
    csv_value_origin: Literal["class_list", "derived_from_class_name"] | None


Clock = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]


class ScheduleField(Presence):
    original: str | None
    origin: Literal["class_list", "derived_from_class_name", "assumed_30_minutes"] | None


class Days(ScheduleField):
    value: list[Day] | None


class Time(ScheduleField):
    value: Clock | None


class Meeting(Wire):
    weekday: Day
    start_time: Clock
    end_time: Clock
    verified: bool


class Schedule(Wire):
    days: Days
    start_time: Time
    end_time: Time
    same_time_each_day: bool | None
    meetings: list[Meeting]

    @model_validator(mode="after")
    def consistent(self):
        require(self.days.origin != "assumed_30_minutes" and self.start_time.origin != "assumed_30_minutes")
        unique(self.days.value or [])
        unique([m.weekday for m in self.meetings])
        fields = (self.days, self.start_time, self.end_time)
        for field in fields:
            if field.status == "captured":
                require(field.origin == "class_list" and field.original and field.value)
            elif field.value is not None:
                require(field.origin in ("derived_from_class_name", "assumed_30_minutes"))
        for meeting in self.meetings:
            require(meeting.weekday in (self.days.value or []))
            require(meeting.start_time == self.start_time.value and meeting.end_time == self.end_time.value)
            require(meeting.verified == all(f.status == "captured" for f in fields))
        return self


class Roster(Capture):
    student_ids: list[Id] | None
    enrollment_records: Count | None


class Instructors(Presence):
    ids: list[Id] | None


class Term(Wire):
    label: Source
    term_id: None
    term_id_status: Literal["not_available"]


class ClassEvidence(Wire):
    class_id: Id
    instructors: Instructors
    exported_instructor_ids: list[Id]
    program: Source
    location: Source
    term: Term
    registration_opens: ListedDate
    start_date: ListedDate
    end_date: ListedDate
    schedule: Schedule
    size: Size
    open: Source
    roster: Roster

    @model_validator(mode="after")
    def consistent(self):
        unique(self.exported_instructor_ids)
        for capture, ids, positive, empty in (
            (self.roster, self.roster.student_ids, "complete", "empty"),
            (self.instructors, self.instructors.ids, "captured", "blank"),
        ):
            require((capture.status == positive) == bool(ids))
            require((capture.status == empty) == (ids == []))
            unique(ids or [])
        if self.instructors.ids is not None:
            require(set(self.exported_instructor_ids) <= set(self.instructors.ids))
        if self.roster.student_ids is not None:
            require(self.roster.enrollment_records == len(self.roster.student_ids))
        require((self.size.status == "captured") == (self.size.value is not None))
        for field in (self.start_date, self.end_date, self.registration_opens):
            if field.status == "captured":
                require(field.origin == "class_list")
        if self.size.value is not None:
            require(self.size.csv_value_origin == "class_list" and self.size.original == str(self.size.value))
            require(self.size.value or self.roster.status == "empty")
        return self


class StaffHistory(Capture):
    staff_id: Id


class PastClass(StaffHistory):
    class_id: Id
    class_name: str
    session: str
    kind: Literal["archived", "active"]
    student_count: Count


class History(Wire):
    relationship: Literal["enrollment"]
    lesson_evidence: Literal["not_available"]
    instructors: list[StaffHistory]
    classes: list[PastClass]


class Tally(Wire):
    records: Count
    eligible: Count
    attempted: Count
    recovered: Count
    unresolved: Count

    @model_validator(mode="after")
    def consistent(self):
        require(self.eligible == self.recovered + self.unresolved)
        require(self.recovered <= self.attempted <= self.eligible)
        require(self.records <= self.eligible and bool(self.records) == bool(self.eligible))
        return self

    def describe(self):
        return (
            f"{self.records} affected records, {self.eligible} distinct failures, "
            f"{self.recovered} recovered, {self.unresolved} unresolved"
        )


class Failure(Wire):
    file: str
    record_type: Literal["student", "class", "staff", "history"]
    record_id: str
    field: str
    category: Reason


class Retry(Wire):
    kind: Literal["bundle", "classes", "students", "staff", "pairings"]
    outcome: Literal["not_needed", "complete", "auth_lost", "no_source"]
    started_at: str
    totals: Tally
    files: dict[str, Tally]
    unresolved: list[Failure]
    records_without_id: Count

    @model_validator(mode="after")
    def consistent(self):
        require(datetime.fromisoformat(self.started_at).tzinfo is not None)
        require((self.outcome == "not_needed") == (self.totals.eligible == 0))
        if self.outcome == "no_source":
            require(self.totals.attempted == 0)
        unique([(f.file, f.record_id, f.field) for f in self.unresolved])
        require(all(f.file in self.files for f in self.unresolved))
        for name, tally in self.files.items():
            failed = [f for f in self.unresolved if f.file == name]
            require(len(failed) == tally.unresolved)
            records = len({(f.record_type, f.record_id) for f in failed})
            require(records <= tally.records <= records + tally.recovered)
        for key in ("eligible", "attempted", "recovered", "unresolved"):
            require(getattr(self.totals, key) == sum(getattr(t, key) for t in self.files.values()))
        # A class can occur in both classes and pairings.
        records = len({(f.record_type, f.record_id) for f in self.unresolved})
        require(records <= self.totals.records <= records + self.totals.recovered)
        require(
            max((t.records for t in self.files.values()), default=0)
            <= self.totals.records
            <= sum(t.records for t in self.files.values())
        )
        return self

    def summary(self) -> str:
        parts = [f"Exporter retry ({self.outcome.replace('_', ' ')}) — {self.totals.describe()}"]
        if self.records_without_id:
            parts.append(f"{self.records_without_id} records without an ID")
        for name, tally in self.files.items():
            parts.append(f"{name} — {tally.describe()}")
            groups: dict[str, list[str]] = {}
            for item in self.unresolved:
                if item.file == name:
                    groups.setdefault(f"{item.record_type} {item.record_id}", []).append(item.field)
            parts.extend(f"{key} — {', '.join(fields)}" for key, fields in groups.items())
        return "\n".join(parts)


class Evidence(Wire):
    scope: Scope
    students: list[Student]
    classes: list[ClassEvidence]
    history: History | None
    retry: Retry | None
