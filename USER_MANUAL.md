# Aqua Essence desktop user manual

This guide covers the React desktop build. The first page is **Import files**.
For installation and storage support see [work PC setup](docs/work-pc-setup.md).

## 1. What The App Does

Aqua Essence assigns instructors to fixed booked swimmer groups for one
30-minute time slot. Staff supply the available instructor pool and choose
whether to keep or reassign existing instructors. The app does not change swimmer groups
or schedule shifts. See the [product contract](docs/product-contract.md).
The booked swimmers on each class row define the group. A legacy `pair_id`
column in the swimmer file does not change it.

The current candidate's internal file workflow uses:

- `classes.csv` to identify fixed roster rows and their swimmer IDs, with optional existing assignments
- `swimmers.csv` to provide the profiles referenced by those roster rows
- `instructors.csv` to identify available instructors and, in CSV mode, supply their profiles

For Jackrabbit bookings, import the export bundle with active enrollment links.
A standalone class export or a student's class name cannot establish membership.
The app can convert supported student and staff exports from `.csv`, `.xlsx`
and `.xlsm` files. Supply a fixed roster separately when using those files.

If you use Excel workbooks, the app reads the first worksheet in the file. If your export is not on the first sheet, save it as CSV first or move the export to the first sheet.

## 2. Starting The App

Run the Windows installer approved by your administrator. Open **Aqua Essence**
from the desktop or Start menu. The app starts its local matching service.
Close the window and wait for shutdown before restarting. No separate Python
installation or browser is required.

Your data is kept in your own Windows account, separate from the program. If the
app reports earlier data in a different folder, choose **Start empty** for a new
setup. To keep that data, choose **Close** and ask IT to follow
[work PC setup](docs/work-pc-setup.md#move-existing-data). The app makes no backup,
and Jackrabbit [cannot restore everything](docs/work-pc-setup.md#what-jackrabbit-cannot-restore).

If you have two shortcuts, use **Aqua Essence** with the blue wave icon. An
older **AquaEssence** shortcut pointing into `backend/build/Release` launches
the legacy program.

## 3. Core Files You Need

For **Separate files for one slot**, supply all three files below. A generic
class list alone cannot establish swimmer membership.

| File | Required | Purpose | Typical Source |
| --- | --- | --- | --- |
| `classes.csv` | Yes | Fixed swimmer/pair roster rows for one slot, with optional existing assignments | Prepared internal roster |
| `swimmers.csv` | Yes, currently | Profiles for the swimmers already booked in the roster | Enriched student data |
| `instructors.csv` | Yes | Lists only the instructors available for this slot | Selected IDs with saved profiles, or a full-profile CSV |

Choose teaching history in **Import**. Use **Tools → Settings** for reference file locations.

| File | Required | Purpose |
| --- | --- | --- |
| `historical_pairings.csv` | No | Preserves continuity with previous instructors |
| `swimmer_type_color_rankings.csv` | No | Color preference ranking for each swimmer type |
| `swimmer_type_style_rankings.csv` | No | Style preference ranking for each swimmer type |
| `personality_colors.csv` | No | Lookup table for instructor personality colors |
| `instructor_styles.csv` | No | Lookup table for instructor teaching styles |
| `swimmer_types.csv` | No | Lookup table for swimmer types |

## 4. How To Generate A Solution

### Step 1. Import

Choose **Import from** on the first page.

- **Jackrabbit bundle** uses the exported JSON and a separate list of available
  instructors. Supply instructor IDs for saved profiles or a full profile file.
  Staff in the export are not proof of availability. Check how blank values
  will be filled, resolve conflicting permissions and choose **Check files**.
  Compare usable, held and excluded bookings with the source. Review failed
  reads, missing links and proposed adjustments before proceeding.
- **Separate files for one slot** uses the roster, swimmers and instructors.
  Choose classes first because changing the roster clears the history choice.
  Choose swimmers and available instructors next. Check missing files or mixed
  demo and live sources before continuing.

Keep IDs as text, including leading zeroes. Choose saved teaching history,
a file for this run only or no history. For saved history, check the selected
terms. Archived enrollment alone does not establish a teaching relationship.
Review corrections before saving them. A change for the current run does not
update saved history. Saving profiles and assessments also requires confirmation.

### Step 2. Select slots

Open **Select slots**. Verify dates, recurring weekdays and the instructors
available throughout the selected time. Choose non-overlapping slots.
For existing assignments choose **Keep** or **Reassign**. A Keep locks an
eligible assignment. Reassign can return the same instructor without a lock.
Check each member of a pair. Resolve missing qualifications and conflicting
Keeps before continuing. Use **Check selection** for a bundle, confirm the
pool, then start matching. Recheck after changing files, people or choices.

**Stop after this slot** lets the current slot finish. Check and confirm the
remaining selection to continue. If one slot fails, inspect the reason and
retry that slot. Completed slots stay available. Never start a second copy
against the same data folder.

### Step 3. Review

Select **Review results**. Compare assigned bookings, assigned swimmers and
the number assessed. A missing assessment differs from a score of zero.
Use **Needs attention** and **Unassigned**, then open a booking to see both
swimmers, all warnings, history, competing bookings and possible instructors.
Check whether nobody qualifies or all eligible staff are occupied.

Preview a correction, reassignment or lock change and verify the affected
bookings before applying. Check the scope before any bulk action. Resolve
blocking issues and acknowledge warnings only after checking them. Undo is
limited to eligible changes in the current session. Match outdated slots
again and inspect the proposed replacements. A saved change may affect more
than the currently visible booking.

### Review assignments and confirm slots

**Finalize & export** groups open work under **Resolve**, **Acknowledge**
and **Optional**. Open an item to return to its booking. Confirming individual
assignments and locking them do not finalize a slot. Check the selected slots
in the finalization preview, including those that cannot be finalized.
Finalization protects the entire slot. Other slots remain open. Check for
unassigned bookings even on a finalized, incomplete report.

### Download reports

Choose **Reports** or **View reports**. Confirm the scope, report, audience,
format and **Finalized slots only** setting. Compare the preview count and
rows with Review. Management reports can include IDs and open bookings.
An individual instructor schedule omits internal IDs, scores and open work.
Never distribute a draft as final.

Use **Download CSV** or **Download PDF**, then choose an approved private
folder. Import CSV identifiers as text. Check mixed-script names in the PDF
against the UTF-8 CSV before printing. Canceling a save does not alter the
review. Check the destination before retrying a failed download.

After reopening, use **Tools → Prior results** for the latest single slot or
week. Recovered results are read-only. You can still inspect and download
them. Use **Tools → Explanations** for the latest single-slot scores and
alternatives. Existing dated pilot results stay under **Prior results**.
Save required files before replacing an import. Start a fresh import for
new work. Do not clear the data folder.

## 5. Jackrabbit Export Requirements

Select **Jackrabbit bundle** and choose `aqua_essence_jackrabbit_export.json`.
The importer accepts versions 1, 2 and 3. Supply a separate instructor pool.
Check the registration periods, class membership and warnings. For multiple
slots use one pool available throughout. The separate [dated availability
pilot](docs/jackrabbit-exporter.md#weekly-pilot-with-dated-availability) is a
command-line workflow.

Version 2 distinguishes a verified empty field from a failed or missing read.
General notes are not used for matching. Resolve unknown adapted teaching needs
in **Tools → Swimmer details**. Until then the booking needs an adapted-qualified
instructor. An empty Special Needs field in version 1 counts as unknown.

The development importer also accepts version 3 with its companion CSV. In
**Import files**, **Import decisions** lists what was recovered or excluded and
what needs a correction or acknowledgement. Finalizing a slot requires
acknowledging adjusted lesson times in it.

- The app recognizes RSS or Ready Set Swim anywhere in **CAT 1**, including semester
  labels such as **RSS spring 26/winter 27**. If blank, the class
  title can identify the program. A number in the title never sets a swimmer level.
- If CAT 1 says Water Fitness but the title says RSS, or neither field identifies
  a program, check the booking. Use **Confirm RSS for this booking** only after
  verifying it. Your confirmation applies to this booking in this import.
  Other programs stay excluded. Use **Import files** to review bookings
  skipped by a direct or dated-week import.
- Open **Confirm recurring starts** and tick each booking you have checked.
  Each tick confirms that booking's listed start across its own weekdays.
  The app checks duration separately. Review the original and proposed times
  under **Time adjusted**. Use **Return to source time** to undo a confirmation.
  A varying or unverified start still needs individual review.

The bundle must contain exactly these four embedded CSV files:

- `jackrabbit_students.csv` — required and must contain usable student rows
- `jackrabbit_classes.csv` — required and must contain usable class rows
- `jackrabbit_staff.csv` — optional data; a header-only file is valid
- `jackrabbit_pairings.csv` — active enrollment links and archived enrollment links;
  a header-only file is valid but provides no fixed swimmer groups

The app validates the headers for the selected version before changing the selected run
sources. It preserves quoted commas, doubled quotes, embedded line breaks, and
leading zeroes in every external ID. Active enrollment links form fixed
individuals or pairs. Repeated class rows with identical metadata are collapsed,
and existing instructors are retained for review. Before matching, choose
**Keep existing instructors**, **Reassign instructors**, or **Cancel**. Keeping
requires complete profiles and valid qualifications/capacity. Source files stay
unchanged. Multiple instructors on one group require correction or Reassign.
Conflicting metadata or groups
larger than two are rejected. Archived links alone cannot establish lessons taught.

After import, review every warning:

- A missing age, `Skill Level` or `Special Needs` value stays blank; Aqua Essence
  does not infer it from another field. Any nonblank Jackrabbit `Special Needs`
  text, including a single `0`, requires adapted teaching. Internal boolean
  fields keep their yes/no meaning.
- Imported swimmers use `Non-Response / Unknown` until intake or survey data is
  supplied.
- Staff data supplies identity only. Existing desktop-curated instructor
  profiles are preserved. New or partial instructor identities must have their
  colors, styles, and teaching qualifications completed in **Tools → Instructor profiles**
  for scored matches. Until then an unknown qualification rules the instructor
  out only for bookings that need it, and missing colors or styles leave a match
  unscored.
- A fixed group with missing required information stays together and unassigned
  while complete groups are matched. Review the reason in the results or export.
  The manager can optionally use **Tools → Swimmer details** to
  correct names, age and survey type. Leave unknown age blank.
- Set **Requires adapted teaching** to **Yes**, **No** or **Unknown**.
  Choose **Unknown** if the requirement is unresolved. Enter relevant guidance
  in **Adapted teaching details**. Editing this text leaves the requirement
  unchanged. General notes do not affect
  matching.
- **Tools → Swimmer details** also accepts a standalone Jackrabbit student export.
  Save each swimmer, then run matching again. Saving selects a new source copy
  without overwriting the imported file. Select a swimmer’s name in the results
  to review the profile saved for that run. Existing results do not change
  until matching is rerun. A new import does not reuse these edits.
- The editor preserves IDs and pair membership. Missing swimmer records or
  enrollment links still require a corrected import.
- For separate files, all fixed roster rows must describe the same day and 30-minute slot.
  Correct mixed slots, invalid times or missing schedule metadata before import
  or generation; the app cannot establish availability from an ambiguous slot.
- Invalid or duplicate optional historical-pairing rows are skipped and counted
  in the import warnings.

The app still supports selecting standalone internal or legacy partner files
manually. That is a separate compatibility workflow; it is not the Jackrabbit
Exporter 1.1.0 bundle contract.

## 6. Recommended Jackrabbit Export Checklist

For the normal desktop workflow:

1. Capture fresh students and classes with Jackrabbit Exporter 1.1.0 in the
   browser extension. Capture the available staff, active enrollment links and
   pairing history when available.
2. Choose **Download Aqua Essence bundle**.
3. On **Import files**, choose **Jackrabbit bundle**, select the JSON and the
   available instructors, choose history and check the files. Review the
   counts and warnings before selecting slots.

The bundle always contains all four version-1 CSV names. A header-only staff or
pairing file is accepted, but does not establish the available instructors or
registered swimmer groups.

Before running a real session, verify:

- The import summary reports the expected student, class, staff, and historical
  pairing counts.
- Every warning about missing special-needs values has been
  reviewed.
- Missing swimmer fields are completed, and every new instructor has an
  explicitly completed profile and teaching qualifications.
- Every multi-instructor class shows each expected Class ID/instructor ID row.
- The source summary shows the imported classes, swimmers, and database
  instructors as ready.
- Swimmer types, colors, styles, qualifications and rankings are current.

After generating, review flags, unassigned swimmers and weak individual matches,
then choose the reviewed reports and audience in **Import files**.

## 7. Editing Swimmer Types, Colors, Styles, And Rankings

Open **Tools**. Confirm the record ID before saving. If someone else changed
a record, compare their saved version with your draft before reapplying it.

- **Reference tables** manages personality colors, instructor styles and
  swimmer types. Check names, traits and IDs. Retire unused entries to
  preserve references from older records. Review any affected profiles.
- **Rankings** changes the order of preferences for each swimmer type. Use
  Move up or Move down, verify the order and save the relevant rankings.
- **Instructor profiles** manages saved staff and teaching permissions.
  Review selected people and fields before applying an import. Check the
  named import and any later edits before using **Undo last import**.
- **Swimmer details** edits the current single-slot source. **Assessments**
  manages saved survey results. Verify IDs before linking a proposed match.
- **Teaching history** manages saved evidence. **Settings** controls local
  file selections. Check the active sources again after saving a change.

### 7.6 Edit Profiles In The Selected Instructor File

Choose **Tools → Instructor file** and check the selected file and row.
Complete colors, styles and qualifications, then save. This changes the
selected source file. Keep an approved backup before editing. For changes
to saved staff records use **Instructor profiles** instead.

## 8. Review Flags

The app attaches review flags to matches and unassigned swimmers. These flags tell staff what needs attention after generation.

### Severity Levels

| Severity | Meaning |
| --- | --- |
| `info` | Not necessarily wrong, but worth noting |
| `review` | Staff should inspect this before finalizing |
| `urgent` | Needs direct policy or qualification review |

### Flag Table

| Flag code | Title | Severity | What it means | Recommended action |
| --- | --- | --- | --- | --- |
| `continuity_dispute` | Continuity dispute | `review` | More than one swimmer claimed the same continuity instructor, and this swimmer lost the tiebreak | Review the continuity tiebreak |
| `compatibility_below_50` | Low compatibility | `review` | Legal assignments below 50/100 are included and flagged; exactly 50 does not trigger this flag | Consider reassignment |
| `missing_required_information` | Missing information | `review` | A fixed group remains unassigned because required information is missing; see the specific reason | Optionally complete the information and run matching again |
| `insufficient_teaching_history` | Insufficient teaching history | `review` | No comparable lesson count is available | Check the selected records and their evidence |
| `continuity_displaced_for_coverage` | Continuity changed for coverage | `review` | Keeping the prior instructor would reduce coverage | Review the affected swimmers |
| `continuity_displaced` | Continuity changed | `review` | The solver could not confirm the reason within its time limit | Review the slot |
| `continuity_locked` | Instructor kept elsewhere | `review` | Another booking has a valid Keep | Check the Keep choice |
| `continuity_excluded` | Instructor excluded | `review` | Appears only in older results that read requests from notes | None |
| `continuity_unavailable` | Previous instructor unavailable | `review` | The instructor is outside the eligible pool | Review availability |
| `partial_continuity` | Partial continuity | `review` | One partner has the current relationship | Check both swimmers’ compatibility |
| `weak_individual_compatibility` | Low individual compatibility | `review` | One partner scores below 50% | Review the individual fit |
| `ambiguous_teaching_history` | Ambiguous teaching history | `review` | Different historical instructors have no reliable session order; continuity is skipped for the swimmer and compatibility matching continues | Optionally select an unambiguous teaching session and rerun |
| `forced_assignment` | Only one legal option | `info` | Only one legal instructor remained after constraints were applied | Confirm there was no better legal option |
| `uneven_pair_fit` | Uneven pair fit | `info` | One swimmer in a pair fits the instructor much better than the other | Review pair balance |
| `note_requested_assignment` | Note-requested assignment | `info` | Appears only in older results that read requests from notes | None |
| `continuity_capacity_conflict` | Continuity capacity conflict | `review` | Several swimmers claimed the same continuity instructor, but only one class slot was available | Review the continuity tiebreak |
| `continuity_blocked_by_adult_capability` | Adult capability blocked continuity | `review` | An adult swimmer had continuity, but that instructor is not adult-capable | Verify the instructor qualification record |
| `continuity_blocked_by_baby_capability` | Baby capability blocked continuity | `review` | A baby swimmer had continuity, but that instructor is not baby-capable | Verify the instructor qualification record |
| `continuity_pairing_conflict` | Pairing continuity conflict | `review` | A pair lost continuity because the prior instructor was assigned to a private continuity swimmer | Review the pairing decision |
| `non_response_swimmer_type` | Default swimmer type used | `review` | The swimmer used the `Non-Response / Unknown` type because survey data was not provided | Update the swimmer type |
| `default_instructor_profile` | Default instructor profile used | `review` | Appears only in older results that filled missing profile data with default values. Current runs keep the value unknown instead | Complete the instructor profile |
| `pre_assigned_instructor` | Pre-assigned instructor | `info` | Older compatibility input preserved an existing assignment; outside the blank-instructor release workflow | Verify that the correct input workflow was used |
| `registered_class_not_found` | Registered class not found | `review` | The swimmer's registered class name was not found in the selected classes file | Verify class registration |
| `registered_class_full` | Registered class full | `review` | The swimmer's class exists, but the fixed-roster import could not place them into that class row | Verify class registration |
| `adapted_swimmer_single_legal_instructor` | Single adapted-capable option | `review` | The adapted swimmer had only one legal adapted-capable instructor available | Confirm there was no better legal option |
| `below_min_auto_assign_score` | Below auto-assignment threshold | `review` | The best legal match was below the minimum auto-assign threshold | Review whether a manual override is appropriate |

## 9. Common Workflow Tips

- Use internal CSV files when you want the cleanest editing workflow for reference tables and rankings.
- Use Jackrabbit exports when you want the app to convert current operational data quickly.
- If instructors do not match, compare the exact IDs in the class roster, selected pool and profiles, including leading zeroes.
- If a run fails because registered classes do not match, refresh both the classes and students exports from the same Jackrabbit snapshot.
- Review all `review` and `urgent` flags before finalizing the schedule.
- Check every finalized slot and review any outstanding unassigned bookings.
- Treat `Non-Response / Unknown` swimmers as items that still need staff cleanup.
- Complete instructor profiles before generating. Unanswered qualifications limit which bookings an instructor can take.

## 10. Output Files

Each completed run creates a job folder under `jobs/` and may include:

- `result.json`
- `classes_filled.csv`
- `matching_report.pdf`
- `profiles.json`

These files are the source for the UI downloads, reports, and clickable profile
views. They can contain personal and support/medical information. App-owned job
folders are retained for 30 days by default; exports saved elsewhere are not
removed by Aqua Essence. Follow
[Privacy and Data Retention](docs/privacy-and-data-retention.md) for storage,
manual cleanup, and public-release rules.

## 11. Troubleshooting

### Matching is unavailable

Check the active import, missing source files, incomplete Keep choices and
availability confirmation. Review the blocked reason on the affected step.
After a startup error, close every instance and restart. If the problem
persists follow [work PC recovery](docs/work-pc-setup.md#if-the-app-does-not-start).
Do not delete the database, settings or jobs to repair the application.

### A swimmer was not rostered into the expected class

Check the active enrollment links in the bundle or the swimmer IDs on the
internal roster. Preserve leading zeroes. Class names alone cannot link
bookings. Correct membership in the source and import it again.

### Special-needs routing looks wrong

Check:

- the students export includes `Special Needs`
- `Notes` never drives this field
- the selected instructors file has accurate `can_teach_adapted` values

### An instructor's profile is incomplete

The run warnings list each incomplete profile and its missing fields. The
instructor stays available. An unanswered qualification rules them out for
bookings that need it. Missing colors or styles leave their matches unscored.

- With saved profiles: open **Tools → Instructor profiles**, select the
  instructor, complete the fields and save. Choose **Yes** or **No** for each
  qualification. **Not set** means nobody has answered yet.
- With a full-profile CSV: use
  [Edit instructor profiles](#76-edit-profiles-in-the-selected-instructor-file),
  or complete the columns in the file. Use `1` for yes and `0` for no. If you
  edit the file yourself and it has a `used_default_profile` or `profile_source`
  column, check every value in that row, then set that column to `0`.

Run matching again afterwards.

### Qualifications became "Not set" after an update

Earlier versions recorded an unanswered qualification as "no". The update sets
the baby, adult and adapted qualifications of every incomplete saved profile to
**Not set**, so nobody is matched on an unconfirmed value. Complete profiles keep
their answers.

Check these by hand, because the app cannot tell a guess from a real answer:

- complete saved profiles whose "no" came from an unticked box
- instructor files saved with the earlier **Edit styles and colors** editor,
  which filled blanks with default values

### The results look technically valid but not operationally ready

Check:

- continuity history
- swimmer type assignments
- instructor profile completeness
- review and urgent flags
