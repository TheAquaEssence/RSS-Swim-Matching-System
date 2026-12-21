# From Jackrabbit to a reviewed assignment

## First comparison with the manager

Use one completed 30-minute slot. Keep the manager's finished assignments
separate from the starting roster so the app cannot simply reproduce the
answer through Keep. Use a private local profile and the
[operational pilot rules](privacy-and-data-retention.md#authorized-operational-pilots).
The manager can provide a de-identified example with consistent IDs.

### Three questions for the manager

1. Can we use one slot you already matched, with its original bookings, the
   instructors you had available, their matching profiles and your final
   assignments, including anything left open or changed by hand? This gives us
   a comparison and the inputs needed to repeat it.
2. When Skills/Levels shows several unfinished levels, a completed program or
   no records, where do you check what the swimmer is learning for that booking?
   For a program outside RSS, how do you check that a pair belongs together?
   This determines which cases staff can correct and which still need review.
3. If prior teaching affected this slot, what record did you use, and what
   counts as a session together? An example involving a withdrawal, substitute
   or competing claim would help us check the history against your decision.

No other product decision is needed to test a complete RSS example. A run
without verified history can test parsing, eligibility and exports. It cannot
validate continuity.

## What to check

| Step | Evidence of success |
| --- | --- |
| Export and import | Select the Jackrabbit JSON once. The app parses its four CSV payloads. Reconcile the number of fixed bookings, members, pairs and existing assignments with the original slot. Check IDs including leading zeroes. |
| Select staff | Use the manager's list for this slot with saved profiles or a complete profile CSV. Check every excluded instructor. A staff directory, class assignment or certificate cannot establish the pool or the three teaching permissions. |
| Generate | Choose Keep or Reassign deliberately. Use only the reviewed history source. Check instructor uniqueness, qualifications for both members, unchanged membership and times, and all unassigned reasons. |
| Compare | Count exact agreements, different eligible choices, disputed continuity, incomplete inputs and unstaffed bookings. Review each difference with the operator. A different safe choice can be legitimate. |
| Download | Reopen the CSV and PDF. Check names, IDs in the CSV, totals, flags and reasons against the screen. Confirm the manager can tell who teaches each booking and which need attention. No Jackrabbit writeback. |
| Repeat for the week | Use dated manager-supplied lists with time windows. Reconcile each slot against the single-slot result with the same inputs and choices. Check blocked slots in the summary as well as generated bookings in the combined CSV. |

## Decisions already usable for this comparison

- Fixed individuals and pairs, a manager-supplied pool, optional selected
  history and mandatory qualifications are in the [product contract](product-contract.md).
  The weekly pilot repeats the slot workflow. Shift planning is outside this work.
- The [input rules](product-contract.md#subsequent-owner-clarification-integration-changes)
  cover descriptive Special Needs, failed capture, unknown swimmer type and
  profile ownership. Verify capture in the exporter. Staff should review
  ambiguous text and requests. A blank field after failed capture is unknown.
- Earlier discussions favour longer teaching relationships and visible
  disputes. Current private-first and shared-pair rules remain the comparison
  baseline. The discussions do not settle every tie, interruption or coverage
  trade-off. No historical preference overrides eligibility.
- The requested handoff is a reviewable proposal with CSV and PDF. A combined
  weekly CSV and slot summary are available in the pilot. Separate day PDFs,
  ZIP packaging and editable approvals can wait.

## Where the remaining questions belong

| Issues | Treatment |
| --- | --- |
| [18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18), [31](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/31), [108](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/108) | Use the three questions above. Reopen detailed policy questions only for discrepancies that affect a result. |
| [53](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/53) | The owner selected weekly matching and manager-provided availability. Test real batch size, breaks and output using a representative week when available. |
| [94](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/94), [109](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/109) | Keep current rankings, qualifications and request handling. Defer new administration and request categories. |
| [50](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/50), [51](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/51) | After the workflow baseline, redesign the frontend and replace CP-SAT with minimum-cost flow. Compare both on the same cases before switching. Preserve fixed groups, mandatory constraints, continuity rules and explicit unassigned outcomes. |
| [30](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/30), [52](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/52), [82](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/82) | Keep existing retention and deletion rules. Resolve workstation access, approved storage, signing and support with the organisation before deployment where required. |

The [decision register](decisions.md) retains the full proposals. Deferring a
question does not approve a policy change.
