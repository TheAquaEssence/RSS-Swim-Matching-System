# Aqua Essence matching specification

Consolidated target · Owner decisions through 31 December 2026

Use this specification for the agreed build. The [product contract](product-contract.md)
and [matching rules](matching-process-rules-and-guidelines.md) describe the
baseline. The [implementation gap analysis](matching-implementation-gaps.md)
separates existing behavior from the changes required here. Earlier proposals
in the [decision register](decisions.md) do not override these owner decisions.
Unchanged safety, privacy, security, worker and persistence requirements apply.

| Task | Requirements |
| --- | --- |
| Import and select bookings | [Inputs and slots](#inputs-and-slots) |
| Recover failed reads | [One retry pass per export](#one-retry-pass-per-export) |
| Determine purchased booking type | [Booking type and size](#booking-type-and-size) |
| Resolve competing claims | [Assignment priorities](#assignment-priorities) |
| Score the remaining alternatives | [Compatibility and fairness](#compatibility-and-fairness) |
| Edit, approve and finalize | [Staff review](#staff-review) |
| Download results | [Reports](#reports) |
| Complete the build | [Required migrations](#required-migrations) and [verification](#verification-before-adoption) |
| Check outstanding assumptions | [Evidence and verification](#evidence-and-verification) |

The current milestone covers importing Jackrabbit data, selecting slots
and instructors, generating assignments, reviewing issues and downloading
results. Built-in assignment comparison and saving unfinished matching
reviews for later resumption are deferred. Existing storage, recovery and
retention guarantees remain in force.

Match fixed private and semi-private Ready Set Swim (RSS) bookings.
Identify the program using Jackrabbit class metadata. Do not infer or
require a swimmer’s level. Keep unsupported formats and other programs
outside the run, even if they meet at the same time.

## Inputs and slots

Use one workflow for any number of 30-minute slots in a Jackrabbit import.
Detect distinct slots automatically, grouping simultaneous bookings on
the same day together. Check term and applicable dates so Monday at the
same time in different registration periods does not become one slot.
Surface uncertain grouping for review. Show times, booking counts and totals before
generation. Staff can select one slot, any subset or all detected slots.
An import need not cover a complete day or week.

Use one manager-supplied instructor list. Show that it applies to every
selected slot and obtain confirmation of availability across that selection.
The primary workflow does not require the dated availability CSV used in
the [weekly pilot](jackrabbit-exporter.md). The app does not schedule shifts.

When one class lists multiple weekdays within the same registration
period, match its fixed booking once and use the same instructor on every
listed weekday. This requires the same swimmers, 30-minute time range and
confirmed instructor pool throughout. Show all covered weekdays in review
and reports. Check eligibility and double-booking on every applicable day.
If the schedule or roster varies, flag it for review before applying a
shared assignment. Never merge distinct classes just because times match.
Each dated lesson remains a separate event for teaching history. A recurring
assignment alone does not establish attendance.

Match each distinct selected slot independently. An instructor can teach one booking
per slot and can teach again in any non-overlapping slot. Flag overlapping
intervals before generation and prevent double-booking. Apply coverage,
continuity, fairness and locks within each slot. Reassigning a booking
recalculates only its slot.

Support per-slot and consolidated review and export. Summarize successful,
incomplete, blocked and unprocessed slots separately. Link shortages and
validation issues to the affected slots and preserve unassigned bookings.

### Mandatory checks for every assignment path

Apply [HC-1–4](product-contract.md#safety-and-input-validation) during
Keep, generation, overrides, regeneration and combined validation.

- At most one instructor per fixed booking and one booking per instructor
  in a slot. Never split, regroup or move swimmers.
- Check adapted capability when required, baby capability below age 2.5
  and adult capability from age 18. Check both partners. A failed capture
  of required information is unknown. Preserve the [input rules](product-contract.md#subsequent-owner-clarification-integration-changes)
  for verified Special Needs text and keep request notes separate.
- For an existing fixed semi-private
  booking, an age difference greater than two years is an authorized
  exception (owner decision, 22 December 2026). Keep the swimmers together
  and flag the booking in its slot for staff review. The gap alone must
  neither block assignment nor reduce priority. Exactly two years needs
  no flag. Missing age evidence and each swimmer's qualification checks
  still apply. Isolate other invalid pairs under Decision 26.

- Respect valid Keep decisions. Use only the supplied pool and the selected
  history source. Preserve string IDs, booking times and membership.
- Check mandatory qualifications and exclusions for every member before
  comparing claims. Enforce pair limits and one booking per instructor.
  A warning cannot authorize an ineligible assignment.
- Keep losing bookings eligible for other instructors. Show disputed
  continuity and distinguish it from failed eligibility. Validate the
  combined result and keep unassigned bookings visible through export.

### Acceptance example

For an existing semi-private booking with swimmers aged two and five,
show the age-gap warning and require a baby-qualified instructor. This decision
supersedes the age hold in the initial flow build.

With five eligible instructors and three, five and six individual bookings
in consecutive slots, expect three, five and five assignments respectively.
Show one unassigned booking in the last slot. Selecting only the first
and last slots leaves the middle slot unprocessed. Each selected slot must
match its standalone result given identical inputs and choices.

### One retry pass per export

Every automatic capture retry in this specification belongs to the same
export-wide process. The exporter owns retries. Importing a saved file in
the desktop app never contacts Jackrabbit. A standalone CSV is one export.
For a bundle, collect failures across its selected files in one pass.

1. Finish the initial capture. Collect eligible failures by file, stable
   record ID and field, including incomplete roster and support reads. Do
   not retry inline or prompt staff for each cell. Preserve successful
   values and verified blanks. Exclude deferred notes and missing external
   assessments. A missing or invalid purchased size is explicitly retryable.
2. Collect duplicate failures once. Retry all affected records together
   in one automatic pass, sharing each source read across affected fields
   where possible. Separate pages or records may need separate requests.
   Never rescan the entire export or schedule a third attempt. If the
   source record cannot be identified reliably, report it as unresolved.
3. Reconcile by stable ID and field, never row position. Replace only
   failed values with verified results. Check paginated sets for completeness
   before accepting them. Retain each unresolved field's status and apply
   its specific fallback below. Clear retry state between exports.
4. Show one export summary with counts of affected records, distinct fields
   retried, recovered and still unresolved, grouped by file and field.
   Let staff inspect affected rows locally. Pass unresolved statuses to
   the app for booking-level review without exposing sensitive text.

For example, if three students have five failed cells, show one retry pass
covering three students and five cells. If four cells recover, only the
remaining failure needs a fallback. Do not retry a successful blank
Special Needs field or convert a failed read into a blank. Explicitly
rerunning a failed solver slot is a separate operation under Decision 26.

### Identifying RSS bookings

Owner decision, 23 December 2026. Check whether Jackrabbit **CAT 1**
contains RSS or Ready Set Swim anywhere, ignoring case, spacing and
punctuation. Additional text before or after the name is allowed. No
semester pattern is required. Keep session dates from the schedule.
When CAT 1 is blank, look for RSS as a distinct word or the
phrase Ready Set Swim in the class title. Never read a number as a skill
level. A title with no program name does not contradict a recognized CAT 1.

| CAT 1 | Class title | Decision |
| --- | --- | --- |
| RSS | Beginner Swimming | Include |
| RSS spring 26/winter 27 | Beginner Swimming | Include |
| Ready Set Swim | RSS 4 Wednesday | Include |
| Blank | RSS 5 Saturday | Include |
| Water Fitness | Water Fitness Monday | Exclude |
| Water Fitness | RSS 3 Monday | Review conflict |
| Blank | Beginner Swimming | Review missing evidence |

In Slot matching, hold ambiguous bookings out until staff confirm RSS for
that booking in this import. Show CAT 1 and the title together. Never carry
confirmation to another class or import. Direct imports and dated weeks
skip uncertain bookings with a warning. Use Slot matching to review them.
A program confirmation cannot override size, roster, timing or teaching
requirements. Exclude classes with purchased size above two.

### Booking type and size

Use the purchased Size from the class record. A value of 1 means private
and 2 means semi-private, even if only one swimmer is enrolled. Count
actual enrolled swimmers for coverage. Neither headcount nor vacancies
establish purchased type.

For an occupied booking with missing or invalid Size, including zero,
include Size in the [export retry pass](#one-retry-pass-per-export).
If still unresolved, preserve the verified group, continue matching with
type **Unknown**, flag it for staff review and withhold private priority
on tied teaching-history claims. Show the unknown type in reports. Never
change membership or bypass the two-swimmer limit or eligibility checks.

### Classes with zero size

When Size is zero and the complete roster has no active enrollment, list
the class in the import summary as excluded. Continue without requiring
acknowledgement. Do not allocate an instructor or count it as an unassigned
booking. If an active swimmer is linked, apply the unknown-type rule above
if the retry still returns zero. An incomplete roster cannot establish
that the class is empty.

### Active enrollment scope

Match active enrollment links to the selected classes by exact Class ID,
preserving leading zeroes. Automatically exclude valid links to other
classes from this run and show included and excluded record counts in
the import summary. No acknowledgement is required for those exclusions.
Report missing or invalid IDs separately. Process archived relationships
under the selected teaching-history rules, independently of this filter.

### Missing active enrollment links

An active link between a swimmer ID and a class ID establishes the swimmer's
existing place in that booking. It does not establish an instructor assignment.
Archived links cannot establish current membership.

When a booking appears occupied but its active membership is missing or
incomplete, include it in the export retry pass. If unresolved,
show possible matches from the swimmer's Current Classes and the booked
class name. Require explicit staff confirmation of the existing placement
before using any suggestion. Never infer membership from vacancy counts,
family relationships or equal numbers of unmatched swimmers and bookings.
Keep unresolved bookings visible and continue matching unaffected bookings.
Confirmation reconciles an existing placement locally. Changing who is
booked requires correction at the source.

### Provisional duration correction

If a recorded duration differs from 30 minutes, use the recorded start
plus 30 minutes as the provisional end only when the start is valid and
consistent with the surrounding schedule. Otherwise require time confirmation
before matching that booking. Never move a booking to make it fit.

Before generation, show a prominent **Time adjusted** notice with the
affected booking, weekdays, original time range, proposed range and reason.
Explain that the app assumed a 30-minute lesson and left Jackrabbit unchanged.
Provide a direct action to review or correct the time. Keep the notice
visible on the affected slot and in the final review summary. Preserve
the source values separately from the times used for matching.

Matching may proceed with the provisional range after normal slot and
overlap checks. Require explicit acknowledgement of the displayed time
adjustment before finalizing the affected slot. If the proposed range
changes, require fresh acknowledgement. Unaffected slots may finalize
independently. Allow staff to correct the assumption locally. Recheck
duration, slot grouping and conflicts across all affected weekdays and
retained assignments before using any correction.

### Decision 30 · Select non-overlapping slots

Initially block conflicting slots under Decision 26. Show each affected
time range, booking count and conflict. Offer to process unaffected slots
or let staff explicitly select a non-overlapping subset. Slots that only
touch at an endpoint are consecutive. Identical times on the same day
form one slot.

Keep skipped bookings visible as pending, distinct from staffing shortages.
Recheck later selections against retained results so a separate run within
the review cannot silently double-book instructors. Never move bookings.

For A (4:00–4:30), B (4:15–4:45), C (4:30–5:00) and D (5:00–5:30)
on the same afternoon, allow A, C and D with B pending, or B and D with
A and C pending. D can proceed independently. Ask the aquatics manager whether
staggered starts are intentional and how often they occur.

### Decision 31 · One confirmed instructor pool

Before generation, show the number of supplied instructors and selected
slots. Ask the manager to confirm that every listed instructor is available
for every selected slot. Availability does not establish teaching eligibility.

Check each instructor's baby, adult and adapted permissions independently.
Flag missing permissions for review and keep the instructor available for
bookings where every required capability is confirmed. An unknown permission
cannot satisfy a requirement for either swimmer, including a precautionary
requirement. Distinguish unknown from a confirmed negative in the review.
For example, missing adult permission alone does not prevent teaching a
baby when baby permission and all other required capabilities are confirmed.

If the pool differs, process those slots separately with the appropriate
list. Defer per-slot exceptions and shift management. For example, with
12 instructors and eight selected slots, show both counts and use the
same 12 candidates in every slot, subject to qualifications and capacity.

### Updating saved instructor profiles

Match enriched staff rows to saved profiles by Staff ID. Compare fields
individually. Fill missing values from valid incoming data, skip identical
values and preserve stored values when incoming cells are blank. An explicit
No is a value, not a blank.

Show conflicting stored and incoming values side by side. Let staff choose
which to retain individually or in bulk, with a preview of affected fields.
Until resolved, apply the more restrictive teaching permission to affected
bookings without overwriting the stored value. Continue matching eligible
bookings and revalidate affected assignments after resolution.

### Age across recurring lessons

Use each swimmer's date of birth to calculate age on every applicable
lesson date. Compare calendar dates at 30 months and 18 years before
rounding. Require the shared instructor to meet every qualification needed
by either swimmer on any of those dates. For example, a swimmer who turns
30 months during the series still requires a baby-qualified instructor.
A swimmer turning 18 on the last lesson requires an adult-qualified
instructor for the series.

When a valid DOB and supplied age disagree for the same reference date,
use the DOB-derived age and flag the discrepancy for staff review. Compare
at the precision supplied. If the disagreement changes whether baby or
adult capability is required on any applicable date, require every
capability indicated by either source until staff confirm the correct
information. Show the reason for the precaution and revalidate corrections.
Do not treat ages measured on different dates as conflicting without
accounting for elapsed time.

If DOB is missing, use a valid supplied age provisionally and flag the
booking for review. Show the source, precision and reference date when
available. Do not invent a birth date or assume the age was measured at
the start of the term.

When supplied age is imprecise, consider the possible age range on each
applicable lesson date. If any plausible age is under 30 months, require
baby capability. If any plausible age is at least 18 years, require adult
capability. Flag the uncertainty for review and continue matching with
qualified instructors. For example, two completed years without months
can include an age below 30 months. Do not assume an exact birthday.

If neither DOB nor age is usable, include age capture in the export retry pass.
If still unresolved, keep age unknown and flag **Data capture failed**.
Continue matching only with instructors qualified for both babies and
adults. Apply all other eligibility checks as usual. If no such instructor
is available, show the unassigned booking and explain the restriction.
For a pair, flag that the age difference could not be verified. Allow
staff to correct the missing information and revalidate the booking.

### Adapted teaching evidence

Check Special Needs and Disabilities separately for each swimmer. If either
field contains descriptive information, require an adapted-qualified
instructor for the whole booking and continue matching. Flag the decision
for review even if both fields are populated. Identify the source field
without displaying sensitive text in the warning. Authorized staff can
correct the requirement under Decisions 27 and 28. Acknowledging the
warning alone does not change eligibility.

Include failed reads in the export retry pass. Preserve successful
field reads. A successfully read blank field needs no retry. Two verified
blanks indicate no adapted requirement from these sources.

If a read still fails, flag the booking in its slot as **Data capture
failed** and identify the affected field. If neither field supplies
affirmative evidence, keep the swimmer's requirement **Unknown**. Continue
matching using only adapted-qualified instructors as a precaution. Apply
the same precaution to omitted evidence, identifying it as missing. Never
write a positive swimmer classification from a capture failure or omission.
If one field contains descriptive information, retain that evidence even
when the other read fails.

Explain the precaution whether or not an instructor was assigned. If no
eligible instructor is available, show the unassigned booking and offer
staff confirmation or correction. Revalidate after corrections. Acknowledging
the capture issue does not remove the qualification check.

When an adapted-qualified instructor is assigned and all other mandatory
checks pass, keep **Data capture failed** visible for optional review.
Staff can finalize without acknowledging it. Recheck the assigned
instructor after any change. Separate unassigned or eligibility issues
retain their own finalization rules.

### Decision 29 · Suspend swimmer levels pending manager review

Owner decision, 23 December 2026. Do not fetch skill histories or use levels
for import readiness, review, Keep, continuity, assignment, workload or
reports. Accept old columns and evidence without deriving levels from them.
A missing, disputed or widely different level does not hold a fixed booking.
Check both swimmers independently for all required teaching qualifications.

Ask the aquatics manager whether levels govern registration, instructor
eligibility or reporting, and which record and exception process apply.
Reintroduction requires a separate decision.

### Decision 32 · Keep or Reassign with selective overrides

When Classes and an active Pairings row for the same booking identify
different instructors, use the Classes assignment and flag the discrepancy
in the slot preview. If the Classes instructor is outside the confirmed
pool, automatically mark that booking Reassign and explain why Keep is
unavailable. Match normally within the pool. The conflicting Pairings
instructor has no special priority. Preserve the original assignment for
review and show an unassigned booking if no eligible instructor is available.
A blank instructor on an active membership link is not a conflict.

Before generation, summarize existing assignments in the selected slots.
Show counts of eligible assignments and conflicts, with links to affected
bookings. Offer Keep eligible assignments, Reassign all and Review
individually. Let staff override the default by slot or booking and
preview the resulting choices.

Lock valid Keep assignments. Rematch bookings marked Reassign and match
unassigned bookings normally. Preserve original assignments separately from generated results.
For other Keep conflicts, block Keep when the instructor is absent from
the supplied pool or lacks a required qualification. Explain the conflict
and offer reassignment or input correction. Flag competing Keep choices for the same instructor
in one slot and require resolution before honoring either.

For 60 existing assignments and 40 open bookings, if 55 are eligible,
three instructors are unavailable and two assignments fail qualification
checks, Keep eligible assignments protects only the 55. Overriding one
of those to Reassign leaves 54 locked. Show all five unresolved conflicts.

### Decision 34 · Reassign allows the same instructor

Reassign removes the imported assignment's protection. Run the normal
matching rules with all eligible instructors, including the original
instructor. Reassign creates no exclusion and grants no preference based
on the imported assignment. Respect independently confirmed exclusions
and verified history.

Before generation, explain that the same instructor may be selected again.
If Alice is the only eligible instructor for Emily, Reassign must allow
Alice to teach Emily. Show it as a generated suggestion without a Keep
lock. In the future comparison view, classify the assignment as unchanged.

### Decision 33 · Shared teaching history

Default each new matching run to the local SQLite database. Allow staff
to review, correct or exclude stored history before matching and import
incremental updates. Keep the option to run without history.

Staff may instead choose one historical pairings CSV for this run alone.
Use only that file for teaching history across the selected slots, even
for swimmers with no rows in the file. Offer a separate **Update database
from this CSV** action. Selecting the file or running the match must never
save its history to the database. Require explicit confirmation to update
stored history and preserve the source used for the completed run.
Default the next new run to SQLite whether or not the file was saved.

When staff confirm a database update, add new evidence and skip identical
records. For conflicting counts covering the same swimmer, instructor
and term, show both counts, their sources and any manual verification.
Let staff keep the stored count or use the incoming count individually
or in bulk. Preview which conflicts a bulk choice covers. Preserve the
stored value until staff explicitly resolve the conflict. Bulk replacement excludes
staff-verified counts. Require individual confirmation for each verified
count before replacing it, including with dated evidence. Never sum
overlapping counts. Count
additional lessons only when the evidence establishes distinct events.

Show the source, selected sessions where applicable and number of slots
covered. Process slots requiring a different selection separately.

Use only relevant relationships for each swimmer. Never silently merge
sources or treat current assignments as evidence of previous teaching.
Flag ambiguous or incomplete history under Decisions 9 and 10. With no
history, allow generation and visibly explain that continuity matching
is unavailable. Valid Keep choices still apply.

Verify that two slots use the same selected sessions, that unselected
sessions cannot affect either result and that choosing no history ignores
stored relationships in both slots.

Show archived enrollment links as previous relationships for review.
Use dated past classes under [past classes as history](#past-classes-as-history).
An undated link gives neither continuity priority nor a familiarity
preference. Let staff confirm the relationship and enter a positive
lesson count for the swimmer, instructor and term. Label it staff-reported
and retain the original enrollment evidence separately. Never infer lesson
dates from the reported total.
Apply the comparability and chronology rules in Decisions 9 and 10.

**Clarified 23 December 2026.** Confirmed teaching history keeps priority
over undated enrollment links. Once a swimmer has a counted lesson
(`actual`, `scheduled` or `reported`), their links have no effect on the
instructor, count or review flag, in any term and with any instructor.
The links stay stored and listed for review. A swimmer with links and no
counted lesson keeps the insufficient or ambiguous flag. Conflicts between
confirmed records still follow the rules for review, chronology, cover,
relationship age and comparability. Other unknown evidence is unchanged.

For example, four confirmed lessons with Alice in Fall keep her claim when
an archived link names Bob in Spring. Reversing the rows, repeating the link
or adding one for Alice in another term must leave the result unchanged.

#### Past classes as history

**Working rule, 31 December 2026.** A past class counts as teaching history
when it has dates, one instructor and a regular registration term. Estimate
the lessons from the scheduled class days between the swimmer's start and
end in that class. Label the count as estimated and never as attendance.

- Ignore summer camps and summer classes completely. They cannot set the
  most recent instructor or add lessons. A swimmer with only summer history
  is new. Flag a class whose term cannot be identified and leave it out.
- Ignore enrollments dropped as admin errors or no-shows.
- Flag a class listing several instructors. It gives none of them a claim
  until staff confirm who taught it.
- For the same swimmer, instructor and term, a confirmed count replaces the
  estimate. Never add them together.

Reject a history file that has unusable rows. State the reason, count and
row numbers without repeating their values. Never drop those rows silently
or supply a missing term. A bundle import saves its usable links and reports
the others the same way.

Apply manual teaching-history corrections to the current review immediately.
At finalization, offer one consolidated summary of newly confirmed
relationships, corrected counts and conflicts. Let staff review and save
selected changes to SQLite or keep them for this run only. Apply the same
conflict checks as for CSV updates. Finalization alone never saves
corrections to shared history.

Exclude the app's proposed, edited and finalized assignments from the
teaching-history database. Never offer them as part of the corrections
summary or convert them into scheduled or completed lessons. Staff may
change the schedule outside the app. Only independently supplied history
and explicitly saved corrections to past teaching belong in SQLite.
Keep normal result recovery and reporting separate from teaching history.

### Decision 26 · Isolate failures

Process valid bookings wherever the affected records can be isolated
reliably. Never drop a held booking or split a pair to continue matching.

| Issue | Response |
| --- | --- |
| Missing mandatory information after applying the approved fallbacks, or an ineligible pair | Hold the whole booking for correction and match other valid bookings |
| Missing mandatory instructor qualification information | Exclude the affected instructor where eligibility cannot be established and show why |
| Insufficient staff | Return partial results and identify unassigned bookings |
| Overlapping slots | Block the conflicting slots pending review |
| Solver failure | Isolate the failed slot and offer a retry |
| Unreadable import or unrecoverable structure | Block the import and explain what must be corrected |

Show a consolidated summary with slot outcomes and separate counts for
bookings awaiting correction and bookings left unassigned by staffing
limits. Link to each issue and offer retry for affected slots. Preserve
held bookings and reasons in the app and exports. Acknowledgement cannot
make an invalid booking valid.

After correction, revalidate immediately and regenerate affected slots on request, preserving
valid locks and unrelated results. Recheck affected warnings under
Decision 23. For a slot with one invalid pair and two valid bookings,
keep the pair together for correction, process both valid bookings and
verify that retrying the slot leaves other slots unchanged.

## Assignment priorities

Staff matching a fixed 30-minute slot need to know who keeps a familiar
instructor and why another booking lost that claim. This section covers
questions A1–A4 and B1–B4 in the discussion guide.

### Decision 16 · Authoritative order for each slot

Apply these priorities in order across the slot.

1. Enforce mandatory constraints and preserve valid Keep assignments.
2. Keep returning swimmers with their protected instructor, using the
   agreed claim priorities.
3. Maximize swimmer coverage across the remaining bookings.
4. Prefer backup instructors for returning swimmers without their
   protected instructor.
5. Resolve tied shortages under Decisions 18–19 before optimizing
   compatibility for the selected bookings.
6. Find the maximum swimmer-weighted average.
7. Retain outcomes within two percentage points of that maximum.
8. Maximize the lowest individual score among those outcomes.
9. Prefer familiar instructors within the five-point individual tolerance.
10. Break remaining ties deterministically.

**Changed 31 December 2026.** Protected instructors now come before
coverage. Coverage previously came first.

The tolerances do not add together. For three private bookings, scores of
90, 60 and 75 average 75%. Scores of 95, 58 and 80 average about 77.7%.
Choose the second outcome. The first exceeds the two-point limit even
though it improves the weakest score and preserves familiarity at 90%.

### Decisions 1–3 and 6–7 · Protected instructors, backups and coverage

A swimmer's most recent regular-term instructor is their **protected
instructor** if their last regular class together ended no more than
12 months before the booking's first lesson. Every other past instructor
with a lesson count is a **backup**, including a most recent instructor
beyond 12 months. Eligibility and valid Keep assignments come before both.

**Protected instructors come before coverage.** Never move a returning
swimmer from their protected instructor to fill another booking, even when
this leaves the other booking open. Flag the open booking and show the
[possible swap](#possible-swaps).

**Coverage comes before backups.** Next, maximize the number of swimmers
assigned across the remaining bookings. A fixed pair counts as two
swimmers and stays together. At equal coverage, give each returning swimmer
without their protected instructor the available backup with the most
regular-term lessons. If lesson counts tie, prefer the more recent one.
Give up a backup automatically when needed to fill another booking. Flag
the change and explain it. No separate approval is required.

When eligible bookings compete for the same instructor, **the longer
relationship takes priority. If relationships tie, prefer a private booking
over a semi-private booking.** Booking type alone cannot displace a longer
relationship. Protected claims compete before coverage and backup claims
compete after it, each using this rule. It gives no private preference to
bookings without history. The losing booking tries its backups next.

Across the whole slot, compare protected claims from strongest to weakest,
using the relationship and private tie-break rules above. At the first
difference, the stronger claim wins. If one list is an exact prefix of
another, prefer the additional preserved claim. A 20-lesson claim beats
claims of 19 and 18 combined. Neither total lessons nor number of claims
overrides the strongest differing claim. Compare backup claims the same way
at equal swimmer coverage.

For equal claims, apply the remaining steps of Decision 16. When different
bookings would go unstaffed, resolve the shortage independently of scores
first. For the same staffed bookings, compare whole-slot compatibility
subject to fairness and familiarity. Flag the dispute for review.

Measure a protected claim by the lessons in the swimmer's current
uninterrupted relationship. A change of regular instructor or a gap of more
than 12 months starts a new count. Temporary cover alone does not reset it.
Measure a backup by all regular-term lessons together.

For each instructor, compare the longest current individual relationship
in each booking. Do not add partners' counts or use the second count to
break a tie against a private booking. One returning swimmer can establish
a claim for the whole pair when the other swimmer is new.

The [baseline workflow](matching-process-rules-and-guidelines.md) processes
individuals first and requires both members of a pair to share a previous
instructor for pair continuity. Processing individuals first can award the
instructor before a stronger pair claim is considered. The new priority
changes that ordering and allows a returning swimmer with a new partner
to compete for continuity.

### Protected instructor acceptance examples

Emily's most recent instructor is Alice, from a class that ended last month.
Emily can swim with Alice or Bob. James needs adapted instruction and only
Alice qualifies.

| Situation | Result |
| --- | --- |
| As described | Emily stays with Alice. James is unassigned, with the reason and the swap that would cover him. |
| Emily and Alice's last class ended 13 months ago | Alice is a backup. Assign Alice to James and Bob to Emily. |
| Alice is Emily's backup, not her most recent instructor | Assign Alice to James and Bob to Emily. |
| Emily only had Alice at a summer camp | Emily is new. Assign Alice to James and Bob to Emily. |
| Alice is blocked for Emily | Assign Alice to James and Bob to Emily. |

A last class that ended exactly 12 months before the first lesson is still
protected.

### Possible swaps

When a protected instructor leaves another booking open, show beside the
open booking which returning swimmer has the instructor, who would teach
that swimmer instead and how many more swimmers would be assigned. Make no
change until staff apply the swap. Lock an applied swap and revalidate the
slot. If no swap covers the booking, say so.

### Instructor requests and blocks

Show a swimmer's instructor request notes beside the booking for staff to
read. The app never interprets the text or acts on it.

- To avoid an instructor, staff choose **Don't match with this instructor**
  for the swimmer. Treat the block as mandatory for generation, manual
  changes and final validation. For a pair, it applies to the whole booking.
- To prefer an instructor, staff reassign the booking and lock it.

If a block conflicts with a Keep choice or a lock, show the conflict and
require staff to resolve it. Changing a note without a staff action must
leave every assignment unchanged.

### Decision 8 · Partners with different regular instructors

When partners have different protected instructors and both qualify for the
whole pair, prefer the longer current relationship. If that instructor is
unavailable, use the other partner's. Resolve ties under Decision 16. Rank
the pair's backups by the most lessons with either partner.
Flag the displaced claim and highlight particularly weak individual
compatibility for review.

For example, Emily has 20 lessons with Alice and James has 10 with Bob.
Alice scores 85 for Emily and 50 for James. Bob scores 75 and 95.
Assign the intact pair to Alice despite Bob's higher average and flag
James's lost continuity. Reversing the partner order must give the same result.

### Equal claims acceptance example

Emily and James each have 10 lessons with Alice in separate private
bookings. Emily scores 95 with Alice and 90 with Bob. James scores 85
with Alice and 40 with Bob. Assign Alice to James and Bob to Emily.
Both outcomes preserve one claim and cover both swimmers, but this
assignment averages 87.5 instead of 67.5. Flag the continuity dispute.

### Five owner-approved acceptance examples

Assume both bookings are eligible, neither is protected by Keep, both can
still be staffed and the same instructor taught all returning swimmers.
Counts use a common unit for illustration.

| Private history | Semi-private histories | Expected priority |
| --- | --- | --- |
| 21 | 20 and 20 | Private wins 21 to 20 |
| 10 | 15 and 5 | Semi-private wins 15 to 10 |
| 10 | 10 and 6 | Private wins the tie |
| 10 | 10 and 10 | Private wins the tie |
| 1 | 30 and a new partner | Semi-private wins 30 to 1 |

Repeat each example with reversed booking and partner order. Also verify that
an unavailable instructor, an exclusion or a failed qualification for
either partner blocks the claim regardless of history.

### Decision 9 · Measuring teaching history

One teaching session is one 30-minute lesson slot for the swimmer and
instructor. The owner confirms Jackrabbit records these slots. A registration
term groups lessons and is not a teaching session.

Compare distinct slots actually taught when reliably available for all
competing claims. Otherwise use scheduled slots with a known instructor and
label that evidence as scheduled. [Estimates from past classes](#past-classes-as-history)
are scheduled evidence. Never count duplicate records twice or assume
enrollment proves attendance. Never treat a term as a lesson count.
If no common reliable measure exists, flag insufficient history for review.
Missing evidence does not establish a tie.

### Decision 10 · Unordered history

If several previous instructors are known but their order is unreliable,
continue matching and flag `ambiguous_teaching_history`. This includes two
instructors whose last classes with the swimmer ended on the same date.
Protect none of them. Rank those with lesson counts as backups and treat
the others as familiar alternatives. Staff can correct the source history
and regenerate.

For example, unordered counts of 20, 10 and 5 with three instructors
protect nobody. The instructor with 20 lessons is the first backup, which
does not make them the most recent instructor. Reordering the rows must
leave the result unchanged.

### Owner-approved history example

After 20 lessons with Alice followed by four with Bob as the new regular
instructor, Bob is protected based on his four lessons. If Bob is
unavailable, Alice is the backup with 20 lessons. If Alice later becomes the
regular instructor again, her earlier 20 lessons do not strengthen her
protected claim. This example assumes regular terms and known dates.

### Decision 4 · Twelve-month limit, 31 December 2026

Protect the most recent instructor for 12 months from the end of their last
regular class with the swimmer. After that, treat them as a backup. This
replaces the one-term grace period of 20 December 2026. Manager confirmation
is pending.

Individual absences, scheduled holidays, summer breaks, temporary cover
and changes of lesson day or time do not end the relationship. A permanent
replacement starts a new one. A summer class neither extends the 12 months
nor resets them. Without a reliable end date, do not protect the instructor.
Flag the missing date and treat them as a backup.

For example, a swimmer whose class with Alice ended in June and who returns
in January is still protected. If they return 13 months after that class
ended, Alice is a backup.

### Decision 18 · Staffing shortages

When bookings remain open after protected instructors and coverage, preserve
valid Keep assignments and the claim priorities above. If different sets of
bookings remain equally entitled to the available places, select a
provisional set deterministically, independent of assessment status,
compatibility scores and input row order. Then optimize instructor
assignments within that set. Staff can review the proposal without
blocking generation.

Flag insufficient capacity prominently in the slot summary and beside
each affected unassigned booking. Show assigned and unassigned counts,
eligible staffing capacity, the reason and whether alternatives exist.
Distinguish competition for a qualified instructor from having no eligible
instructor. Let staff preview feasible alternatives, including who would
move or lose an assignment, before applying a change. Revalidate the
combined result and preserve all unassigned bookings through export.

For three equally eligible private bookings competing for two instructors
with no prior claims, propose two assignments and flag the remaining
booking. Reordering inputs or removing one assessment must leave the same
two bookings selected. Previewing a swap must leave the proposal unchanged.

### Decision 19 · Term-based shortage tie-break

For equally entitled bookings under Decision 18, use the registration
term and stable booking identifiers to determine a reproducible order.
Identical inputs within a term must select the same bookings across
reruns and restarts. Changing the term may change who receives a place.
This does not guarantee a different outcome each term or equal turns
over time. Do not use the run date, input order or personality data.

When this tie-break decides a shortage, show the affected bookings and
the registration term alongside the capacity warning. Explain that the
bookings had equal priority, the term-based tie-break selected the
provisional result and staff can review alternatives.

When an otherwise valid slot lacks a common registration term, use a
reproducible draw based on stable booking IDs. Never prefer lower IDs by
default. Show the missing or conflicting term warning on every booking
in the draw. Require staff to acknowledge the draw before finalization,
separately from any unassigned booking. Allow bulk acknowledgement.
Locking the winners and regenerating the same allocation preserves the
draw and its review status.
Keep uncertain slot grouping blocked until the dates and scope are clear.

## Compatibility and fairness

### Decision 12 · Pair compatibility

Keep the [existing harmonic mean](product-contract.md#scoring-confidence-and-history)
for two swimmers' compatibility with an eligible instructor. For positive
scores A and B the pair score is `2 × A × B / (A + B)`. A zero score for
either swimmer gives a pair score of zero. Swapping partners must leave
the score unchanged.

Show both individual scores and the combined pair score in the app.
Flag a particularly weak individual match for staff review even when the
combined score looks acceptable. Apply the thresholds in Decision 15.

With all higher priorities equal, prefer Bob (72 and 72, combined 72%)
over Alice (100 and 45, combined 62.1%).

### Decision 13 · Weight by assessed swimmers

When comparing assignments across a slot, weight each assigned booking's
compatibility by its number of assessed swimmers. An assessed individual
contributes their score once. A fully assessed pair contributes twice its
harmonic mean. Divide the sum by the number of assessed assigned swimmers
for the weighted average. Decision 17 covers missing assessments. Apply
these weights only to compatibility optimization. Keep displayed booking
scores, coverage and continuity priorities unchanged.

With higher priorities tied, a private score of 70 and a pair score of
80 give (70 + 2 × 80) / 3 = 76.7%. Prefer this over a private score of
100 and a pair score of 60, which give (100 + 2 × 60) / 3 = 73.3%.

### Linking external swimmer assessments

Match an assessment automatically only when its Jackrabbit Student ID
identifies a unique swimmer. Preserve leading zeroes. If the ID is absent,
use the swimmer's name and date of birth to suggest candidates. Require
explicit staff confirmation before linking even a single suggestion.
Do not bypass a conflicting or unmatched ID with a name match. Flag
unresolved links for review. A swimmer without a confirmed assessment
remains Unknown with equal assignment priority.

Save confirmed assessments in local SQLite under the swimmer's Jackrabbit
Student ID. Record the assessment date when supplied and the last update
date separately. Leave an unknown assessment date blank. Automatically
reuse the saved assessment on future imports for the same ID. Let staff
review, update or remove it. Never save an unconfirmed candidate link.
After removal, use Unknown unless another assessment is confirmed.

For the same confirmed Student ID, skip identical records. Compare
assessment dates, never import or update dates. Automatically apply a
strictly newer dated assessment and identify the change in the import
summary. An older assessment must not replace a newer one. When values
conflict and either date is missing or both dates are equal, flag the
conflict and retain the current assessment pending staff review. Keep
previous versions available for staff to inspect and restore.

Keep a confirmed assessment active until staff update or remove it.
Its age alone never triggers a review flag, reduces its influence on
matching or resets it to Unknown. Defer automatic reassessment reminders.

Default removal to deactivation. Use Unknown for matching and retain
previous versions for explicit restoration. Offer permanent deletion as
a separate choice that requires explicit confirmation and removes the
assessment and its version history from the local assessment store.

### Decision 17 · Missing personality assessments

Use the existing Non-Response / Unknown type as a neutral placeholder.
It has no colour or style preferences. Missing assessment data must neither
increase nor decrease assignment priority, including during shortages.
Apply eligibility, Keep, protected instructors and coverage as usual.
Preserve evidence of familiarity without inventing a compatibility gap.

If an instructor's required personality colours or teaching styles are
incomplete, flag the profile for review and keep the instructor eligible
for bookings they are qualified to teach. Show compatibility as unavailable
for every swimmer matched with that instructor, including both members of
a pair. Do not calculate a partial score or substitute zero. Missing traits
must confer no advantage or penalty. Preserve coverage, Keep and verified
teaching history. Check teaching permissions independently.

For an instructor with a complete personality profile, apply these rules
to the swimmers' assessments.

| Assessed members of a fixed pair | Compatibility contribution | Coverage |
| --- | --- | --- |
| Both | Twice the harmonic mean | 2 |
| One | The assessed member's score once | 2 |
| Neither | No score or weight | 2 |

An unassessed individual counts once for coverage and has zero scoring
weight. Exclude missing scores from averages, minimum-score fairness and
numeric warnings. If no scores exist, skip numerical comparisons and show
Insufficient information. A measured zero remains a real score.

For example, a pair with one score of 85% and one missing assessment
contributes 85 once. Label it as one member's score. An entirely unassessed
slot must still match. With a shortage, never favor dropping an assessed
swimmer to improve the average or dropping an unassessed swimmer to
increase the number of scores. Apply Decision 18.

### Decision 14 · Bounded fairness

With eligibility, valid Keep assignments, protected instructors, coverage
and backup instructors preserved, find the best swimmer-weighted slot average from
Decision 13. Consider assignments up to and including two percentage
points below that maximum. Within this range, maximize the lowest
individual compatibility score, checking each partner separately.
Compare unrounded values against the original maximum. Keep eligible
matches below 50% assignable and flagged for review.

When fairness changes the result, explain the change in the app. For
three individual bookings, prefer 75, 75, 75 over 100, 100, 30. Show
that the lowest score rose from 30% to 75% while the slot average fell
from 76.7% to 75%. An alternative exactly two points below the maximum
qualifies for consideration. One 2.01 points below does not.

### Decision 11 · Familiarity within five percentage points

This preference covers past instructors whose lessons cannot be counted.
A past instructor with a lesson count is a [backup](#decisions-13-and-67--protected-instructors-backups-and-coverage)
and already ranks above compatibility.

Among outcomes tied after Decision 16's fairness step, prefer a familiar instructor when their
compatibility is within five percentage points of the best feasible
alternative for the booking. Include a gap of exactly five points. Compare
against the best score directly and leave the displayed scores unchanged.

When familiarity determines the assignment, show the reason beside the
result in the app. Identify the selected instructor, the best alternative,
both scores, the gap and the threshold. Distinguish former familiarity
from verified continuity. Keep any ambiguous-history warning visible.

Example staff message: “Alice taught this swimmer before. Her score of
90% was 5 points below Bob’s 95%, within the 5-point preference for
familiar instructors.”

With Bob at 95%, Alice qualifies for the familiarity preference at 95%,
92% and 90%, but not at 89% or 82%. Qualification alone does not guarantee
selection. For a single swimmer, 95% beats 90% under the slot limit and
95% beats 94% under the weakest-score rule.

### Decision 15 · Compatibility review categories

Apply the following labels to each swimmer's compatibility score.

| Individual compatibility | Staff label |
| --- | --- |
| 70% or higher | Good match |
| At least 50% and below 70% | Review suggested |
| Below 50% | Priority review |
| Missing personality information | Insufficient information |

Show the most serious individual warning on the booking. Keep missing
information visible separately from scored warnings. Compatibility labels
do not change eligibility or replace safety and continuity flags.

For example, scores of 95% and 45% give a combined score of 61.1%.
Show Priority review on the booking and identify the swimmer scoring 45%.
Exactly 50% means Review suggested and exactly 70% means Good match.

## Staff review

### Compatibility and review status

Remove numerical confidence from staff-facing results and reports.
Use compatibility as the sole percentage describing match quality.
In the review screen and management analysis report, show the assignment
reason, teaching history strength when known, review severity, individual
warnings and plain-language explanations. Preserve report audience limits.

Verified continuity with 45% compatibility still requires Priority review.
Verified continuity with no personality assessment shows Insufficient
information and the continuity reason, without a fabricated percentage.

Show review flags beside affected bookings, including unassigned bookings.
Identify the affected member, explain the issue and show what staff can
check. Preserve simultaneous flags. For example, a pair with one score of
45% and one missing assessment shows both Priority review and Insufficient
information. Missing personality information alone never blocks matching.

Show the assignment count, assessment completeness and measured compatibility
separately in the results summary. Make the denominator clear. For 20 assigned
swimmers with 10 assessments averaging 90%, show 20 assigned, 10 of 20
assessed and 90% measured compatibility.

### Decision 20 · Preview manual reassignments

When staff select a different instructor for a booking, hold that choice
fixed in a preview and reoptimize the remaining unlocked bookings in the
same slot. Preserve existing locks and fixed groups. Block an ineligible
choice or a conflict with a lock and explain the reason.

Show each affected booking's current and proposed instructor and scores.
Summarize changes in coverage, overall compatibility and continuity.
Highlight newly unassigned bookings and every new review issue before
confirmation. Offer Apply changes, Explore alternatives and Cancel.

Previewing, exploring or cancelling leaves the current result unchanged.
On confirmation, validate the complete result before applying all changes
together. Label staff-selected assignments separately from generated ones.
Allow staff to undo the whole change, including any resulting reassignments.

For example, moving Emily to James's instructor may also move James and
Sarah. Show all three changes before confirmation. Cancel must preserve
the original three assignments. Applying and then undoing must restore
the original assignments and review flags.

### Decision 21 · Assignment locks

Automatically lock valid assignments staff choose to Keep, manual
assignments when applied and generated suggestions staff explicitly
confirm. Other generated assignments remain available for reoptimization,
including those changed indirectly by a manual reassignment. Unassigned
bookings remain open.

Show each lock and its origin separately from review warnings. Staff can
lock or explicitly unlock one assignment or a selected group. Protect
locks across recalculations within the current review only. Never carry
them automatically into another term. Revalidate locked assignments
against mandatory rules and flag any conflict rather than allowing an
invalid assignment.

If releasing a lock would increase coverage, show how many more swimmers
could be assigned. Offer Preview alternative and Keep locked. Previewing
must not release a lock. For example, after staff move Emily to Bob and
confirm, a later recalculation must preserve that choice until staff
explicitly unlock it, even if a different assignment could cover James.

### Decision 27 · Field-specific swimmer corrections

Use stable swimmer IDs to find occurrences within the current import.
Preview the existing and proposed values by booking before staff confirm.
Offer to fill missing values only, select affected bookings or cancel.
Flag conflicting existing values and never overwrite them silently.

| Field | Suggested scope |
| --- | --- |
| Date of birth or personality type | All occurrences |
| Adapted teaching requirement | All relevant occurrences |
| Independently confirmed instructor restriction | Current booking or explicitly selected bookings |
| Don't match with this instructor | All of the swimmer's bookings in this run |
| Teaching history | Relevant history for this review |
| Booking membership or rescheduling | Require correction at the source |
| Incorrect duration | Review or override the [provisional duration correction](#provisional-duration-correction) locally |

Mark manual corrections visibly. Keep them local to the review unless
explicitly saved through an approved persistence workflow. Never write
back to Jackrabbit. Revalidate affected records, recalculate affected
slots and preserve valid locks under Decisions 21, 23 and 26.

### Decision 28 · Validate immediately and regenerate on request

Validate every confirmed correction immediately. Clear resolved input
warnings, flag new conflicts and immediately mark invalid assignments as
invalid, including locked ones. Mark existing results in affected slots
outdated when matching inputs change. Staff can continue editing without
running the solver after each correction.

Keep a visible notice with the correction count, number of distinct
affected slots, View changes and Regenerate affected slots. Unaffected
slots remain available for review. Block finalization of outdated results.

On request, recalculate only affected slots, respecting valid locks.
Preview changes before replacing reviewed results. Clear the outdated
status only when updated results reflect the latest inputs. Cancelling a
preview or failing a retry must leave stale results marked outdated.

For 30 corrections affecting 12 distinct slots, show 30 corrections and
12 affected slots. A single regeneration request processes each affected
slot once. Verify that unrelated results and acknowledgements remain intact.

### Decision 23 · Selective revalidation

After each recalculation, revalidate affected assignments and the combined
result. A qualification change affects every assignment relying on that
qualification. Preserve acknowledgements for unchanged issues, including
individual issues previously acknowledged in bulk.

Reopen a review when the affected assignment or the facts staff reviewed
change materially. For example, a drop from 45% to 25% requires renewed
acknowledgement even though both scores fall in the same category.
Recheck all warnings when an instructor changes. Resolve an unassigned
warning once the booking is staffed. Apply Decision 22 to new and reopened
issues before finalization.

Show counts of preserved acknowledgements, reopened issues, new warnings
and resolved issues after recalculation. Link to affected bookings. If
three of twenty acknowledged issues change materially and the rest are
unchanged, reopen only those three and preserve the other seventeen.

### Decision 24 · Flexible bulk acceptance

Staff can accept all routine matches with no outstanding review concerns,
accept selected assignments or accept filtered results, including reviewed
and acknowledged cases. Provide a direct link to review exceptions.

Before applying, show how many assignments will lock, how many will
remain under review and how many bookings are unassigned. Let staff
confirm or cancel. Never implicitly acknowledge warnings, override
mandatory rules or accept an unassigned booking. Protect confirmed
assignments under Decision 21.

For 100 bookings with 70 routine suggestions, 28 awaiting review and
two unassigned, accepting all routine matches locks only the 70.
Cancelling leaves all assignments and acknowledgements unchanged.

### Decision 25 · Dynamic bulk action scope

Let staff choose selected bookings, the current slot, selected slots,
a day, filtered results or the entire import. Use the same scope controls
for acceptance, locking, unlocking, acknowledgement, regeneration, export
and finalization. Finalization requires whole slots even when the filter
shows only some bookings. Distinguish visible rows from all filtered results
across pages. Regeneration works on whole slots. Never silently expand a
booking selection to include other bookings.

Before confirmation, show the action, affected slots, selected booking
count, eligible count and exclusions with reasons. Preserve each action's
safeguards. Leave everything outside the confirmed scope untouched.

For 24 bookings across three selected slots, if three still require review
and one is unassigned, offer to accept only the 20 eligible assignments.
Confirming locks those 20 without acknowledging warnings or changing
other slots. Cancelling changes nothing.

### Decision 22 · Guided finalization

Show a final review summary grouped by required action, with counts and
links to affected bookings. Keep draft exports available before finalization
and label them clearly as drafts.

| Issue | Required action before finalization |
| --- | --- |
| Safety or qualification violation, invalid booking or conflicting assignment | Resolve and revalidate |
| Automatic duration correction | Acknowledge the displayed adjustment or correct and revalidate the time |
| Unassigned booking, shortage draw without a common term, continuity dispute or compatibility below 50% | Resolve or explicitly acknowledge |
| Failed adapted-needs capture with an adapted-qualified instructor assigned and all other mandatory checks passed | Optional review, no acknowledgement required |
| Compatibility from 50% to below 70%, or missing personality assessment | Suggest review |
| Familiarity preference or fairness adjustment applied | Explain the decision |

Allow individual acknowledgement or bulk acknowledgement of related
warnings. Show which bookings and issues the action covers and let staff
inspect each one. Acknowledgement never overrides mandatory rules or
removes unassigned bookings from the results.

For example, a valid partial schedule with an unassigned booking and a
continuity dispute can be finalized after staff acknowledge both. A
missing assessment alone does not block it. An ineligible assignment
still blocks finalization even if every warning is acknowledged.

### Independent slot finalization

Finalize whole slots independently. Individual assignments can be
confirmed and locked during review without finalizing the slot. Preview
the eligible slots and explain why others are excluded. Offer Finalize
eligible slots and Review outstanding issues. Protect finalized slots
from subsequent regeneration.

For two ready slots, one with missing required information, one with
acknowledged staffing shortages and one with an unacknowledged continuity
dispute, allow the two ready slots and the acknowledged shortage slot to
be finalized. Leave the other two under review.

Label finalized, provisional and incomplete slots in consolidated exports.
Allow staff to download only finalized slots for distribution.

## Reports

Provide three separate reports. Each is available as CSV or PDF for
selected slots, selected days or the entire import.

| Report | Contents |
| --- | --- |
| Assignment | Day or date, time, booking, swimmers and assigned instructor. Clearly mark bookings without an instructor. |
| Matching analysis | Individual and pair compatibility, continuity decisions, explanations and review flags. |
| Unassigned bookings | Bookings still unassigned or held for correction, the reason for each and suggested corrective actions. |

Preserve fixed pairs and string IDs including leading zeroes in CSV.
Keep unassigned bookings visible in the assignment report even when
staff download the dedicated unassigned report separately. Label draft
exports under Decision 22. Verify that each report's scope, counts and
statuses agree with the corresponding on-screen results.

### Assignment report layouts

Before download, let staff choose between two layouts. Default to
chronological order by day and 30-minute slot. The instructor layout
groups bookings by instructor, then orders each schedule by day and time.
Keep bookings without an instructor in a separate section of the grouped
report so changing layouts never drops them.

Use sortable, filterable rows in CSV and printable sections in PDF.
For the same selection, verify that switching layouts preserves every
booking, both members of each pair, assignment status and totals.

### Assignment report audiences

Keep the audience choice separate from the layout. Management can group
the full report by instructor. An individual instructor download includes
only that instructor's assigned bookings, with no unassigned section or
other instructors' schedules. Apply the same restrictions to CSV and PDF.

Both audiences receive swimmer and instructor names, day and time, booking
type and each swimmer's age or age category. Include swimmer
and instructor IDs only in management reports. Keep teaching accommodations
out of exports until the aquatics manager confirms which details each audience may
receive. Then include only approved teaching instructions.

Keep compatibility scores and continuity disputes in the management
analysis report and parent preferences in restricted review. Exclude raw
medical information and raw Jackrabbit notes, including instructor requests,
from all reports.

Verify that an individual download from a slot containing two instructors
and an unassigned pair shows only the selected instructor's bookings.
Check both layouts and formats for excluded fields and unrelated rows.

### Unassigned bookings and resolution

In the app, show the affected booking and slot, the reason, contributing
factors and recommended next steps. For staffing conflicts, distinguish
eligible instructors from those still free. Link to relevant corrections,
competing assignments, locks and feasible alternatives. Preview the impact
before applying a reassignment. In the downloadable unassigned report,
include the explanation and actionable guidance without interactive controls.

| Finding | Recommended action |
| --- | --- |
| Insufficient staffing | Review the supplied instructor pool |
| Missing required information | Complete the affected fields |
| No qualified instructor | Verify records or supply eligible staff |
| Protected assignment limits coverage | Review locks and preview feasible changes |
| Returning swimmer has the only suitable instructor | Preview the possible swap |
| Invalid pair | Correct the source booking |
| Overlapping slots | Review slot selection |
| Solver failure | Retry the affected slot |

If two of nine instructors qualify and both are assigned, show two eligible
and zero free. Do not report that nobody qualifies. Never suggest bypassing
qualifications or splitting a fixed pair. Keep blocked and failed slots
distinct from confirmed staffing shortages.

## Required migrations

The [revised sequence](decisions.md#minimum-cost-flow-for-fixed-slots--22-december-2026)
puts the solver migration first. Fixed slots now use minimum-cost flow.
CP-SAT remains the comparison and rollback path. Compare eligibility,
coverage, claim ordering, fairness, reproducibility and explanations on
identical cases under the [slot objectives](CP_SAT_specification.md#objective).

The frontend migration and redesign around multi-slot review, corrections,
flags, locks and reports remain pending.

## Deferred scope

Defer saved review drafts, ZIP packaging, availability exceptions, structured
request administration, additional program rules and automatic interpretation
of substitutions. Keep existing recovery and mandatory exclusions intact.

### General swimmer notes

Show [instructor request notes](#instructor-requests-and-blocks) to staff.
Defer all automatic use of notes in matching, including previously imported notes.
Do not parse note text or counts into preferences, exclusions or solver
inputs. Changing only notes must leave Keep, eligibility, continuity,
scoring, assignment, manual alternatives, regeneration, review flags and
final validation unchanged. Missing notes require no retry, hold or
acknowledgement. Only staff blocks, independently confirmed structured
restrictions and the separate Special Needs and Disabilities rules apply.

### Saving assignments as teaching history

Revisit this only when the aquatics manager is confident in the solver
and the owner elects to reconsider it. Finalization does not verify which
assignments were ultimately scheduled or taught.

### Assignment comparison

Decisions 35 and 36 describe future behavior. The current milestone requires
neither a comparison view nor comparison exports. Decide which reference
file workflows to support when this feature is scheduled.

### Decision 35 · Interactive assignment comparison

Let staff switch between Matching Results and Compare Assignments.
Show totals and side-by-side booking details for unchanged, changed,
newly assigned, newly unassigned and still unassigned bookings.
Distinguish protected Keep results from independently reproduced matches.
Show original and generated compatibility scores where supported, explain
changes using recorded reasons and highlight continuity and qualification
issues. A different eligible choice alone does not establish an error.

Offer filters by change type, instructor, day and slot. Let staff inspect
eligible alternatives and export comparison results.

For independent evaluation, use the starting roster for generation and
withhold the manager's completed assignments until comparison. Never use
the reference to select candidates, protect assignments, establish history,
score matches or break ties. Changing only the reference must leave generated
results unchanged, even if the comparison totals change.

### Decision 36 · Compare verified bookings

Establish one-to-one correspondence using stable booking and swimmer
IDs, fixed membership and the scheduled slot. Preserve leading zeroes
and ignore the order of partners within a pair. Never infer identity
from similar names. Flag missing, additional, ambiguous or changed
bookings separately from instructor differences.

Show totals for each roster, verified comparisons and unresolved records
on each side. Let staff compare the verified subset and inspect discrepancies
without changing either source. Exclude unresolved records from agreement
percentages and display the denominator. If no bookings correspond, report
that comparison is unavailable rather than showing zero agreement.

For 100 starting bookings and 103 reference bookings with 95 verified
matches, show five unresolved starting records and eight unresolved
reference records. Confirm that a moved booking or changed pair is flagged
as a roster discrepancy and never counted as an instructor disagreement.

## Evidence and verification

| Source | What it establishes |
| --- | --- |
| Manager demonstration, 2 January 2026, 01:37–02:12 | Staff check the most recent past instructor, availability and family exclusions. |
| Manager email 6.2, 17 January | When partners have different past instructors, the longer relationship generally takes priority. |
| Manager email 11.2, 12 February | Booking type is fixed. A semi-private booking may temporarily contain one swimmer. |
| Meeting 2, transcript lines 491–510 | Show disputes to staff. The discussion mentions both longer history and preference for private lessons. It does not specify this exact tie-break. |
| Manager email 24.2, 7 April | Escalate conflicts between continuity and adapted eligibility for human review. |
| Emails 32.4–32.5, 19–22 May, and 34.2, 9 June | Enrollment Detail is a starting point for history. Staff need to select relevant sessions. Enrollment alone does not establish who taught every lesson. |

### Jackrabbit slot export and import verification · Pending

The [data map](jackrabbit-data-map.md) records Past Enrollment columns
for class, session and instructor. The local exporter includes those links
and status in its pairings CSV. Start and end dates are on class rows.
Pairing rows lack lesson counts, attendance and dated instructor changes.
The [current fallback](product-contract.md#scoring-confidence-and-history)
skips ambiguous claims. Retaining familiar alternatives is a target behavior.

During an authorized read-only pilot, compare Past Enrollment and Enrollment
Detail with the current export and imported history for one representative
slot. Check whether archived links resolve to dated classes and whether
records establish actual instruction, scheduled lessons, registration terms,
regular instructor changes and gaps. Verify what survives each step.
Class dates alone cannot prove who taught each lesson.

Record only field availability, supported counting units, chronology
limitations and aggregate discrepancies under the [pilot rules](privacy-and-data-retention.md#authorized-operational-pilots).
Keep unsupported claims flagged. Confirm unresolved field meanings with the aquatics manager.

### Booking type verification

The owner confirmed the [Size mapping](#booking-type-and-size). Verify
that exporter fallbacks distinguish a source value from a ratio parsed
from a label and that the desktop passes the verified type through to
claims and reports. A single enrolled swimmer in a size-two class still
counts once for coverage and receives no private preference.

### Working rules awaiting the aquatics manager · 31 December 2026

The owner set these rules while the manager is away. Confirm each one on
their return.

- The most recent regular-term instructor has the claim. Summer never counts.
- The past instructor with the most lessons is the backup.
- The longer relationship wins a contest. Private wins a tie.
- A returning swimmer is not moved to fill another booking.
- Protection ends 12 months after the last regular class together.
- Staff read instructor requests and decide whether to block or prefer.

### Decision 5 · Temporary cover · Deferred question for the aquatics manager

How do staff distinguish temporary cover from a permanent replacement
when a substitute teaches most of a term? Which record confirms the
change? No automatic threshold based on lessons taught has been agreed.

## Verification before adoption

Use synthetic cases in the fixed-roster solver and backend history tests.
Trace selected history through the continuity pass, final validation and
staff-facing results. Run `python scripts/task.py history --test` and
`python -m pytest -q -rs`, then exercise the
[headless demo](../examples/demo/README.md#run-headless) through the app API.

An optional manual pilot check can proceed independently of the deferred
feature. For an explicitly authorized comparison, use one completed slot with the
manager's instructor list. Keep final assignments separate from the starting
roster. Reconcile bookings, eligibility, disputes and unassigned reasons
across the screen, CSV and PDF. Record only aggregate findings under the
[pilot rules](privacy-and-data-retention.md#authorized-operational-pilots).
A run without verified history cannot validate continuity.
