# Teaching history for fixed bookings

The [shared history rule](matching-spec.md#decision-33--shared-teaching-history)
uses every saved SQLite term by default. Staff can choose terms, use one reviewed
CSV or use no history. A CSV replaces SQLite for one successful run, even for swimmers absent
from the file. Updating SQLite from that CSV is a separate opt-in action.
Multi-slot preview snapshots the selection once for all chosen slots. A later
change to storage requires a new preview. A valid Keep still applies without
history. A solver proposal never establishes teaching.

## File contract

[History CSV version 1](../backend/tests/fixtures/teaching_history_v1.csv)
is an independent desktop input. It does not change the four-file Jackrabbit
bundle. Use UTF-8, string IDs and these headers.

```csv
swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id
```

Set `history_version` to `1`. The registration term goes in `session`.
Use the same local clock throughout a file. `slot_start` has the format
`YYYY-MM-DDTHH:MM`. Every lesson represents one 30-minute slot. A class ID
can describe a series and cannot identify a lesson by itself.

| Evidence | Required meaning |
| --- | --- |
| `actual` | Confirmed lesson taught by this instructor. Supply the start and `regular` or `cover` role. |
| `scheduled` | Confirmed scheduled instructor and slot, with the same role fields. Supply a separate row for each verified measure if both are known. |
| `missed` | One confirmed missed regular term. Identify the prior instructor, term and its dated start, with role `regular`. Exclude holidays, breaks and individual absences. |
| `enrollment` | Archived relationship only. The optional class ID preserves distinct links. No lesson count. |
| `reported` | Explicit positive legacy `num_sessions` supplied by staff. No event dates implied. |
| `proposal` | Excluded from matching history. |

Leave `num_sessions` empty except for reported counts. Deduplication uses
the swimmer and start for each measure. Conflicting instructors, terms or
roles at the same start require review. The most recent confirmed regular
instructor owns the claim. A switch starts a new count, even for a former
instructor. Known cover neither adds to nor resets the regular count. One
confirmed missed term preserves the count. Two consecutive confirmed missed
terms end it. Missing rows never establish gaps.

For competing claims use actual lessons when comparable, otherwise confirmed
scheduled slots. Claims can compete indirectly when another booking needs
one of the regular instructors to maintain maximum coverage. Results label
the common measure used. Do not mix reported counts
with event counts. Incompatible measures or missing evidence raise
`insufficient_teaching_history`. Unordered instructors raise
`ambiguous_teaching_history`. Eligible former instructors remain available
for review. Enrollment alone cannot earn a familiarity preference. An
enrollment link also never cancels confirmed lessons, even when it names another
term or instructor. The link stays listed for review. Neither row order, term labels nor the largest count selects the
latest instructor.

The older four-column CSV remains supported. For one instructor, explicit
counts are summed once per selected distinct session label. Duplicate counts
for a relationship and label must agree. These files cannot establish dates,
gaps or changes of instructor. Older generated files that already replaced
enrollment with a count of one are indistinguishable from supplied counts.
Use no history or reimport the original bundle if that origin is uncertain.

## Unusable rows

A history file with unusable rows is rejected before anything is used or
saved. The message counts the rows for each reason and lists up to 20 row
numbers. It never repeats their values. Row 1 is the header, blank lines are
counted, and a quoted cell with line breaks is still one row.

| Reason | Correction |
| --- | --- |
| `session (term) missing` | Find the registration term at the source. Never guess it. |
| `swimmer_id` or `instructor_id` missing or not numeric | Use the ID from the source, with leading zeroes. |
| `num_sessions` not a positive whole number | Supply a confirmed count, or mark the row as another kind of evidence. |
| Conflicting counts | Keep one confirmed count for that relationship and term. |

A raw `jackrabbit_pairings.csv` with blank terms is rejected in this way.
Correcting it still adds links only, with no lesson credit. Previewing an update
also counts the active enrollment and proposal rows left out of history.
A Jackrabbit bundle import instead saves its usable archived links and warns
about the others by row of the pairings file.

## Review and saved updates

Before a run, staff can count or exclude each swimmer and instructor
relationship. These choices belong to that run. At finalization, staff can save selected
counts from the corrections summary. Unselected changes stay local to the
run. Exclusions and assignments, including edited or finalized proposals,
never become teaching evidence.

An update to saved history is previewed first. Exact duplicates are ignored and
new records are added. Unresolved conflicts keep the stored value when other
changes are saved. Bulk replacement skips staff-verified counts. Confirm each
replacement individually. Never add overlapping counts. Only distinct
lessons can increase an event count.

## Verification limits

The single-slot bundle importer can save archived links to SQLite.
These are separate from a one-run history CSV. Jackrabbit bundles of every
supported version provide enrollment links only. The synthetic
handoff verifies preservation through desktop conversion and storage.
Actual attendance, reliable dates, substitutions, completeness and private
purchase type still need independent verification. No percentage of a term
automatically establishes a permanent replacement. The one-term grace rule
is implemented under the [matching specification](matching-spec.md) pending
manager confirmation. Former familiarity is a separate
[bounded preference](CP_SAT_specification.md#objective) after coverage,
continuity, shortage selection and fairness. It never adds points to a
displayed score. An unassessed booking retains evidence without a numeric gap.
