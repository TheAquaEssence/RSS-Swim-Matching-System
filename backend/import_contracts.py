"""Wire projections for the guided import. Shared types stay in api_contracts.

As there, name only the fields the renderer reads. Older clients still receive all of them.
"""

from typing import Literal, TypedDict

from backend.api_contracts import Count, ImportSummary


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
