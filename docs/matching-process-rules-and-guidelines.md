# Aqua Essence Matching Process Rules and Guidelines

This document describes how the current matching process works in the Python
CP-SAT production pipeline. The discontinued C++ and experimental legacy
solvers are not part of the active application.

**Scope update — 7 September 2026:** the [product contract](product-contract.md)
defines the release workflow: fixed swimmer/pair roster rows, blank instructor
assignments, and a supplied available-instructor pool for one time slot. Some
implementation details below describe the transitional candidate; they do not
authorize regrouping swimmers or restoring the archive's instructor-first input.

## 1. Purpose

The system assigns swimmers to instructor-led class slots for the Ready, Set, Swim! program.

The matching process tries to:

1. Preserve swimmer-instructor continuity when appropriate.
2. Fill as many swimmers as possible.
3. Respect hard safety and routing constraints.
4. Optimize personality/teaching-style compatibility.
5. Produce explainable results for staff review.

## 2. Main Inputs

The solver expects a request containing paths to these CSV files:

- `classes.csv`
- `swimmers.csv`
- `instructors.csv`
- `historical_pairings.csv`
- Reference CSVs:
  - `personality_colors.csv`
  - `instructor_styles.csv`
  - `swimmer_types.csv`
  - `swimmer_type_color_rankings.csv`
  - `swimmer_type_style_rankings.csv`

## 3. Class Data Rules

Each roster row represents one booked individual or pair in the same 30-minute
slot. Provide a unique `class_id`, `day_of_week`, `start_time`, `end_time`,
`swimmer_1_id` and optional `swimmer_2_id`. Keep IDs as strings, including leading
zeroes. Each swimmer belongs to at most one booking. An instructor can teach at
most one booking. Choose **Keep** or **Reassign** for existing instructors.

Generation requires explicit membership columns. For Jackrabbit data, import
the bundle with active enrollment links. A class template by itself cannot
establish membership. Only internal solver callers can use the legacy workflow.

A class with empty membership stays visible for review. Missing swimmer profiles
or required values leave the entire affected booking unassigned. Correct malformed
IDs, repeated membership, invalid schedules and invalid RSS levels before running
the matcher. Whenever both values are known, paired swimmers may differ by at
most one RSS level and two years, even if another field is missing.

Day abbreviations are normalized:

- `Mon` -> `Monday`
- `Tue` -> `Tuesday`
- `Wed` -> `Wednesday`
- `Thu` -> `Thursday`
- `Fri` -> `Friday`
- `Sat` -> `Saturday`
- `Sun` -> `Sunday`

Times with `AM` or `PM` are normalized to 24-hour format:

- `07:30 AM` -> `07:30`
- `06:30 PM` -> `18:30`

Times already in 24-hour format are kept as-is.

## 4. Jackrabbit Class Export Rules

The FastAPI backend can detect and convert Jackrabbit/partner class exports before solving.

The expected partner class columns include:

- `Location`
- `Class`
- `Status`
- `Session`
- `Start Date`
- `End Date`
- `Days`
- `Start Time`
- `End Time`
- `Instructors`
- `Cat 1`
- `Open`
- `Size`

Conversion preserves active class IDs and instructor identities, including
classes with no assigned instructor. The bundle importer combines matching class
metadata across instructor rows, deduplicates active enrollment links, and keeps
archived links separate for history. Conflicting membership, unknown enrollment
status and groups with more than two swimmers require correction.

## 5. Swimmer Data Rules

Each swimmer row contains:

- `swimmer_id`
- `first_name`
- `last_name`
- `swimmer_type_id`
- `skill_level`
- `age`
- `has_special_needs`
- `notes`
- `pair_id`

Fixed-roster generation ignores legacy `pair_id` values. Only the class
membership columns determine which swimmers share a booking.

The canonical Non-Response / Unknown type is ID 8 (see `core/swimmer_types.py`).
Missing/unrecognized types are normalized through the configured non-response
lookup; `0` is not the canonical stored ID. Matching remains possible using
the non-response rankings, and affected matches carry
`non_response_swimmer_type` for staff review.

## 6. Instructor Data Rules

Each instructor row contains:

- `instructor_id`
- `first_name`
- `last_name`
- `primary_color_id`
- `secondary_color_id`
- `primary_style_id`
- `secondary_style_id`
- `is_team_captain`
- `can_teach_NL`
- `can_teach_babies`
- `can_teach_adults`
- `can_teach_adapted`

The solver uses capability flags for hard constraints and color/style IDs for compatibility scoring.

Captains have baby, adult and adapted teaching capabilities, as confirmed by
the owner. Enabling Captain in the instructor panel intentionally enables all
three capability fields; this is expected behavior.

## 7. Reference Data Validation

The loader validates:

- instructor color IDs exist in `personality_colors.csv`
- instructor style IDs exist in `instructor_styles.csv`
- swimmer type IDs exist in `swimmer_types.csv`

The ranking loader validates:

- every swimmer type has a complete ranking for all 4 colors
- every swimmer type has a complete ranking for all 6 teaching styles
- each ranking set is a valid permutation

## 8. Matching Pipeline Overview

The Python CP-SAT solver runs in three phases:

1. Phase 1: Continuity matching
2. Phase 2: Compatibility optimization
3. Phase 3: Explainability, confidence, reports, and output files

The final output includes:

- `result.json`
- `classes_filled.csv`
- `report.txt`
- optional `matching_report.pdf`
- `profiles.json`

## 9. Hard Constraints

### HC-1: Capacity

Each instructor/class slot can receive at most one entity.

An entity is either:

- one individual swimmer, or
- one pair of swimmers.

An individual swimmer can be assigned to at most one instructor.

A pair can be assigned to at most one instructor.

Swimmers may remain unassigned if no legal capacity exists.

### HC-2: Adapted Routing

In every assignment phase, swimmers with `has_special_needs = True` can only be assigned to instructors where `can_teach_adapted = True`.

For pairs, if either swimmer has special needs, the instructor must be adapted-capable.

Continuity does not override adapted qualification. A blocked continuity
relationship falls through to eligible alternatives or remains unassigned.

### HC-3: Age Routing

Baby swimmers are swimmers younger than 2.5 years.

Baby swimmers require `can_teach_babies = True`.

Adult swimmers are swimmers aged 18 or older.

Adult swimmers require `can_teach_adults = True`.

For pairs:

- if either swimmer is a baby, the instructor must be baby-capable
- if either swimmer is an adult, the instructor must be adult-capable

Continuity does not override age routing.

### HC-4: Pair Compatibility

The configured pair limits are:

- max RSS level difference: 1
- max age difference: 2 years

The loader rejects invalid pairs; every assignment phase and the final validator
also enforce these limits. Upstream pairing validity is expected but still
validated. The app does not repair an invalid pair by splitting or regrouping it.

## 10. Notes Rules

The notes parser recognizes these keywords:

- `prefer <instructor name>`
- `avoid <instructor name>`
- `no <instructor name>`
- `always <instructor name>`
- `never <instructor name>`

Notes are parsed by semicolon-delimited clauses.

Examples:

- `prefer Synthetic Instructor A`
- `avoid Synthetic Instructor B`
- `always Synthetic Instructor A; never Synthetic Instructor B`

`no` is treated as a synonym for `avoid`.

Use full instructor names. Fixed-roster exclusions ignore letter case.
Preferences require the exact spelling and case.

### Notes in Phase 1

Continuity is skipped if notes say `avoid` or `never` for the previous instructor.

The swimmer then goes to Phase 2.

### Notes in Phase 2

`avoid` and `never` become hard exclusions.

An excluded instructor cannot be assigned to that swimmer.

For pairs, if either swimmer blocks an instructor, the pair cannot be assigned to that instructor.

`prefer` adds a compatibility boost.

`always` adds a larger compatibility boost.

Current-code note:

`always` is a strong preference boost, not an absolute hard assignment requirement in Phase 2.

## 11. Phase 1: Continuity Matching Rules

Continuity runs first when enabled.

It uses `historical_pairings.csv`.

It is greedy and deterministic.

Instructor capacity starts at 1 for every instructor.

The phase separates swimmers into individuals and pairs.

### Individual Continuity

Individuals with history are processed before individuals without history.

Individuals with history are sorted by `num_sessions` descending.

The swimmer is assigned to their previous instructor if:

1. notes do not block that instructor,
2. age routing allows the match,
3. adapted routing allows the match,
4. the instructor still has capacity.

If assigned:

- the instructor capacity becomes 0
- the match type is `continuity`
- `num_sessions` is retained for explanation

If blocked:

- the swimmer goes to Phase 2
- flags may be recorded, depending on the reason

### Pair Continuity

A pair receives continuity only if both swimmers have history with the same previous instructor.

If both swimmers share the same previous instructor, the pair is assigned if:

1. notes do not block the instructor,
2. age routing allows both swimmers,
3. adapted routing is satisfied for both swimmers,
4. the instructor still has capacity.

The pair's continuity session count is the minimum of both swimmers' historical session counts.

If the shared instructor was already taken by an individual continuity claim:

- both swimmers are marked as disputed
- continuity conflict flags may be added
- the pair goes to Phase 2

Pairs without shared continuity go to Phase 2.

## 12. Phase 2: CP-SAT Compatibility Optimization

Phase 2 receives:

- swimmers not assigned in Phase 1
- instructors still available after Phase 1

It uses Google OR-Tools CP-SAT.

The model creates binary decision variables:

- `x[swimmer, instructor]` for individual assignments
- `y[pair, instructor]` for pair assignments

The solver accepts `OPTIMAL` or `FEASIBLE` solutions.

If no feasible assignment exists, it returns no Phase 2 matches.

### Phase 2 Objective

The objective is:

1. maximize the number of assigned swimmers first
2. then maximize compatibility score

This is implemented by giving assignment count a weight larger than any possible compatibility improvement.

That means one extra assigned swimmer outweighs a better compatibility arrangement among fewer swimmers, subject to all hard constraints.

Pairs count as two assigned swimmers.

### Low compatibility review

The default `min_auto_assign_score` is 0.0. Legal individual and fixed-pair
matches below 50/100 remain eligible for assignment. Phase 3 adds the
`compatibility_below_50` flag with review severity and a reassignment review
action. Exactly 50 does not trigger this flag. Qualifications remain mandatory.

The flag uses the reported compatibility score, including existing note boosts;
for a pair this is the reported pair score. Confidence remains a separate signal.

Internal callers can still explicitly override `min_auto_assign_score`. Such an
override filters lower-scoring candidates and can produce the existing
`below_min_auto_assign_score` unassignment diagnostic. It is not the default
release policy.

### Phase 2 Time Limit

If `max_time_seconds` is provided in config and is positive, it is used.

Otherwise:

- up to 75 entities and 75 instructors: 20 seconds
- up to 250 entities and 250 instructors: 30 seconds
- up to 450 entities and 450 instructors: 45 seconds
- larger: 60 seconds

`num_workers = 0`, which lets OR-Tools use available cores.

## 13. Greedy Solution Hint

Before solving, the CP-SAT model receives a greedy hint.

The hint:

1. builds feasible options for each individual and pair
2. sorts entities by:
   - fewest feasible instructors first
   - pairs before individuals when feasibility is tied
   - higher best score when still tied
3. assigns each entity to the highest-scoring still-available instructor
4. passes those tentative assignments as CP-SAT hints

The hint does not force the final solution.

It only helps the solver find a good feasible solution faster.

## 14. Compatibility Scoring

Compatibility is ranking-based, not binary.

Each swimmer type ranks:

- 4 personality colors
- 6 teaching styles

Rank 1 is best.

Ranks are converted to points:

- color points = `4 - (rank - 1)`
- style points = `6 - (rank - 1)`

### Color Score

Instructor primary and secondary colors are scored.

Weights:

- primary color: 2.0
- secondary color: 1.0

Color raw score is normalized to 0-100.

Normalization assumes primary and secondary colors differ:

- best: rank 1 primary plus rank 2 secondary
- worst: rank 4 primary plus rank 3 secondary

### Style Score

Instructor primary and secondary styles are scored.

Weights:

- primary style: 2.0
- secondary style: 1.0

Style raw score is normalized to 0-100.

### DIA Style Rule

If the instructor's primary style code is `DIA`, the scorer uses a special Do-It-All rule.

For DIA:

- primary style rank is replaced by a universal bonus of 3.0
- secondary style receives an enhanced weight of 2.0
- DIA-specific normalization bounds are used

### Final Individual Compatibility

Final compatibility is:

- 50% color score
- 50% style score

The result is rounded to two decimals.

### Pair Compatibility

For pairs:

1. score swimmer 1 with the instructor
2. score swimmer 2 with the instructor
3. combine using harmonic mean

Formula:

`pair_score = (2 * score1 * score2) / (score1 + score2)`

If either score is zero, the pair score is zero.

The harmonic mean penalizes lopsided pairs where one swimmer fits much worse than the other.

## 15. Notes Boosts

After base compatibility scoring:

- `prefer` adds 15 points
- `always` adds 40 points

Scores are capped at 100.

For pairs, the solver uses the maximum applicable boost from either swimmer.

## 16. Phase 3: Explainability and Confidence

Phase 3 annotates every match with:

- instructor object
- `instructor_name`
- confidence score
- detailed explanation
- short reason summary
- review flags

Continuity explanations state the previous instructor relationship and session count.

Compatibility explanations include:

- assigned swimmer(s)
- assigned instructor
- compatibility score
- positive signals
- considerations
- top alternative instructors considered

## 17. Confidence Formula

Confidence is not the same as compatibility.

Compatibility decides Phase 2 optimization.

Confidence estimates how much human review the result needs.

### Signal 1: Base Confidence

Continuity matches start at 90.

Compatibility matches use tiers:

- compatibility >= 75: base 80
- compatibility 50-74: base 65
- compatibility 25-49: base 45
- compatibility < 25: base 25

### Signal 2: Margin Bonus

For compatibility matches:

`margin = top_score - second_best_score`

`margin_bonus = min(10, margin / 5)`

Current-code note:

The confidence function expects `top_score` and `second_best_score`, but the current CP-SAT extraction path does not populate them in the match dict. In that case, the margin defaults to zero.

### Signal 3: Pair Weakness Penalty

For pairs:

1. calculate harmonic mean of individual scores
2. compare it to the weaker swimmer's score
3. subtract half of the difference if positive

This penalizes pair assignments where the combined score hides weakness for one swimmer.

### Signal 4: Dispute Penalty

If a swimmer was involved in a continuity dispute, subtract 10.

This mainly applies when pair continuity lost to an individual continuity claim.

### Signal 5: Forced Assignment Penalty

For compatibility matches, if the swimmer has one or fewer eligible instructors under HC-2 and HC-3, subtract 5.

Final confidence is clamped between 0 and 100.

## 18. Confidence Categories

Confidence categories are:

- 90-100: Excellent
- 80-89: Strong
- 70-79: Good
- 60-69: Moderate
- 50-59: Weak
- below 50: Poor

Matches below 70 are listed as requiring review in the summary report.

## 19. Review Flags

The system uses shared flag vocabulary from `core/flag_vocabulary.json`.

Flags can come from:

- continuity blocked by adapted, baby, or adult capability
- continuity capacity conflicts
- continuity pairing conflicts
- forced assignments
- adapted swimmer with only one adapted-capable instructor in the pool
- best legal match below the minimum auto-assign score
- non-response swimmer type (swimmer_type_id = 0 — survey data missing, staff should update)

For each completed class row, the output includes:

- `flag_codes`
- `flag_summary`
- `review_action`
- `review_severity`

Highest-severity flag controls the primary review action.

## 20. Output CSV Rules

The solver writes `classes_filled.csv`.

For assigned classes, it includes:

- class ID
- day
- start/end time
- instructor name
- instructor ID
- class level
- swimmer names and IDs
- match type
- compatibility score
- match confidence
- match reason
- continuity dispute flag
- review flags and actions

For pair assignments:

- class level is the lower/minimum RSS level of the two swimmers
- swimmer 1 and swimmer 2 columns are populated

For individual assignments:

- class level is that swimmer's RSS level
- only swimmer 1 columns are populated

For unfilled class slots:

- Fixed bookings retain their original swimmer IDs and have a blank instructor ID.
- `match_reason` contains the booking explanation and `match_reason_code` contains
  the corresponding stable code.
- Review severity follows the booking's flags.

Rows are sorted by match confidence ascending, with empty confidence rows treated as high priority after assigned low-confidence rows.

## 21. Result JSON Rules

The wrapper writes `result.json` with:

- `ok`
- `result_files`
- `summary`
- `matches`
- `unassigned`

For each match, the JSON includes:

- match type: individual or pair
- instructor ID and name
- confidence
- compatibility score
- reason
- reason summary
- match type: continuity or compatibility
- explanation
- continuity dispute flag
- swimmer IDs and names

For unassigned swimmers, it includes:

- swimmer ID
- swimmer name
- skill level
- age
- special-needs flag
- reason

## 22. Unassigned Reason Rules

For fixed rosters, each entry in `unassigned_groups` includes `class_id`, its
ordered member `ids`, and the shared `reason_code`, `reason` and
`reason_details`. The same reason fields appear on each member's `unassigned`
entry. The details use string IDs and omit request and needs text.

| Code | What the run established |
| --- | --- |
| `missing_required_information` | Required booking information or a usable pool is missing. The `missing_information` map identifies the missing fields. |
| `qualification_failure` | No usable instructor meets the whole booking's qualifications. `requirements` lists gaps by qualification and swimmer. |
| `request_exclusion` | Blocking requests rule out every qualified instructor. `blocking_swimmer_ids` identifies swimmers whose requests block qualified instructors. |
| `capacity_shortage` | At least one instructor is eligible and the entire usable pool is occupied. |
| `competing_assignment` | Some of the usable pool is idle and every eligible instructor has another booking. `competing_assignments` lists the class IDs and the existing match types (`pre-assigned`, `continuity`, or `compatibility`). |
| `below_min_auto_assign_score` | The run's configured score floor prevents each idle eligible instructor from being auto-assigned. |
| `unassigned_with_eligible_instructor` | At least one idle instructor meets the booking requirements and score floor. The result provides no proven blocker. |

Diagnosis uses the selected usable pool and completed assignments. It checks
qualifications before exclusions and occupancy. It preserves specific
missing-field reasons from validation. Recovery can still display older results
with only a reason string. A successful proposal may contain zero assignments.

## 23. Operational Guidelines

Use `python start.py` to launch the current application. The FastAPI app and
application factory are defined in `backend/server.py` and
`backend/application.py`.

Use the Python CP-SAT solver for production behavior.

Discontinued graph, greedy, and C++ implementations are not production fallback
solvers. Keep the existing CP-SAT worker boundary.

Keep scoring weights in `core/scoring/config.py`.

Keep solver thresholds and confidence settings in `solvers/python_cpsat/engine/config.py`.

Do not hardcode weights or thresholds inside phase logic.

Regenerate or validate CSV data before solving if reference IDs change.

The production loader rejects non-finite ages, ages outside 0–100, RSS skill
levels outside 1–12, duplicate entity IDs, malformed pair groups, and pairs
that violate HC-4. Missing baby, adult, or adapted instructor qualifications
default to `false`; staff must explicitly confirm those safety capabilities.

Review all matches below 70 confidence.

Review all matches with non-empty flag codes.

Review continuity qualification blocks and correct stale instructor capability records when necessary.

Manually review continuity disputes.

Manually review forced assignments where only one legal instructor exists.

Do not assume `always` in notes is a hard constraint; current code treats it as a strong score boost.

HC-4 age/level pair validation is enforced in every assignment phase and by the final result validator.

## 24. Jackrabbit Session Cycle

The full session cycle for Jackrabbit-sourced data:

1. **Capture in Jackrabbit:** Use the browser extension on the Students and AllClasses pages. Use the Staff page when historical continuity data is needed.
2. **Download one bundle:** Choose **Download Aqua Essence bundle** to create `aqua_essence_jackrabbit_export.json` (format version 1).
3. **Import in desktop:** Choose **Import export**. The app validates and converts the bundled students, classes, and staff CSVs, selects the sources, adds only missing instructors, and imports historical pairings.
4. **Review incomplete fields:** Resolve any swimmer whose `Skill Level` or special-needs value was not exported. Complete new instructor identities and review non-response swimmer types. Incomplete instructors stay out of matching. Other eligible instructors can still teach complete bookings.
5. **Generate:** Run the matcher after the source readiness indicators are valid.

### Fields that still need review

| Data | Status |
|---|---|
| Instructor teaching/profile attributes | Jackrabbit staff identities are bundled or supplemented from class xIDs. Missing color, style, status, position, and qualification values remain incomplete without overwriting curated database profiles. Incomplete profiles cannot be matched until an operator completes them. |
| Historical pairings | Bundled when staff history has been captured; otherwise the pairing CSV is header-only. |
| `swimmer_type_id` | Not exported. Defaults to 0 (non-response) until survey data is linked. |
| `skill_level` (RSS level) | Uses exported `Skill Level` only. A blank value keeps that booking unassigned for review. |
### Current-run corrections and slot checks

Fixed-roster generation and bundle import validate one common day and a
30-minute interval. Mixed slots and invalid or missing schedule fields require
correction before matching. The worker repeats this scope validation.

The manager can use **Edit swimmers** to complete current-run profile fields,
including survey type and explicit adapted needs. Saving does not change IDs,
pairs, original source files or existing results. Rerun matching to apply the
edited source; a new import does not reuse the edits. Unknown values remain
unknown and affected groups retain their review flags until corrected.
### Unordered history and alternative comparisons

When the current run's supplied history gives a swimmer different instructors without
reliable chronological order, omit that swimmer's continuity claim and flag
`ambiguous_teaching_history`. Continue compatibility matching for the fixed
group. Same-instructor records establish one relationship retaining supplied
session counts: sum distinct selected sessions, counting exact duplicate rows
once. Larger counts retain their existing continuity priority. Do not interpret
this aggregation as proof of chronological or consecutive teaching.

New runs copy the selected reference files into the job and record a manifest.
XAI uses those copies. Alternative comparisons check both swimmers, qualification
and note exclusions, and whether the instructor already has another group.
Pair scores use the harmonic mean; comparisons do not apply assignments.
