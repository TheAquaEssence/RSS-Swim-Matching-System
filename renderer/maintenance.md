# Maintenance, explanations and prior results

[Step 9I](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/173)
moves these screens into the opt-in preview under **Tools**. The original
renderer stays the default and keeps every screen. Both call the same local
endpoints and records. Matching rules, storage and the desktop bridge are unchanged.

[maintenance/index.tsx](src/maintenance/index.tsx) exports `maintenanceTools` and
`useMaintenance()`. The entry point passes the result to `App`. Each view works
without a matching run and shares only [shared.tsx](src/maintenance/shared.tsx).

## Behavior compared with the original

| View | Load and edit | Cancel and changed data | Import preview and save | Undo |
| --- | --- | --- | --- | --- |
| Instructor profiles | Same records. Unset qualifications stay unset. Only edited fields are sent. | Asks before discarding. An outdated save is refused and the draft stays. | Choose people and fields. Applies only the reviewed file against unchanged profiles. | Last import, by its number |
| Instructor file | Edits the selected CSV by row. IDs stay as written. | An outdated file is refused. Offers a reload. | Not offered in either | None in either |
| Swimmer details | Current single-slot files only | Refused while matching runs. The draft stays. | Not offered in either | None in either |
| Assessments | Same versions and dates | Restore and remove name the version seen | Every row and conflict is shown before saving | Use an earlier version. Full deletion needs the exact ID. |
| Teaching history | Rename or delete terms | Refused if the term changed | Shows each count. Replacing a saved count is confirmed separately. | None for a deleted term or a saved import, as before |
| Rankings | Reorder by button or keyboard. Retired values stay in place. | Refused if the table or ranking changed | Not offered in either | Discard before saving |
| Reference tables | Colors, styles and swimmer types | Same | Not offered in either | Undo a retirement before saving |
| Settings | Reference file choice, saved instructor pool and its gaps, operator name | A cancelled file dialog changes nothing | Uses the existing file validation | Use the default file |
| Explanations | Recorded score, flags, each swimmer and other instructors | A replaced run cannot explain another booking | Read-only | Not needed |
| Prior results | Latest single slot and latest week, including recovered weeks | Refresh keeps the last valid result after a failure | Existing CSV and PDF downloads | Not needed |

A recovered week is labeled read-only and has no edit actions. Explanations use the
recorded reason and score, as Review and the reports do. The recalculated breakdown is
separate, with a warning when the run used earlier scoring rules.

## Outdated edits

Load responses now carry a `version`, a digest of the saved values. A save, delete,
restore or import can send it back. If the saved values changed since, the service
answers 409 and writes nothing. Profiles use their existing `updated_at` value and
explanations use the `run` they were listed from. These fields are optional, so
the original renderer keeps its behavior. No version is stored.

Two responses differ from that rule. An outdated instructor file keeps its existing 400.
Applying an assessment import after its data changed now answers 409, previously 400.

## Separate entry points

These stay outside the maintenance views on purpose.

| Entry | Reason |
| --- | --- |
| `/xai/` dashboard and `/xai/static/` | Serves the original renderer until cutover. The preview has its own Explanations view. |
| `/xai/` what-if endpoints | No control uses them in the original dashboard or here |
| `/api/instructors/import`, `/api/generate_historical_pairings` | Service functions without a control in either renderer |
| `/api/profile/{type}/{id}` | The original's profile drawer beside a booking. Belongs with Review. |
| Class, swimmer and instructor files, bundle and weekly import, one-run history choice | Import step, [Step 9D](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/168) |
| Changing assignments, locks and weekly reasons | Review step |

## Recover from a failure

- **A view cannot load.** The last valid values stay visible. Correct the file or
  choose it again in Settings, then select **Try again**.
- **A save is refused.** Nothing was written and the draft stays. Reload, then
  repeat the edit against the current values.
- **The result of a save is unknown.** The request may have finished. Reload to see
  what was saved. Nothing is sent again automatically.
- **A wrong profile import.** Use **Undo last import**. It returns the changed
  profiles to their values before the import and discards edits made to them since.
- **The app closed during an edit.** Unsaved edits are lost. Saved records, rankings
  and results load after a restart or after the data folder moves.

## Return to the original

Quit the preview and start without `--react-renderer`. Records saved here are in the
same format, so nothing is converted. To remove this slice, revert its commits. It adds no
migration, stored format or saved setting.

## Checks

```sh
npm --prefix renderer test
npm --prefix renderer run build
python -m pytest -q backend/tests/test_maintenance_contracts.py
node desktop/tests/renderer-maintenance.smoke.cjs
```

The [smoke](../desktop/tests/renderer-maintenance.smoke.cjs) runs source Electron on
copied demo files in a temporary profile. It covers a profile import with a lost
reply, an outdated edit, a reference and ranking edit by keyboard, all ten views in
both themes at 1366, 980 and 683 pixels, native open and save dialogs, a missing source
file, a restart and a moved data folder. The renderer CI job runs it from source.

Not established here: a successful native file choice outside Windows (the bridge accepts only
Windows paths, so Linux checks the refusal), screen readers, forced colors, real display
scaling and packaged builds. A component test covers the
recovered week with a synthetic reply. The smoke recovers only a single slot.
