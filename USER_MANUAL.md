# Aqua Essence 0.2.0 User Manual

This manual explains how to prepare input files, run the application, review
the results, and maintain the reference data used by the matching system. It
covers Aqua Essence 0.2.0 and the development importer for Jackrabbit Exporter 1.1.0.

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

Run the Windows setup file (**Aqua-Essence-Setup-0.2.0-x64.exe**) once, then
use **Aqua Essence** on your desktop or in the Start menu. The app opens in its
own window and starts the matching service automatically. Closing the window
stops the service. No command prompt, browser, Python or other separate
software is needed. Press Alt for the menu bar.

Your data is kept in your own Windows account, separate from the program. If the
app reports earlier data in a different folder, choose **Start empty** for a new
setup. To keep that data, choose **Close** and ask IT to follow
[work PC setup](docs/work-pc-setup.md#move-existing-data). The app makes no backup,
and Jackrabbit [cannot restore everything](docs/work-pc-setup.md#what-jackrabbit-cannot-restore).

If you have two shortcuts, use **Aqua Essence** with the blue wave icon. An
older **AquaEssence** shortcut pointing into `backend/build/Release` launches
the legacy program.

## 3. Core Files You Need

The current candidate exposes these three internal input files. The intended
two-file roster/instructor workflow is being specified; it must still supply
the swimmer profiles required for scoring. Do not assume a generic Jackrabbit
class export already supplies a fixed roster in this format.

| File | Required | Purpose | Typical Source |
| --- | --- | --- | --- |
| `classes.csv` | Yes | Fixed swimmer/pair roster rows for one slot, with optional existing assignments | Prepared internal roster |
| `swimmers.csv` | Yes, currently | Profiles for the swimmers already booked in the roster | Enriched student data |
| `instructors.csv` | Yes | Lists only the instructors available for this slot | Selected IDs with saved profiles, or a full-profile CSV |

You can also supply these optional files in **Data & settings**:

| File | Required | Purpose |
| --- | --- | --- |
| `historical_pairings.csv` | No | Preserves continuity with previous instructors |
| `swimmer_type_color_rankings.csv` | No | Color preference ranking for each swimmer type |
| `swimmer_type_style_rankings.csv` | No | Style preference ranking for each swimmer type |
| `personality_colors.csv` | No | Lookup table for instructor personality colors |
| `instructor_styles.csv` | No | Lookup table for instructor teaching styles |
| `swimmer_types.csv` | No | Lookup table for swimmer types |

## 4. How To Generate A Solution

### Step 1: Open the app

Launch Aqua Essence and wait until the status in the lower-left corner reads
**Ready**.

### Step 2: Select the three core files

In **Matching**, choose **Import bundle** to load a Jackrabbit export or
select the three files individually. The counter tracks selections. **Next
step** shows what still needs attention before you can generate assignments.

1. Select `classes.csv` first. Changing it clears the history selection.
2. Select `swimmers.csv`
3. Under **Available instructors for this slot**, select the list for this slot.
   **Change file** and **Clear** also work with saved profiles enabled. If a
   demo file appears, select the actual pool before matching.

Turn on **Use saved instructor profiles** for an ID list. Use one
`instructor_id` column with one nonblank, unique ID per row. Keep leading
zeroes, since `007` and `7` identify different instructors. Selecting a pool
does not import or change profiles. The staffing overview covers everyone
in the database. Only the selected IDs establish availability.

Check the counts and IDs beside the file name before generating.

- **Complete** means the saved profile has the required fields. Each booking
  still needs an instructor with the appropriate qualifications.
- **Missing** means the ID has no saved profile. In **Manage Instructors**,
  use **Import CSV or Excel** with instructor IDs and names. Review changes before
  applying them. If the database is empty, start in **Data & settings** →
  **Manage instructors**, then enable saved profiles in Matching.
- **Incomplete** means the ID exists but needs attention. Match the ID beside
  the name, click **Edit**, and verify both names, both colors, both styles
  and baby, adult and adapted teaching qualifications. A color or style missing
  from the selected reference tables also makes a profile incomplete. Save and
  close the editor to refresh the pool. Gaps in qualified staffing can leave groups
  unassigned.
- The warning under the counts lists each incomplete ID with the fields that are
  not set. It disappears once those fields are filled in.
- Fix duplicate or blank IDs in the source and choose **Recheck pool**.
  If the database is unavailable, restore access and recheck before matching.

For a full-profile CSV, turn off **Use saved instructor profiles**. The file
must supply the profiles as well as availability. The same counts and warning
appear, but they describe the profiles in the file. Choose
[Edit instructor profiles](#76-edit-profiles-in-the-selected-instructor-file)
to fill in anything that is not set.

### Step 3: Choose teaching history for this run

Select **Choose history** in Matching to open **Historical pairings** in
**Data & settings**. Check the source next to **This run**, then select
**Back to Matching** when you are ready.

- **Saved history** is the default and uses every stored term. Check individual
  terms to narrow it. Archived links from a bundle are stored for review and do
  not count as lessons. They never cancel lessons you have confirmed.
- **Select file** chooses a history CSV for the next successful run only. It
  replaces saved history for that run and changes nothing stored. Select it
  again to use it again. Selecting a different class file also clears it.
- **Use all saved history** clears a CSV or a narrower choice. Search terms by
  label or session ID. **Select all matches** includes every search result, even
  in collapsed groups. A solver proposal does not establish that a lesson took
  place. Choices return to the default after successful generation, a new
  roster or a restart.
- **Use no history** matches without continuity. Qualifications and capacity
  apply in every mode.

A Jackrabbit export with dated past classes adds
[estimated lessons](docs/teaching-history.md#estimates-from-past-classes) to
saved history or a CSV, so you do not type counts. The most recent regular-term
instructor is preferred for 12 months. Summer classes do not count. If a class
lists several instructors, enter a count for the one who taught it.

**Preview CSV** under **Update saved history** stores confirmed teaching records
separately from choosing a source. Check the preview, then save. Use UTF-8 with `swimmer_id`, `instructor_id`, `session` and optionally
`num_sessions` (an explicitly supplied positive count). A missing count
does not prove a lesson. Use [versioned history](docs/teaching-history.md)
for dated lessons, substitutions and confirmed missed terms. Keep leading zeroes in IDs.
A repeated legacy count for the same relationship and session counts once. On a conflict,
keep the stored value or use the file, one at a time or in bulk. The bulk choice
to use the file skips counts staff verified. Confirm each verified replacement
individually. Saving leaves undecided values unchanged. Counts do not establish calendar order.
If the file has invalid rows, nothing is used or saved. The message lists the
row numbers and [what to correct](docs/teaching-history.md#unusable-rows).

For multiple slots, choose saved history, one CSV or no history before
**Preview slots**. Preview captures that choice for the whole selection. To
change the source, preview again. Review the relationships found for the run and
count or exclude them. Afterwards, **Teaching-history corrections** can save
counts you verified.

A valid Keep takes priority. The app next keeps returning swimmers with their
most recent instructor for 12 months, even if another booking stays open. It
then staffs as many swimmers as possible, and prefers the past instructor with
the most lessons where the most recent one is not available. An open booking
that a returning swimmer's instructor could teach shows the possible swap.
Select **Preview swap** to check it before applying. Either member of a pair may have
a claim. Partners’ counts are never added. Only a confirmed private booking
wins a tie on booking type. For internal class files, supply `booking_type`
as `private` only when verified. A vacant place alone gives no priority.

The app restores selected files and the last valid completed result when
available. The history shown on a result describes that run. Generating or
reopening a result never adds teaching records.

### Step 4: Check readiness and click `Generate matching`

**Selected file** identifies a choice. Check the status above the files and the
booking review below them. Choose **Recheck sources** after changing a file
outside the app. This check leaves the files and previous results unchanged.

- **Check sources** means matching is blocked. Supply one 30-minute slot and
  unique booking membership. Internal rosters need `class_id`, `day_of_week`,
  `start_time`, `end_time`, `swimmer_1_id` and optionally `swimmer_2_id`.
- **Review gaps** allows a partial run. Review the class and swimmer IDs beside
  each reason. A blank booking, missing swimmer record, missing name leaves the group unassigned. A missing age or
  adapted-teaching answer limits it to instructors qualified for either answer.
  Both members of a pair stay together. You can correct profiles first or
  generate and review the unassigned groups. An unknown survey type is allowed.
- **Sources checked** means the source checks passed. The number of usable
  instructor profiles does not guarantee a qualified instructor for every group.

A pair more than two
years apart gets a warning.
Other valid bookings can proceed. Release any invalid Keep before generating. Synthetic tests
cover [partial runs](backend/tests/test_partial_run.py) and
[pair validation](backend/tests/test_roster_validation.py). Verification with a
real Jackrabbit export remains open in
[#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).

Keep **Synthetic demo** files together and use CSV instructor profiles for the
demo. Select your own roster, swimmers and available pool for a live run. If a
selected file disappears, select it again. For optional history you can also
choose **Use no history**.

When you click **Generate matching**, Aqua Essence:

1. Validates the selected files.
2. Detects whether each selected file is already in the internal format or is a Jackrabbit partner export.
3. Converts partner exports automatically when needed.
4. Normalizes swimmer and instructor data before solving.
5. Runs matching in an isolated worker.
6. Opens the **Results** workspace.

The matching workflow highlights **Sources** while you prepare a run, **Generate**
while a request is active, and **Review** after a result is ready or restored.
If you cancel the assignment choice or the attempt fails, the indicator returns
to **Sources**. You can still open an earlier successful result in **Results**.

Generation status shows the time spent waiting for matching requests. The timer
pauses while you make a Keep/Reassign choice, stops when the attempt ends and
starts from zero on the next attempt. A restored result has no elapsed time.
If the app loses its connection before receiving the outcome, it reports an
unconfirmed result. The matching worker may still be running.

### Step 5: Review the outputs

After a successful run, the UI shows:

- A results summary with assigned swimmers, unassigned swimmers, classes, assessment coverage and measured average compatibility
- A match table with class ID, slot, instructor, swimmer, individual fit, flags and reason
- An unassigned swimmers table when applicable, also with class ID and slot.
  **Unknown** means the saved result does not contain that detail
- **Review bookings and preview alternatives** for review and report downloads
- An **Explain decisions** action and an **Explainability** workspace

Select a result row to open its review drawer, or select a swimmer or instructor
name to open profile details. Use the result search and review-status filter to
narrow a large run. Search by name, ID or reason. **Clear filters** restores
all rows. Choose the download scope separately in **Download reports**.

### Review assignments and confirm slots

Choose **Review bookings and preview alternatives** on a generated result,
or **Review bookings** for a generated slot in Slot matching. A review uses
the captured inputs. Standalone Results and its original files stay unchanged.
Download reviewed reports from Slot matching. Finish a review before changing
imports or closing the app. Recovered batch outputs are read-only. If the
app cannot verify the captured inputs after a restart, import the files
again and review the new results before distribution.

A swimmer below 50% needs priority review. From 50% to below 70% review is
suggested. A score of 70% or higher is a good match. Check each swimmer even
when the combined score is higher. Missing assessments have no measured score.
For an equal-priority shortage inspect the affected bookings and preview a swap.
If the registration term is missing or conflicting, a reproducible draw
uses booking IDs. Running the same bookings again gives the same result.
Review the **Equal priority** bookings. Select **Shortage draws without a
common term** under **Concerns to acknowledge** and acknowledge the draw
for all affected bookings before finalizing. Review unassigned bookings
separately.

- Preview an instructor change to see everyone who would move or lose a place.
  Apply locks the chosen assignment. Undo restores the entire change.
  Preview unlock shows potential coverage. Unlock releases the protection,
  then regenerate to preview a replacement.
- Use **Correct swimmer** to preview values in the import. You can include
  supported slots awaiting generation without starting a run.
  Enter age in years, as used by the matching inputs. A history correction
  replaces that swimmer’s selected evidence in this review with a reported
  count. Check existing values before confirming. Regenerate outdated slots
  once edits are complete. Cancelling keeps the outdated results.
- Jackrabbit notes appear beside each swimmer for you to read. The app never acts
  on them. To avoid an instructor, choose them and select **Don't match with this
  instructor**. Apply the preview, then regenerate the outdated slots. The block
  covers the whole booking and every slot and later import until you select
  **Remove block**. A locked or kept match that conflicts shows as invalid. It is
  replaced when you regenerate. Finalized slots do not change. To prefer an
  instructor, preview the alternative and apply it, which locks the booking.
  Notes are not kept after the app closes. Import the file again to read them.
- Check the action scope before accepting or acknowledging. A visible page
  can be smaller than all filtered results. Acceptance locks eligible matches.
  Acknowledgement records review of an issue and leaves the assignment unlocked
  unless it was already protected.
- Finalize whole slots. Correct invalid inputs and regenerate outdated slots
  first. Resolve or acknowledge unassigned bookings, continuity disputes and
  individual scores below 50%. Use **Download finalized slots** for delivery.
  Open bookings remain in the CSV. Undo preserves finalized slots and steps
  back through changes in the remaining slots in reverse order.

In **Explainability**, choose **All decisions** to search by name or ID.
Select a decision and use **Previous** and **Next** to follow the current
filter and sort order. Opening a flagged decision from **Review summary**
keeps you within the flagged list. Press Escape to return to the list.

Both members of an unassigned fixed pair show the same booking reason. Review
missing information and qualifications first.
When all usable instructors are teaching elsewhere, the reason identifies
a capacity shortage. When only the eligible instructors are occupied, the
reason lists the competing class IDs and how those assignments were made.
### Download reports

In **Slot matching**, open **Download reports**. Select the entire import,
days within a registration period or individual slots. Check the booking count before
choosing **Download CSV** or **Download PDF**. The reports use the latest
confirmed changes. Previewing a move leaves downloads unchanged.
For selected or filtered bookings, use **Export CSV** in the review actions.
Check the preview and select **Choose report** to use that selection in
either format. **Download selection** saves the management assignment CSV.

- **Assignment schedule** defaults to chronological order. **By instructor**
  groups each schedule and puts bookings without an instructor last.
  Management receives IDs and open bookings. Choose **Individual instructor**
  and verify the recipient to include only their assigned lessons, without IDs.
  A single swimmer does not establish that a booking is private.
- **Matching analysis** shows management the measured scores, teaching
  history, reasons for decisions and review warnings. Unassessed scores
  are distinct from measured zeroes.
- **Unassigned bookings** lists open and held groups, pending or failed slots
  and next steps for management. Compare eligible and free staff before
  reviewing competing assignments or locks.

Use **Finalized slots only** for distribution. A finalized slot can still have
acknowledged open bookings. Regenerate outdated slots before relying on their
scores or assignments. Import CSV identifiers as text to keep leading zeroes.
Store downloads privately. Raw notes, medical details, dates of birth and
teaching accommodations are excluded.

## 5. Jackrabbit Export Requirements

Use **Import bundle** for the supported Jackrabbit Exporter workflow. Select the
file named `aqua_essence_jackrabbit_export.json` produced by Jackrabbit Exporter
1.1.0. The development importer accepts bundle versions 1, 2 and 3. Use one
30-minute slot in **Matching**. For a selection from a bundle, open
**Slot matching**. Supply a CSV with an `instructor_id` column for saved
profiles or a complete instructor CSV. Keep leading zeroes. Select a default
assignment choice and **Preview slots**. Check the registration periods and
select non-overlapping slots. Open each slot to override the default by slot or booking.
Reassign can return the same
instructor without a lock. Preview the selection, resolve blocked Keeps and
confirm the pool is available throughout before generating. Combined downloads
include generated slots only. The summary also lists pending slots.

For the **Full week by date (trial)**, select a Monday, a single-location bundle,
and a CSV with `instructor_id,date,start_time,end_time`. Choose profiles and
Keep or Reassign, then **Preview slots** and **Generate week**. Check flagged
slots before using any downloads. See the
[weekly guide with dated availability](docs/jackrabbit-exporter.md#weekly-pilot-with-dated-availability).

Version 2 distinguishes a verified empty field from a failed or missing read.
General notes are not used for matching. Resolve unknown adapted teaching needs
in **Edit swimmers**. Until then the booking needs an adapted-qualified
instructor. An empty Special Needs field in version 1 counts as unknown.

The development importer also accepts version 3 with its companion CSV. In
**Slot matching**, **Import decisions** lists what was recovered or excluded and
what needs a correction or acknowledgement. Finalizing a slot requires
acknowledging adjusted lesson times in it.

- The app recognizes RSS or Ready Set Swim anywhere in **CAT 1**, including semester
  labels such as **RSS spring 26/winter 27**. If blank, the class
  title can identify the program. A number in the title never sets a swimmer level.
- If CAT 1 says Water Fitness but the title says RSS, or neither field identifies
  a program, check the booking. Use **Confirm RSS for this booking** only after
  verifying it. Your confirmation applies to this booking in this import.
  Other programs stay excluded. Use **Slot matching** to review bookings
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
  colors, styles, and teaching qualifications completed in **Data & settings**
  for scored matches. Until then an unknown qualification rules the instructor
  out only for bookings that need it, and missing colors or styles leave a match
  unscored.
- A fixed group with missing required information stays together and unassigned
  while complete groups are matched. Review the reason in the results or export.
  The manager can optionally use **Edit swimmers** beside the swimmer file to
  correct names, age and survey type. Leave unknown age blank.
- Set **Requires adapted teaching** to **Yes**, **No** or **Unknown**.
  Choose **Unknown** if the requirement is unresolved. Enter relevant guidance
  in **Adapted teaching details**. Editing this text leaves the requirement
  unchanged. General notes do not affect
  matching.
- **Edit swimmers** also accepts a standalone Jackrabbit student export.
  Save each swimmer, then run matching again. Saving selects a new source copy
  without overwriting the imported file. Select a swimmer’s name in the results
  to review the profile saved for that run. Existing results do not change
  until matching is rerun. A new import does not reuse these edits.
- The editor preserves IDs and pair membership. Missing swimmer records or
  enrollment links still require a corrected import.
- All fixed roster rows must describe the same day and 30-minute slot.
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
3. In Aqua Essence, choose **Import bundle** and select
   `aqua_essence_jackrabbit_export.json`. The app validates the bundle, selects
   the run sources, adds missing instructors without replacing edited profiles,
   and stores archived enrollment separately.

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
then choose the reviewed reports and audience in **Slot matching**.

## 7. Editing Swimmer Types, Colors, Styles, And Rankings

Open **Data & settings** to manage the reference data that drives compatibility scoring.

### 7.1 Add Or Edit Personality Colours

Use the `personality_colors.csv` row and click **Add / edit**.

This editor lets you maintain:

- `color_name`
- `traits`

Use this when the program wants to rename a color or change its descriptive traits.

### 7.2 Add Or Edit Instructor Styles

Use the `instructor_styles.csv` row and click **Add / edit**.

This editor lets you maintain:

- `style_code`
- `style_name`
- `traits`
- `expertise_area`

Use this when a teaching style is renamed, a new style is introduced, or the style descriptions need updating.

### Retire a color or style

In **Add / edit**, choose **Retire** next to the saved value. You can choose
**Undo retirement** until you save. Once saved, the value is read-only and
marked **(retired)**. Neither editor permanently deletes saved colors or styles.

Existing instructor picks still count. You can keep a retired pick or replace
it with an active one. Once replaced, it cannot be selected again. Existing
rankings keep their retired positions. Retiring a value alone requires no
ranking edits and leaves scores unchanged. Earlier results retain the names
and status recorded at the time of the run.

### 7.3 Add Or Edit Swimmer Types

Use the `swimmer_types.csv` row and click **Add / edit**.

This editor lets you maintain the swimmer type names used throughout the system.

Important note:

- The hidden system type `Non-Response / Unknown` is used internally and is not treated like a normal public swimmer type in the editor workflow.

### 7.4 Edit Color Rankings

Use the **Colour rankings by swimmer type** row and click **Edit rankings**.

Pick a swimmer type, then drag colors or use the move buttons to set that
type's preference order. To add a color, enter its name and click **Add**.
It starts at the first active rank for each swimmer type. Review its position in each list
before saving. To rename a color, edit its name in any list. The new name
applies to every swimmer type and the color keeps its ID.

### 7.5 Edit Style Rankings

Use the **Style rankings by swimmer type** row and click **Edit rankings**.
Add, rename and reorder teaching styles the same way as colors.

Each swimmer type ranks every color and style exactly once, including fixed retired entries.
Matching and score explanations use the number of choices in the reference
tables saved with that run. If you edit the available items using **Add / edit**
on a separate reference table, reopen **Edit rankings**, review every swimmer
type's list, and save it before matching.

### 7.6 Edit Profiles In The Selected Instructor File

In CSV mode, an **Edit instructor profiles** button appears beside the selected
file. Use it to set colors, styles and the baby, adult and adapted teaching
qualifications in that file. It also works with a partner staff export.

- **Not set** means the file has no usable value. The app never fills it in for
  you.
- A warning beside each instructor lists what is not set. If you have the
  details, choose them here. Otherwise leave **Not set**.
- You can save with blanks. An instructor stays out of matching until every
  value is set.
- **Save** writes only the fields you changed. Opening the editor does not change
  the file.
- If the file changes while the editor is open, **Save** stops. Close the editor
  and open it again.

Rows marked `used_default_profile` or `profile_source` hold values that nobody
confirmed, so every field shows **Not set**. Saving a change to such a row keeps
only the values you chose.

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
| `insufficient_teaching_history` | Insufficient teaching history | `review` | Past teaching has no dates, no comparable lesson count or several listed instructors. The warning says which | Check the selected records and their evidence |
| `continuity_displaced_for_coverage` | Continuity changed for coverage | `review` | Using the past instructor with the most lessons would reduce coverage | Review the affected swimmers |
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
| `continuity_blocked_by_staff` | Past instructor blocked by staff | `info` | Staff blocked this swimmer's past instructor | None, or remove the block |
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
- Finalizing here means staff approval of the proposal; an in-app Finalize
  action and saved reassignment workflow are not implemented release features.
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

### `Generate matching` is disabled

Read **Run readiness** in Matching. Check all three core files, even when
using saved instructor profiles. Replace missing or mixed demo files, clear
unwanted history in **Data & settings**, then choose **Recheck sources**.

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

- With saved profiles: open **Manage Instructors**, click **Edit** beside the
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
