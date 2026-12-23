import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Selection, Workspace } from "../api/generated";
import { createImportSource } from "../import/source";
import { MatchingApp } from "../MatchingApp";
import { WorkflowProvider } from "../state/WorkflowProvider";
import { createWorkflow } from "../state/workflow";
import { byDay, independent, rivals } from "./slots";

type Slot = Workspace["slots"][number];
type Body = Record<string, any> | undefined;

const JOB = "job_" + "1".repeat(32);
const RUN = "job_" + "2".repeat(32);
const WEEK = `/api/weekly/${JOB}`;
const WEEK_STATUS = "/api/weekly";
const token = (value: number) => value.toString(16).padStart(32, "0");
const scores = {
  assessed_swimmers: 0, unassessed_swimmers: 1, average_compatibility: null, assigned_swimmers: 1, unassigned_swimmers: 0,
  assigned_bookings: 1, unassigned_bookings: 0, capacity_shortage: 0, usable_instructors: 2,
};

function pending(index: number, start: string, end: string, change: Record<string, unknown> = {}): Slot {
  return {
    index, weekday: "Monday", weekdays: ["Monday"], date: "2026-01-05", through: "2026-03-09", term: "Winter", start, end,
    classes: 1, enrolled: 1, bookings: 1, available: 2, assigned_groups: 0, membership: { [`020${index}`]: ["001"] }, existing: [],
    messages: [], status: "unprocessed", exported: false, overlaps: [], ...change,
  } as Slot;
}
const done = (slot: Slot, change: Record<string, unknown> = {}) => ({
  ...slot, status: "complete", exported: true, results: Object.fromEntries(Object.keys(slot.membership ?? {}).map(id => [id, {
    instructor: "007", name: "Ana", score: null, members: [], fit: "", origin: "compatibility", reason: "", issues: [], lock: "",
    original: [], decisions: [], tied: false, history: {}, reason_code: "", missing: {}, eligible: 1, competing: [],
  }])), stale: false, finalized: false, changes: [], review_state: "", score_summary: scores, assigned_groups: 1,
  held: 0, shortage: 0, other_unassigned: 0, ...change,
}) as unknown as Slot;

/** 16:00, 16:15, 16:30 and 17:00 half-hour lessons. The second overlaps the first and third. */
const staggered = (...changes: Record<string, unknown>[]) => [
  pending(0, "16:00", "16:30", { overlaps: [1], ...changes[0] }), pending(1, "16:15", "16:45", { overlaps: [0, 2], ...changes[1] }),
  pending(2, "16:30", "17:00", { overlaps: [1], ...changes[2] }), pending(3, "17:00", "17:30", changes[3]),
];
const week = (slots: Slot[], change: Partial<Workspace> = {}): Workspace => ({
  id: JOB, version: token(1), shared: true, monday: "selection", phase: "preview", choice: "keep", staff: { "007": "Ana 007", "7": "Ben 7" },
  pool: ["007", "7"], saved: true, warnings: [], history: false, history_source: "database", selected_session_ids: [], types: [], slots, ...change,
});
const kept = (id: string, ...instructors: string[]) => ({ class_id: id, instructors: instructors.map(iid => [iid, iid === "007" ? "Ana" : "Ben"]) });

/** A small stand-in for the slot endpoints. The real rules are covered by the Python tests. */
function serve(slots: Slot[], change: Partial<Workspace> = {}) {
  let report = week(slots, change);
  let version = 1;
  const calls: { path: string; body: Body }[] = [];
  const set = (next: Partial<Workspace>) => (report = { ...report, version: token(++version), ...next });
  const handlers: Record<string, (body: Body) => unknown> = {
    "/api/heartbeat": () => ({ ok: true }),
    [WEEK_STATUS]: () => report,
    "/api/assessments": () => ({ types: [], swimmers: 1, assessed: 0, assessments: [] }),
    [`${WEEK}/import-summary`]: () => ({ groups: [], counts: { usable: 4, held: 0, excluded: 0 }, retry: null }),
    [`${WEEK}/choices`]: (body) => {
      const chosen = (body as Selection).slots;
      const { revision: _, totals: __, ...rest } = report;
      if (!Object.keys(chosen).length) {
        report = rest as Workspace;
        return set({ phase: slots.some(({ exported }) => exported) ? "finished" : "preview",
          slots: report.slots.map(slot => (slot.status === "ready" ? { ...slot, status: "unprocessed" } : slot) as Slot) });
      }
      const next = report.slots.map((slot) => {
        const picked = chosen[slot.index];
        return (picked ? { ...slot, status: "ready", choices: picked.bookings } : slot.status === "ready" ? { ...slot, status: "unprocessed" } : slot) as Slot;
      });
      const all = Object.values(chosen).flatMap(({ bookings }) => Object.values(bookings));
      return set({ phase: "preview", slots: next, revision: token(100 + version), totals: {
        existing: all.length, eligible: all.length, locked: all.filter(choice => choice === "keep").length, blocked: 0, selected: Object.keys(chosen).length,
      } });
    },
    [`${WEEK}/run`]: () => {
      const { revision: _, ...rest } = report;
      report = rest as Workspace;
      return set({ phase: "running", active: report.slots.find(({ status }) => status === "ready")!.index });
    },
    [`${WEEK}/pause`]: () => set({ phase: "stopping" }),
  };
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => {
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    const handler = handlers[path];
    if (!handler) throw new Error(`Unexpected request ${path}`);
    calls.push({ path, body });
    const stopped = new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(init.signal?.reason)));
    const value = await Promise.race([handler(body), stopped]);
    return value instanceof Response ? value : Response.json(value);
  }));
  return { handlers, set, report: () => report, sent: (path: string) => calls.filter(call => call.path === path) };
}

const refuse = (error: string, status = 409) => () => Response.json({ ok: false, error }, { status });
const main = () => screen.getByRole("main");
const button = (name: string | RegExp, scope: HTMLElement = main()) => within(scope).getByRole("button", { name });
const press = (name: string | RegExp, scope?: HTMLElement) => fireEvent.click(button(name, scope));
const off = (name: string | RegExp) => button(name).getAttribute("aria-disabled") === "true";
const box = (name: string | RegExp) => within(main()).getByRole("checkbox", { name }) as HTMLInputElement;
const tick = (name: string | RegExp) => fireEvent.click(box(name));
const shows = (pattern: string | RegExp) => waitFor(() => expect(main().textContent).toMatch(pattern));
const footer = (pattern: string | RegExp) =>
  waitFor(() => expect(screen.getByRole("contentinfo").textContent).toMatch(pattern), { timeout: 3000 });

async function open(server: ReturnType<typeof serve>, mode: "bundle" | "files" = "bundle", expected: RegExp = /Select slots|Match one slot/) {
  history.replaceState(null, "", "/#slots");
  const source = createImportSource();
  source.setMode(mode);
  const workflow = createWorkflow();
  render(<WorkflowProvider workflow={workflow}><MatchingApp source={source} /></WorkflowProvider>);
  await waitFor(() => expect(within(main()).getByRole("heading", { level: 1 }).textContent).toMatch(expected));
  await waitFor(() => expect(main().textContent).toMatch(/available for|Select the slots|selected|for this slot|last session/));
  return { ...server, source, workflow };
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  history.replaceState(null, "", "/");
  localStorage.clear();
  vi.unstubAllGlobals();
});

test("groups slots by term and day, and keeps recurring days together", () => {
  const groups = byDay([
    pending(0, "17:00", "17:30"), pending(1, "16:00", "16:30", { weekdays: ["Monday", "Wednesday"] }),
    pending(2, "16:00", "16:30"), pending(3, "16:00", "16:30", { term: "Spring" }),
  ]);
  expect(groups.map(({ term, days, slots }) => [term, days, slots.map(({ index }) => index)])).toEqual([
    ["Winter", "Monday", [2, 0]], ["Winter", "Monday and Wednesday", [1]], ["Spring", "Monday", [3]],
  ]);
});

test("offers the most slots that can run together, around completed and failed slots", () => {
  expect(independent(staggered())).toEqual([0, 2, 3]);
  const slots = staggered();
  slots[0] = done(slots[0]!, { finalized: true });
  expect(independent(slots)).toEqual([2, 3]);
  expect(independent(staggered({ status: "review" }))).toEqual([1, 3]);
});

test("finds bookings that compete for one instructor without joining similar IDs", () => {
  const existing = [kept("01", "007"), kept("1", "007"), kept("2", "7")] as never;
  expect(rivals(existing, { "01": "keep", "1": "keep", "2": "keep" }, "01")).toEqual(["1"]);
  expect(rivals(existing, { "01": "keep", "1": "reassign" }, "01")).toEqual([]);
});

test("matches several slots only after an explicit check and pool confirmation", async () => {
  const app = await open(serve(staggered()));
  expect(off("Check selection")).toBe(true);
  tick(/Slot 1,/);
  expect(box(/Slot 2,/).disabled).toBe(true);
  expect(main().textContent).toContain("Overlaps slot 1");
  tick(/Slot 3,/);
  tick(/Slot 4,/);
  expect(box(/All 2 instructors/).disabled).toBe(true);
  expect(main().textContent).toContain("Ana 007Ben 7");
  press("Check selection");
  await waitFor(() => expect(off("Match slots 1, 3 and 4")).toBe(true));
  tick(/All 2 instructors/);
  press("Match slots 1, 3 and 4");
  await footer("Matching slot 1. 0 of 3 done.");
  const revision = app.sent(`${WEEK}/run`)[0]?.body?.revision;
  expect(app.sent(`${WEEK}/run`)).toEqual([{ path: `${WEEK}/run`, body: { revision, confirmed: true } }]);
  expect(Object.keys(app.sent(`${WEEK}/choices`)[0]!.body!.slots)).toEqual(["0", "2", "3"]);
});

test("a changed selection drops the check and the confirmation", async () => {
  await open(serve(staggered()));
  tick(/Slot 1,/);
  press("Check selection");
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  expect(off("Match slot 1")).toBe(false);
  tick(/Slot 4,/);
  expect(box(/All 2 instructors/)).toMatchObject({ checked: false, disabled: true });
  expect(button("Check selection")).toBeTruthy();
});

test("asks Keep or Reassign for every slot, ignoring the import's placeholder", async () => {
  const app = await open(serve(staggered(
    { existing: [kept("0200", "007")] }, {}, {}, { existing: [kept("0203", "7")] },
  )));
  tick(/Slot 1,/);
  tick(/Slot 4,/);
  const radios = screen.getAllByRole("radio") as HTMLInputElement[];
  expect(radios).toHaveLength(4);
  expect(radios.some(({ checked }) => checked)).toBe(false);
  fireEvent.click(screen.getAllByLabelText("Keep this assignment")[0]!);
  // Answering one slot does not answer the other.
  expect(off("Check selection")).toBe(true);
  fireEvent.click(screen.getAllByLabelText("Reassign this assignment")[1]!);
  press("Check selection");
  await shows("1 kept, 1 to reassign.");
  expect(app.sent(`${WEEK}/choices`)[0]?.body?.slots).toEqual({
    0: { default: "reassign", bookings: { "0200": "keep" } }, 3: { default: "reassign", bookings: { "0203": "reassign" } },
  });
});

test("mixes choices in one slot and shows what cannot be kept", async () => {
  const server = serve([pending(0, "16:00", "16:30", {
    bookings: 2, existing: [kept("01", "007"), kept("02", "007")], membership: { "01": ["001", "002"], "02": ["003"] },
    linked_instructors: { "02": ["7"] },
  })]);
  const app = await open(server);
  tick(/Slot 1,/);
  expect(main().textContent).toContain("Fixed pair");
  expect(main().textContent).toContain("An enrollment link names 7. The class list is used.");
  fireEvent.click(screen.getByLabelText("Keep all 2"));
  expect(main().textContent).toContain("Also kept for booking 02. Reassign one of them.");
  const check = app.handlers[`${WEEK}/choices`]!;
  app.handlers[`${WEEK}/choices`] = (body) => {
    const next = check(body) as Workspace;
    return app.set({ totals: { ...next.totals!, locked: 0, blocked: 2 },
      slots: next.slots.map(slot => ({ ...slot, conflicts: { "01": "Competing Keep choices.", "02": "Competing Keep choices." } }) as Slot) });
  };
  press("Check selection");
  await shows("2 cannot be kept");
  expect(off("Check selection")).toBe(true);
  expect(box(/All 2 instructors/).disabled).toBe(true);
  app.handlers[`${WEEK}/choices`] = check;
  fireEvent.change(screen.getByLabelText("Booking 02"), { target: { value: "reassign" } });
  expect(main().textContent).not.toContain("Competing");
  press("Check selection");
  await shows("1 kept, 1 to reassign.");
  expect(app.sent(`${WEEK}/choices`).at(-1)?.body?.slots[0].bookings).toEqual({ "01": "keep", "02": "reassign" });
});

test("reassigns bookings whose instructor is not eligible in one action", async () => {
  await open(serve([pending(0, "16:00", "16:30", {
    existing: [kept("01", "007")], choices: { "01": "keep" }, conflicts: { "01": "Baby permission not confirmed." },
  })]));
  tick(/Slot 1,/);
  expect(main().textContent).toContain("Baby permission not confirmed.");
  press("Reassign 1 booking that cannot be kept");
  expect((screen.getByLabelText("Booking 01") as HTMLSelectElement).value).toBe("reassign");
});

test("saved data changes void the confirmation, even during a check", async () => {
  const app = await open(serve(staggered()));
  tick(/Slot 1,/);
  const check = app.handlers[`${WEEK}/choices`]!;
  app.handlers[`${WEEK}/choices`] = (body) => {
    app.workflow.invalidate(true);
    return check(body);
  };
  press("Check selection");
  await shows("Saved data changed after these files were checked.");
  await waitFor(() => expect(off("Check selection")).toBe(false));
  app.handlers[`${WEEK}/choices`] = check;
  press("Check selection");
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  act(() => app.workflow.invalidate(true));
  expect(box(/All 2 instructors/)).toMatchObject({ checked: false, disabled: true });
  press("Check the files again");
  await shows("Choose a Jackrabbit bundle");
  expect(app.source.store.getState().changed).toBe(true);
});

test("a refused run keeps the selection and is never sent again by itself", async () => {
  const app = await open(serve(staggered()));
  tick(/Slot 1,/);
  press("Check selection");
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  app.handlers[`${WEEK}/run`] = refuse("Profiles or inputs changed. Preview again.");
  press("Match slot 1");
  await shows("Profiles or inputs changed. Preview again.");
  expect(button("Check the files again")).toBeTruthy();
  await waitFor(() => expect(off("Check selection")).toBe(false));
  expect(box(/Slot 1,/).checked).toBe(true);
  expect(app.sent(`${WEEK}/run`)).toHaveLength(1);
});

test("a rate limit leaves the confirmed selection ready to send", async () => {
  const app = await open(serve(staggered()));
  tick(/Slot 1,/);
  press("Check selection");
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  app.handlers[`${WEEK}/run`] = refuse("Generation is busy.", 429);
  press("Match slot 1");
  await shows("The service is busy. Wait before trying again.");
  expect(off("Match slot 1")).toBe(false);
});

test("returning to the bundle brings back its import after a separate-file result", async () => {
  const app = await open(files(), "files");
  app.handlers[WEEK_STATUS] = () => week([pending(0, "16:00", "16:30")]);
  await act(async () => { await app.workflow.reviewRun(RUN); });
  await shows("Last result: 1 of 1 booking assigned.");
  act(() => app.source.setMode("bundle"));
  await shows("Select the slots to match together.");
  expect(app.workflow.snapshot()?.id).toBe(JOB);
});

test("a lost run reply shows the run that did start", async () => {
  const app = await open(serve(staggered()));
  tick(/Slot 1,/);
  press("Check selection");
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  const run = app.handlers[`${WEEK}/run`]!;
  app.handlers[`${WEEK}/run`] = (body) => { run(body); throw new TypeError("connection lost"); };
  press("Match slot 1");
  await footer("Matching slot 1. 0 of 1 done.");
  expect(app.sent(`${WEEK}/run`)).toHaveLength(1);
});

test("stopping keeps finished slots and leaves the rest for a new confirmation", async () => {
  const slots = staggered({ status: "ready" }, {}, { status: "ready" });
  const app = await open(serve(slots, { phase: "running", active: 0, totals: { existing: 0, eligible: 0, locked: 0, blocked: 0, selected: 2 } }));
  expect(box(/Slot 1,/).disabled).toBe(true);
  press("Stop after this slot", screen.getByRole("contentinfo"));
  await footer("Finishing slot 1, then stopping.");
  const [first, second, third, fourth] = slots as [Slot, Slot, Slot, Slot];
  app.set({ phase: "paused", slots: [done(first), second, third, fourth] });
  await waitFor(() => expect(main().textContent).toContain("1 slot not started. Finished results are kept."), { timeout: 3000 });
  expect(main().textContent).toContain("1 of 1 assigned");
  await waitFor(() => expect(document.querySelector("[data-announcer]")?.textContent).toBe("Matching stopped. 1 slot matched, 1 not started."));
  expect(app.workflow.choices.getState()).toMatchObject({ selected: [2], reviewed: false, pool: undefined });
  expect(within(main()).queryByRole("checkbox", { name: /Slot 1,/ })).toBeNull();
  press("Review results");
  await waitFor(() => expect(app.sent(`${WEEK}/choices`).at(-1)?.body?.slots).toEqual({}));
});

test("progress continues after a failed update", async () => {
  const app = await open(serve(staggered({ status: "ready" }), { phase: "running", active: 0 }));
  const read = app.handlers["/api/weekly"]!;
  app.handlers["/api/weekly"] = () => { throw new TypeError("offline"); };
  await footer("Could not update the progress. Trying again.");
  app.handlers["/api/weekly"] = read;
  app.set({ phase: "finished", slots: staggered().map((slot, index) => index ? slot : done(slot)) });
  await waitFor(() => expect(main().textContent).toContain("1 of 1 assigned"), { timeout: 5000 });
}, 9000);

test("another import in place of the running one is offered, not merged", async () => {
  const app = await open(serve(staggered({ status: "ready" }), { phase: "running", active: 0 }));
  app.set({ id: RUN, phase: "preview", slots: staggered() });
  await footer("Another import is open.");
  press("Load it", screen.getByRole("contentinfo"));
  await waitFor(() => expect(app.workflow.snapshot()?.id).toBe(RUN));
});

test("retries only failed slots and keeps a shortage as a result", async () => {
  const [first, second, , fourth] = staggered() as [Slot, Slot, Slot, Slot];
  const app = await open(serve([
    done(first, { shortage: 1, assigned_groups: 0, status: "review" }), second,
    pending(2, "16:30", "17:00", { overlaps: [1], status: "review", messages: ["Matching could not finish."] }), fourth,
  ], { phase: "finished" }));
  expect(main().textContent).toContain("0 of 1 assigned, 1 short of staff");
  expect(main().textContent).toContain("Matching failedMatching could not finish.");
  // The completed slot protects its lesson time.
  expect(box(/Slot 2,/).disabled).toBe(true);
  press("Select 1 failed slot");
  expect(app.workflow.choices.getState().selected).toEqual([2]);
  press("Check selection");
  await waitFor(() => expect(button("Match slot 3")).toBeTruthy());
});

test("held slots do not stop the others and recovered results are read only", async () => {
  const slots = staggered({}, { status: "blocked", messages: ["Lesson time not confirmed."], overlaps: [] });
  await open(serve(slots));
  expect(main().textContent).toContain("1 slot held until Import is complete");
  tick(/Slot 1,/);
  expect(off("Check selection")).toBe(false);
  cleanup();
  await open(serve([done(slots[0]!)], { phase: "finished", readonly: true }));
  expect(main().textContent).toContain("These are the results from the last session.");
  expect(within(main()).queryByRole("button", { name: "Check selection" })).toBeNull();
});

test("a checked selection survives a reload but needs a new check", async () => {
  const app = await open(serve(staggered({ status: "ready" }), { revision: token(50) }));
  expect(box(/Slot 1,/).checked).toBe(true);
  expect(off("Check selection")).toBe(false);
  press("Clear selection");
  await waitFor(() => expect(app.sent(`${WEEK}/choices`)[0]?.body?.slots).toEqual({}));
  await waitFor(() => expect(box(/Slot 1,/).checked).toBe(false));
});

const settings = {
  source_readiness: { status: "ready", can_generate: true, sources: {}, group_count: 2, incomplete_groups: [], unregistered_swimmer_ids: [],
    existing_assignment_count: 1, pool: { mode: "csv", usable: 1, incomplete: 0, disputed: 0 } },
  default_files: {}, deselected_session_ids: [], use_db_instructors: false,
  last_selected_files: { classes: "/c.csv", swimmers: "/s.csv", instructors: "/i.csv", historical_pairings: "" },
};
const question = { ok: false, error_kind: "assignment_choice_required", error: "Choose.", assignment_fingerprint: "f1", existing_assignments: [kept("01", "007")] };
const generated = { ok: true, summary: scores, matches: [], unassigned: [], unassigned_groups: [], warnings: [],
  history: { source: "database", session_ids: [] }, result_files: { matches: `/jobs/${RUN}/matches.csv` } };

function files() {
  const server = serve([]);
  Object.assign(server.handlers, {
    "/api/weekly": () => ({}), "/api/settings": () => settings,
    "/api/instructors/pool-readiness": () => ({ ok: true, status: "complete", mode: "csv", selected_ids: ["007", "7"], complete_ids: ["007", "7"], missing_ids: [],
      incomplete_ids: [], duplicate_ids: [], missing_fields: {}, conflict_fields: {} }),
    "/api/sessions": () => ({ ok: true, sessions: [] }),
    "/api/latest_generation_result": () => ({ ok: true, has_result: false }),
    "/api/generate": (body: Body) => body?.assignment_choice ? generated : Response.json(question, { status: 409 }),
    [`/api/weekly/from-run/${RUN}`]: () => week([done(pending(0, "16:00", "16:30"))], { id: "job_" + "3".repeat(32), source_job: RUN, phase: "finished" }),
  });
  return server;
}

test("separate files confirm the pool, answer the Keep question, then open the result", async () => {
  const app = await open(files(), "files");
  act(() => app.source.setEdits([{ swimmer_id: "001", instructor_id: "007", session: "", action: "exclude" }]));
  expect(off("Match slot")).toBe(true);
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  press("Match slot");
  await waitFor(() => expect(screen.getByLabelText("Keep this assignment")).toBeTruthy());
  expect(off("Match slot")).toBe(true);
  fireEvent.click(screen.getByLabelText("Keep this assignment"));
  await waitFor(() => expect(off("Match slot")).toBe(false));
  press("Match slot");
  await shows("Last result: 1 of 1 booking assigned.");
  expect(app.sent("/api/generate").map(({ body }) => body)).toEqual([
    { history_source: "database", history_edits: [expect.objectContaining({ action: "exclude" })] },
    { history_source: "database", history_edits: [expect.objectContaining({ action: "exclude" })],
      assignment_choice: { "01": "keep" }, assignment_fingerprint: "f1" },
  ]);
  // The run's history choices and its confirmation are used up.
  expect(app.source.store.getState().edits).toEqual([]);
  expect(box(/All 2 instructors/).checked).toBe(false);
});

test("a history change needs a new confirmation for separate files", async () => {
  const app = await open(files(), "files");
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  expect(off("Match slot")).toBe(false);
  act(() => app.source.store.setState({ history: "none" }));
  expect(box(/All 2 instructors/).checked).toBe(false);
});

test("stopping the wait can still find the finished result without matching twice", async () => {
  const app = await open(files(), "files");
  let latest: unknown = { ok: true, has_result: false };
  app.handlers["/api/latest_generation_result"] = () => latest;
  app.handlers["/api/generate"] = () => new Promise(() => {});
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  press("Match slot");
  await footer("Matching the slot from separate files…");
  press("Stop waiting", screen.getByRole("contentinfo"));
  await shows("Stopped waiting. The service can still finish this slot.");
  press("Check for a result");
  await shows("No new result yet.");
  latest = { ok: true, has_result: true, run: RUN, matches: [], unassigned: [], result_files: {} };
  press("Check for a result");
  await shows("Last result: 1 of 1 booking assigned.");
  expect(app.sent("/api/generate")).toHaveLength(1);
});

test("a history change during the latest-result check prevents generation", async () => {
  const app = await open(files(), "files");
  const latest = Promise.withResolvers<unknown>();
  app.handlers["/api/latest_generation_result"] = () => latest.promise;
  await waitFor(() => expect(box(/All 2 instructors/).disabled).toBe(false));
  tick(/All 2 instructors/);
  press("Match slot");
  await waitFor(() => expect(app.sent("/api/latest_generation_result")).toHaveLength(1));
  await act(async () => {
    app.source.store.setState({ history: "none" });
    latest.resolve({ ok: true, has_result: false });
  });
  expect(app.sent("/api/generate")).toHaveLength(0);
  expect(off("Match slot")).toBe(true);
});
