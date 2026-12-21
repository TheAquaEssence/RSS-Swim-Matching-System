# Aqua Essence matching specification

Consolidated target · 20 December 2026

Use this specification for the agreed build. The [product contract](product-contract.md)
and [matching rules](matching-process-rules-and-guidelines.md) describe the
baseline. The [implementation gap analysis](matching-implementation-gaps.md)
separates existing behavior from the changes required here. Earlier proposals
in the [decision register](decisions.md) do not override these owner decisions.
Unchanged safety, privacy, security, worker and persistence requirements apply.

| Task | Requirements |
| --- | --- |
| Import and select bookings | [Inputs and slots](#inputs-and-slots) |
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

Matching currently supports Ready Set Swim (RSS) only. Keep unsupported
programs visible in the import review with a clear reason. Do not assign
them an RSS equivalent or send them to the solver. Continue processing
supported bookings and enforce all age and qualification rules.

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

Match each selected slot independently. An instructor can teach one booking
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
- Pairs must be within one RSS level and two years of age. Isolate invalid
  pairs under Decision 26 without making them eligible.

- Respect valid Keep decisions. Use only the supplied pool and the selected
  history source. Preserve string IDs, booking times and membership.
- Check mandatory qualifications and exclusions for every member before
  comparing claims. Enforce pair limits and one booking per instructor.
  A warning cannot authorize an ineligible assignment.
- Keep losing bookings eligible for other instructors. Show disputed
  continuity and distinguish it from failed eligibility. Validate the
  combined result and keep unassigned bookings visible through export.

### Acceptance example

With five eligible instructors and three, five and six individual bookings
in consecutive slots, expect three, five and five assignments respectively.
Show one unassigned booking in the last slot. Selecting only the first
and last slots leaves the middle slot unprocessed. Each selected slot must
match its standalone result given identical inputs and choices.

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

If the pool differs, process those slots separately with the appropriate
list. Defer per-slot exceptions and shift management. For example, with
12 instructors and eight selected slots, show both counts and use the
same 12 candidates in every slot, subject to qualifications and capacity.

### Decision 29 · Identify the current RSS level

Use the level the swimmer is learning for the booking. Deduplicate
equivalent records for the same active RSS level. Select automatically
only when one clearly active level remains and the booking evidence
agrees. Never infer the next level from completion, row order, the highest
number or the latest start date alone.

If several levels remain unfinished, all are attained, no records exist
or class and swimmer levels conflict, hold the affected booking and
continue with valid bookings. Show the candidate levels, statuses and
reason for review. Offer source review and manual confirmation or entry
under Decisions 27 and 28. Keep non-RSS programs separate without
inventing an RSS equivalent.

For example, attained RSS 3 and 4 with started RSS 5 and 6 requires
confirmation. Two equivalent active RSS 5 records with no conflict yield
RSS 5. Verify the [Jackrabbit field mapping](jackrabbit-data-map.md)
against the export. Ask the aquatics manager which record staff trust when the
current level is ambiguous.

### Decision 32 · Keep or Reassign with selective overrides

Before generation, summarize existing assignments in the selected slots.
Show counts of eligible assignments and conflicts, with links to affected
bookings. Offer Keep eligible assignments, Reassign all and Review
individually. Let staff override the default by slot or booking and
preview the resulting choices.

Lock valid Keep assignments. Rematch bookings marked Reassign and match
unassigned bookings normally. Preserve original assignments separately from generated results.
Block Keep when the instructor is absent from the supplied pool or lacks
a required qualification. Explain the conflict and offer reassignment or
input correction. Flag competing Keep choices for the same instructor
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

Choose one history source for all selected slots in a run. Offer selected
sessions from stored history, one supplied historical pairings CSV or no
history. Show the source, selected sessions where applicable and number
of slots covered. Process slots requiring a different selection separately.

Use only relevant relationships for each swimmer. Never silently merge
sources or treat current assignments as evidence of previous teaching.
Flag ambiguous or incomplete history under Decisions 9 and 10. With no
history, allow generation and visibly explain that continuity matching
is unavailable. Valid Keep choices still apply.

Verify that two slots use the same selected sessions, that unselected
sessions cannot affect either result and that choosing no history ignores
stored relationships in both slots.

### Decision 26 · Isolate failures

Process valid bookings wherever the affected records can be isolated
reliably. Never drop a held booking or split a pair to continue matching.

| Issue | Response |
| --- | --- |
| Missing mandatory swimmer information or invalid pair | Hold the whole booking for correction and match other valid bookings |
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
2. Maximize swimmer coverage.
3. Preserve verified continuity using the agreed claim priorities.
4. Resolve tied shortages under Decisions 18–19 before optimizing
   compatibility for the selected bookings.
5. Find the maximum swimmer-weighted average.
6. Retain outcomes within two percentage points of that maximum.
7. Maximize the lowest individual score among those outcomes.
8. Prefer familiar instructors within the five-point individual tolerance.
9. Break remaining ties deterministically.

The tolerances do not add together. For three private bookings, scores of
90, 60 and 75 average 75%. Scores of 95, 58 and 80 average about 77.7%.
Choose the second outcome. The first exceeds the two-point limit even
though it improves the weakest score and preserves familiarity at 90%.

### Decisions 1–3 and 6–7 · Coverage and claim ordering

First enforce mandatory constraints and protect valid Keep assignments.
Then **maximize the number of swimmers assigned across the slot**. A fixed
pair counts as two swimmers and stays together. Automatically give up
continuity when needed to reach maximum coverage. Flag each such change
and explain why it was necessary. No separate approval is required.

At equal coverage, preserve continuity before optimizing compatibility.
When eligible bookings compete for the same instructor, **stronger teaching
history takes priority. If teaching history ties, prefer a private booking
over a semi-private booking.** Booking type alone cannot displace stronger
history. This rule applies to competing continuity claims only. It gives no
private preference to bookings without history.

Across the whole slot, compare preserved booking claims from strongest
to weakest, using the individual relationship and private tie-break rules
above. At the first difference, the stronger claim wins. If one list is
an exact prefix of another, prefer the additional preserved claim.
At equal swimmer coverage, a 20-session claim beats claims of 19 and 18
combined. Neither total sessions nor number of claims overrides the
strongest differing claim.

For equal claims, apply the remaining steps of Decision 16. When different
bookings would go unstaffed, resolve the shortage independently of scores
first. For the same staffed bookings, compare whole-slot compatibility
subject to fairness and familiarity. Flag the dispute for review.

Each swimmer's most recent regular instructor has the continuity claim.
Measure its strength by the duration of their current uninterrupted
relationship. A change of regular instructor starts a new count. Temporary
cover alone does not reset it. Earlier instructors remain familiar
alternatives, subject to eligibility.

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

### Coverage acceptance example

Emily previously had Alice for 20 lessons and can swim with Alice or Bob.
James needs adapted instruction and only Alice qualifies. Assign Alice to
James and Bob to Emily. Explain that retaining Alice for Emily would leave
James unassigned. If staff explicitly Keep a valid Emily–Alice assignment,
preserve it and show James as unassigned with the reason.

### Decision 8 · Partners with different regular instructors

When both instructors qualify for the whole pair and either choice
preserves maximum coverage and valid Keep assignments, prefer the longer
current relationship. Resolve ties under Decision 16.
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
competing claims. Otherwise use comparable scheduled slots with confirmed
instructors and label that evidence as scheduled. Never count duplicate
records twice or assume enrollment proves attendance. Use term information
for chronology and gaps without converting terms into lesson counts.
If no common reliable measure exists, flag insufficient history for review.
Missing evidence does not establish a tie.

### Decision 10 · Unordered history

If several previous instructors are known but their order is unreliable,
continue matching and flag `ambiguous_teaching_history`. Retain each
eligible former instructor as a familiar alternative. Give none an
automatic continuity claim. Verified continuity takes precedence. Staff
can correct the source history and regenerate.

For example, unordered counts of 20, 10 and 5 with three instructors
establish familiarity with all three. Neither the largest count nor row
order identifies the most recent regular instructor. Reordering the rows
must leave the result unchanged.

### Owner-approved history example

After 20 lessons with Alice followed by four with Bob as the new regular
instructor, Bob holds the continuity claim based on his four lessons.
Alice remains a familiar alternative. If Alice later becomes the regular
instructor again, her earlier 20 lessons do not carry into the new count.
This example assumes verified chronology and uses lessons for illustration.

### Decision 4 · One-term grace period, 20 December 2026

Preserve continuity through one confirmed missed regular registration term.
The gap adds no teaching history. After two consecutive missed regular
terms, the previous instructor remains a familiar alternative and loses
automatic continuity priority. Manager confirmation is pending.

Individual absences, scheduled holidays, summer breaks, temporary cover
and changes of lesson day or time do not break continuity. A permanent
replacement starts a new relationship. Missing export records alone do
not establish a missed term.

For example, a swimmer taught by Alice through winter who skips spring
and returns in fall retains continuity with Alice. Summer adds no missed
term. If the swimmer also skips fall and returns the following winter,
Alice is a familiar alternative only.

### Decision 18 · Staffing shortages

When maximum coverage still leaves bookings open, preserve valid Keep
assignments and verified continuity priorities. If different sets of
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

### Decision 17 · Missing personality assessments

Use the existing Non-Response / Unknown type as a neutral placeholder.
It has no colour or style preferences. Missing assessment data must neither
increase nor decrease assignment priority, including during shortages.
Apply eligibility, Keep, coverage and verified continuity as usual.
Preserve evidence of familiarity without inventing a compatibility gap.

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

With eligibility, valid Keep assignments, maximum coverage and continuity
priorities preserved, find the best swimmer-weighted slot average from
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
| Current RSS level | Relevant bookings confirmed by staff |
| Instructor request | Current booking or explicitly selected bookings |
| Teaching history | Relevant history for this review |
| Booking membership or scheduled time | Require correction at the source |

Mark manual corrections visibly. Keep them local to the review unless
explicitly saved through an approved persistence workflow. Never write
back to Jackrabbit. Revalidate affected records, recalculate affected
slots and preserve valid locks under Decisions 21, 23 and 26.

For example, if two bookings lack a level and a third records RSS 4,
preview all three when staff propose RSS 5. Filling only missing values
updates the first two and preserves RSS 4 on the third. Cancelling leaves
all three unchanged.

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
| Unassigned booking, shortage draw without a common term, continuity dispute or compatibility below 50% | Resolve or explicitly acknowledge |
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
type and each swimmer's RSS level and age or age category. Include swimmer
and instructor IDs only in management reports. Keep teaching accommodations
out of exports until the aquatics manager confirms which details each audience may
receive. Then include only approved teaching instructions.

Keep compatibility scores and continuity disputes in the management
analysis report and parent preferences in restricted review. Exclude raw
medical information and raw Jackrabbit notes from all reports.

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
| Invalid pair | Correct the source booking |
| Overlapping slots | Review slot selection |
| Solver failure | Retry the affected slot |

If two of nine instructors qualify and both are assigned, show two eligible
and zero free. Do not report that nobody qualifies. Never suggest bypassing
qualifications or splitting a fixed pair. Keep blocked and failed slots
distinct from confirmed staffing shortages.

## Required migrations

After the agreed application functionality is implemented, complete both
migrations as part of this build.

- Migrate the frontend technology and redesign the interface around the
  multi-slot workflow, corrections, review flags, locks and reports.
- Replace CP-SAT with minimum-cost flow. Use the same synthetic cases to
  verify eligibility, coverage, continuity ordering, fairness, deterministic
  results and explanations before switching. Benchmark runtime and compare
  implementation complexity. Preserve the agreed rules if the formulation
  requires additional optimization steps.

## Deferred scope

Defer saved review drafts, ZIP packaging, availability exceptions, structured
request administration, additional program rules and automatic interpretation
of substitutions. Keep existing recovery and mandatory exclusions intact.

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

Verify that the source identifies a private booking versus a semi-private
booking with a vacant place. Preserve actual membership for coverage. Do
not infer purchase type from headcount or grant unsupported private priority.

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
