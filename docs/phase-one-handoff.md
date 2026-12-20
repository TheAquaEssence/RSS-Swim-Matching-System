# Four-file handoff verification

Run `python -m pytest -q backend/tests/test_{handoff_v2,jackrabbit_bundle,jackrabbit_roster,csv_import,history_sources}.py`
in Bash with a fresh temporary AQUA_APP_DATA_DIR. The synthetic v2 JSON in
[fixtures](../backend/tests/fixtures/synthetic_handoff_v2.json) came from the
independently run bundle builder. To repeat upstream, use the four tables as
input objects, repeat an active link with an instructor and one archived link,
and export at the fixture timestamp. Exchange only the JSON file.

| Payload | Observed boundary |
| --- | --- |
| Students | Detail and bulk capture use the first displayed skill. No current/attained status, completeness or assessment. V2 distinguishes captured, verified blank, failed and uncaptured text. Failed needs remain unknown. V1 blank needs lack verification. |
| Classes | Session and date bounds describe registration. Open and size cannot establish private purchase versus a vacant pair place. Multiple instructor rows can describe one fixed booking. |
| Staff | Padded identities and roles survive. The instructor flag establishes neither availability nor qualifications. |
| Pairings | Two unique active links form one pair. Three distinct archived class links in one term survive builder deduplication. Phase 1 reduced them to one count. Phase 2 preserves all three links through both paths, including repeat import, with no lesson count. Neither path proves attendance or identifies dated lessons or substitutions. |

The legacy Reassign run without history checks the second member's adapted
requirement, both padded IDs, the filled CSV and PDF text. The independent
exporter suite checks truncated, changing and repeated enrollment pages.
V2 has no page manifest. The importer cannot establish source completeness.
These checks cover source builds and synthetic data only.

## Separate authorized pilot

1. Confirm workstation and one completed 30-minute slot with the operator.
   Follow [pilot privacy rules](privacy-and-data-retention.md#authorized-operational-pilots).
   The operator signs in. Keep the session read-only and use a fresh database.
2. Reconcile page totals, active and dropped enrollment, fixed pairs, vacancies,
   assignments and capture failures. Compare active and completed skill states.
3. Compare past enrollment and enrollment detail with both history paths for
   dates, actual teaching, gaps and substitutions. Record unknowns. Use no
   history if unverifiable. Keep the completed answer outside the solve.
4. Reconcile the confirmed pool, assignments, holds, CSV and PDF. Retain only
   aggregate findings under local retention rules. No writeback or publication.
