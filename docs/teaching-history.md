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
| `missed` | One confirmed missed regular term. Accepted and listed for older files. The 12-month limit replaced it, so it changes nothing. |
| `enrollment` | Archived relationship only. The optional class ID preserves distinct links. No lesson count. |
| `estimated` | Lessons estimated from one dated past class. The app creates these rows for a run. |
| `reported` | Explicit positive legacy `num_sessions` supplied by staff. No event dates implied. |
| `proposal` | Excluded from matching history. |

Leave `num_sessions` empty except for reported counts. Deduplication uses
the swimmer and start for each measure. Conflicting instructors, terms or
roles at the same start require review. The most recent dated regular
instructor is protected for [12 months](matching-spec.md#decision-4--twelve-month-limit-31-december-2026).
A switch or a longer gap starts a new count, even for a former
instructor. Known cover neither adds to nor resets the regular count.
Every other past instructor with a count is a backup. A count without dates
always makes a backup and raises a review flag. If nobody is protected and the
strongest backup lacks a qualification, a flag names the missing one.

For competing protected claims use actual lessons when comparable, otherwise confirmed
scheduled slots. Results label the common measure used. Do not mix reported counts
with event counts. Backups compare each instructor's best known total. Incompatible measures or missing evidence raise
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

## Estimates from past classes

A version 4 Jackrabbit export lists each swimmer's past classes with dates.
Every run that uses saved history or a CSV adds them as `estimated` evidence,
following [past classes as history](matching-spec.md#past-classes-as-history).
Choosing no history leaves them out. They are never saved to SQLite.

- The count is the number of scheduled class days from the later of the join
  and class start dates to the earlier of the drop and class end dates.
  Overlapping enrollments in one class count once.
- A term label containing `summer` is ignored. A regular label needs a year
  and `fall`, `winter` or `spring`. Camp, break, blank and other labels are
  left out with a warning.
- Dated classes replace the archive links of every swimmer whose list was
  read. An unread swimmer keeps their links and is never treated as new.
- A confirmed count for the same swimmer, instructor and term replaces the
  estimate and keeps its dates. When compared with an estimate, a confirmed
  count stands on its own number.
- A class with several instructors gives no credit until staff count one of
  them. It raises a review flag when no newer class shows who taught last.
- The 12 months run to the first lesson after the booking's class start date,
  or from today when that date is missing.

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
supported version provide enrollment links. Version 4 adds the dated classes
behind the estimates, which still do not prove attendance. The synthetic
handoff verifies preservation through desktop conversion and storage.
Actual attendance, reliable dates, substitutions, completeness and private
purchase type still need independent verification. No percentage of a term
automatically establishes a permanent replacement. Estimates follow the
[12-month limit](matching-spec.md#decision-4--twelve-month-limit-31-december-2026).
Former familiarity is a separate
[bounded preference](CP_SAT_specification.md#objective) after protected
instructors, coverage, backups, shortage selection and fairness. It never adds points to a
displayed score. An unassessed booking retains evidence without a numeric gap.
