# Renderer API and workflow state

[Step 9C](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/167)
provides data access for the opt-in renderer. The [route inventory](routes.md)
lists the FastAPI methods in the application, including the dashboard. The
static dashboard mount at `/xai/static` is outside OpenAPI. The generated
operations cover settings and file selection, bundle import, saved terms and
history updates, assessments, instructor readiness, single-slot relationships
and generation, and the weekly workspace through reviewed reports. See [maintenance](maintenance.md) for Tools and recovery. [Import projections](../backend/import_contracts.py)
are separate from the shared ones.

## Generate and check

Use Python 3.14 with the repository requirements and the locked renderer install.
From the repository root run

```sh
npm --prefix renderer run api:generate
npm --prefix renderer run api:check
npm --prefix renderer run typecheck
npm --prefix renderer test
npm --prefix renderer run build
python -m pytest -q -rs backend/tests/test_renderer_contracts.py
```

[The generator](generate_api.py) imports the application under a disposable
data root, reads `app.openapi()` in process and closes log handlers before
cleanup. No server, desktop token, captured requests or checked-in build are
needed. CI compares both generated files without rewriting them. An intentional
contract change should fail that check until regeneration. Commit the regenerated
[client and validators](src/api/generated.ts) and inventory with the change.

Register new operations on their route with `api.operation`. Reuse the actual
request type passed to `read_body`. Describe the fields the renderer needs in
[the Pydantic projections](../backend/api_contracts.py) or the
[maintenance projections](../backend/maintenance_contracts.py), including absence,
nulls, enumerations, optional legacy shapes and non-JSON media. The OpenAPI
extension describes manual request readers and raw responses. FastAPI continues
to send the original JSON, headers and file bytes. Returning a JSONResponse
bypasses response filtering, so exercise each new projection against its actual
route using strict TypeAdapter validation. Add a malformed case in Vitest.
Two different types cannot share a wire name. Generation stops and names the clash.
Path IDs are encoded by the transport and cannot contain a slash or backslash.
Keep the empty workspace strict. An arbitrary broken object must never parse as
an empty review.

### Generator decision

The [earlier pilot](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/50)
found incomplete success schemas. For this slice an isolated Orval 8.55.0 trial
generated fetch and Zod targets from the import, review and generation OpenAPI
operations. Multipart files and instructor tuples were recognized. Default
output had two concrete problems.

- The empty status alternative became `z.object({})`. Running the generated
  validator on `{shared: true, slots: 42}` succeeded and returned `{}`.
- The report client used `res.blob()` on every nonempty status, including a
  JSON 409. The fetch target also required separate wiring to validate JSON.

Those two targets produced about 268 KB of source, with the workspace validators
repeated across operations. Customization is possible. For this pilot the
small Python emitter shares named definitions and derives TypeScript from Zod,
uses strict input objects and an explicit transport, and stops on unsupported
schema keywords. It adds no generator dependency. Revisit the choice before
adding recursive models or broader OpenAPI features.

New runtime pins are Zod 4.6.7, Zustand 5.1.1 and TanStack React Query 5.108.9
with query-core 5.108.9, all MIT. Include their notices at packaging integration.
Zod runs with dynamic compilation disabled under the desktop CSP. Vite can warn
about TanStack's `use client` directives on this client-only build.

## Using the boundary

Import operations and types from `./api/generated` under `src`. Each operation
takes a single object with the documented `body`, `path` and/or `query` and an
optional second AbortSignal. Pass `{}` to operations without parameters.
The transport only calls relative routes on the authenticated origin. Keep
record data, file paths and capabilities out of navigation, storage, analytics,
console output and error text. Never log a Zod issue or raw response. Use
`safeError(error).kind` and its fixed message for feedback.

Some refusals name the line or booking to fix. Register a route with
`diagnostics=True` only when every 400 and 409 message on it was written for the
operator. Its error then carries a cleaned `detail` of at most 1,000 characters.
Add the route to `test_operator_errors_never_repeat_file_contents` first. Show
the text and never log it.

- Call `openInputFile(purpose)` from [the native adapter](src/api/native.ts).
  On cancellation leave the source alone. Otherwise pass the returned path
  straight to `pickFile({body: {purpose, selected_path: result.path}})`. Select
  classes first because that clears run history. Check for cancellation and
  review-only imports before replacing active inputs.
- `importBundle` and `previewWeek` take browser File objects. The transport
  creates FormData with original filenames. For a weekly preview encode a
  selected list of database session numbers as JSON in `selected_session_ids`.
  Omit that field for every stored term. CSV, no history and an empty saved
  database are distinct states.
- `generate({body})` returns either validated results or an explicit Keep prompt
  with existing assignments and an assignment fingerprint. Ask for the choice
  and include that fingerprint on resubmission. Preserve class, instructor and
  swimmer IDs as strings, including `001` and `1`. Slot indices and database
  session numbers remain numeric. A null score is unassessed. Zero is measured.
- `downloadReport` and `downloadWeek` return a Blob after checking attachment,
  media type and the beginning of the file. Use the displayed version and pool
  index for the report API. These checks do not prove row or audience parity.
  Hand the Blob to a link with a `download` name. The Electron download handler opens
  the save dialog and accepts only `.csv` and `.pdf`. Keep the report query local to the request.
- `previewReport` takes the same query as `downloadReport` and returns the rows of that
  file with their sections, counts and state. Render those rows. Never rebuild a
  report from the review, because the service decides what each audience may see.

## Working with a review

[The provider](src/state/WorkflowProvider.tsx) is mounted once in the renderer
entry point. Use `useWorkspace()` for the validated snapshot, including progress,
and `useProposal()` for the current preview. Both read TanStack Query without
initiating fetches. Read choices with `useStore(workflow.choices, s => s.selected)`
and call `workflow.select(indices)` or `workflow.setBulk(scope)`. Use local React
state or refs for draft fields, focus, pending actions and messages. Do not
copy server results into Zustand or another component store.

```ts
const workflow = useWorkflow();
const report = useWorkspace();

// In separate event handlers, each bound to the snapshot shown to the operator.
await workflow.preview({ mode: "shared", choice: "keep", bundle, profiles });
workflow.select(indices);
if (report) await workflow.reviewChoices(report.version, slots);
workflow.confirmPool(report?.revision); // when the operator confirms the instructors
await workflow.run(pool); // the confirmed revision from workflow.choices
```

- Use `restore()` explicitly at startup. Handle an empty result and the dated
  pilot separately. Use `reviewRun(job_id)` for a standalone job. Call
  `refresh()` for the current weekly run only, including deliberate progress
  checks during generation. Stop polling once paused or finished. Retries and
  automatic refetch on mount, reconnect, focus and timers are disabled.
- Pass the displayed version to `adjust` and `propose`. Review the proposed
  fields, exclusions and alternatives before `confirm(plan.token, apply)`.
  A changed selection invalidates confirmation. Use `select` again when
  editing Keep choices. Recheck choices after a change.
- `answer(index, bookings)` keeps unsent Keep choices. `invalidate(true)` marks
  saved data as changed since the import, and removes the check and pool
  confirmation. Call it after any save that can affect matching. A check that was
  running during the save does not count.
- `release()` sends an empty selection. Checked or unstarted slots return to
  their earlier state and completed results can be reviewed.
- `generate(body)` matches separate files and changes no open review. Pass the
  job in its result to `reviewRun`.
- `cancel()` abandons a request locally. `pause()` requests a server stop
  between slots. A cancelled write may already have committed. Refresh before
  any further change. A 409 requires a fresh review. Do not replay the write.
- `reset()` discards the matching cache and selection on an intentional source
  change. A failed replacement, malformed reply or different run returned by a
  refresh leaves the last valid snapshot intact. Requests capture the source,
  job and revision and check request ownership before publishing. Writes are
  serialized. Keep unrelated reads under Query keys scoped by the same
  `workflow.choices.getState().scope` and pass the query signal to the client.

## Continuing from Import

[The import source](src/import/source.ts) holds File objects and choices in
memory. Use `useSource()` and `useSourceState()` inside `MatchingApp`.

- A bundle check sends `choice: "keep"` because the route needs a value. Nobody
  chose it. Ask Keep or Reassign for every slot before `run`.
- For separate files, add the Keep choice to `runHistory(state, settings)` and
  send it to `generate`. The service releases a one-run file after a completed
  run, so then call `resetRunHistory()` and invalidate the `["import"]` queries.
- `blocked` on Select slots comes from `missingForBundle` or `fileBlocked`. A
  changed source must be checked before matching.
- Views with unapplied choices call `useDraft(name, open)`, which feeds the
  reload warning.

## Continuing to Review

Pass the view as `steps.review` to `MatchingApp`. Without one, the step explains
that it is not connected. It stays blocked until a slot has a result.

- Read results from `useWorkspace()`. A bundle report holds every slot. A report
  with `source_job` is the one slot from separate files. Returning Import to a
  bundle restores the bundle report.
- Review actions need `phase === "finished"`. After a stop or an unrun check the
  service answers 409. **Review results** calls `workflow.release()` first. The
  step can also open from the header, so offer the same there.
- Do not poll. [RunProgress](src/slots/RunProgress.tsx) refreshes the report
  while a run is active and replaces the visible slots as they finish.
- `exported` marks a result. `status: "review"` without it is a failed slot.
  `shortage`, `held` and `other_unassigned` describe results only.
- A mixed run from separate files has `choice: null`. Each booking's `lock` shows
  what was kept.
- A completed slot is matched again only through a review action. Select slots
  never offers it.
- `reviewEvidence` returns names, needs, teaching history and instructor
  profiles for slots with results. It needs the displayed version and refuses
  changed inputs. [useReviewEvidence](src/review/evidence.ts) reads it once for
  each version and set of finished slots. Never send care notes through it.
- Call `useDraft("review", open)` for unapplied edits. Use `staffName` from
  [slots.ts](src/slots/slots.ts) where the ID is shown separately.

## Adding changes to Review

[ReviewStep](src/review/ReviewStep.tsx) only reads.
[EditableReviewStep](src/review/ReviewChanges.tsx) adds corrections, locks,
acknowledgement, undo and matching again. Pass `actions` to either to add
controls without copying the evidence.

- `booking`, `issue` and `swimmer` return controls below that part of the
  details. Each receives the report, the record, an instructor name lookup and
  `unavailable`, the reason nothing can change now. Pass that reason to `Button`.
- `page(scope)` returns the controls beside the heading, for `"all"` or one slot.
  `EditableReviewStep` puts its own first.
- `stale(slots, unavailable)` returns the control beside the notice for the
  outdated slots in view.
- `bulk(scopes, clear, slot)` receives the booking IDs that are selected, listed now
  and matching the filters. Keep the three apart. The list shows checkboxes only when
  it is set. Call `clear` once it is applied.
- `busy` is a reason that blocks every change. `notice` shows the outcome of a
  change without a dialog.
- Check `changesBlocked(report, slot)` before every change, and again when it is sent.
- Send changes through [useProposals](src/review/proposals.ts). It checks
  `changesBlocked` when a change is sent, releases cancelled previews and turns a lost
  reply into `LostReply` after reading the results. It uses `workflow.propose` and `workflow.confirm`. `confirm` reads
  the new version's evidence before it publishes, so names never disappear. The
  open booking, filters and scroll stay.
- Show a proposal with [ChangePreview](src/review/ChangePreview.tsx). It has
  titles and exclusion reasons for every action, including `finalize` and
  `export`. Cancel with `confirm(token, false)`.
- A proposal can be confirmed once. After a failed or lost confirmation, read the
  review again and compare versions. Never confirm or propose the same change
  automatically.
- `ProposedSlot.requirements` lists both members of each booking whose details
  would differ, with age, age source and qualifications before and after on that
  slot's own dates, and the evidence warnings that would change.
- `reviewAlternatives` lists every instructor for one booking with missing and
  unrecorded qualifications, the booking they teach and whether it is locked. It
  changes nothing. The preview still decides the whole slot.
- `proposeReview` and `confirmReview` return operator text for 400 and 409. Those
  messages never repeat an entered value.

## Finishing a review

- `workflow.openBooking(id)` followed by `goTo("review")` opens one booking, clears
  filters that hide it and offers the way back.
- A confirmed `export` proposal is stored as `choices.delivery` with its token,
  version and bookings. It changes no
  result. Pass the token as `selection`. A new version clears it, and
  an ended choice must ask again instead of reporting everything.
- [SlotPicker](src/slots/SlotPicker.tsx) chooses slots, or every slot of a day.
- [finishWork](src/finish/finishData.ts) lists what blocks each slot. It only
  arranges the page. The service decides what can be finalized.

## Compatibility and rollback

[Route tests](../backend/tests/test_renderer_contracts.py) exercise the old
unversioned choice body, the optional version check, outdated pool confirmation,
stale review and report versions, token replay and attempted regeneration of a
finalized slot. They also exercise the existing single-slot and dated paths.
[Slot run tests](../backend/tests/test_slot_runs.py) hold and fail the worker to
check overlap, stop, late completion, retry and release.
[Transport tests](src/api/client.test.ts) and [state tests](src/state/workflow.test.tsx)
cover malformed and out-of-order replies, source changes, failed replacements,
cancellation, bridge validation and explicit refresh behavior.

For the current UI retain the [legacy behavior checks](README.md#baseline-and-parity-checks).
Close the preview before restarting without `--react-renderer`. Never point two
writers at the same profile. No migration, storage reset or data conversion
is required. Actual screen parity and Windows package verification remain
separate steps.
