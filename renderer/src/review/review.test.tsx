import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Booking, ReviewEvidence, SwimmerEvidence, TeachingHistory, Workspace } from "../api/generated";
import { createImportSource } from "../import/source";
import { MatchingApp } from "../MatchingApp";
import { WorkflowProvider } from "../state/WorkflowProvider";
import { createWorkflow } from "../state/workflow";
import { ReviewStep, type ReviewStepProps } from "./ReviewStep";
import { ageText, coverage, issueTitle, records, toSlots } from "./reviewData";

type Slot = Workspace["slots"][number];

const JOB = "job_" + "1".repeat(32);
const WEEK = `/api/weekly/${JOB}`;
const token = (value: number) => value.toString(16).padStart(32, "0");

const issue = (code: string, level: "block" | "required" | "suggested" | "info", text: string, acknowledged = false) => ({ code, level, text, acknowledged });
const booking = (members: [string, number | null][], change: Partial<Booking> = {}): Booking => ({
  instructor: "007", name: "Ana", score: members[0]?.[1] ?? null, fit: "", origin: "compatibility", reason: "Best available fit with Ana.", issues: [], lock: "",
  members: members.map(([swimmer_id, score]) => ({ swimmer_id, score, action: "", flags: [], label: score === null ? "Insufficient information" : "Good match" })),
  original: [], decisions: [], tied: false, history: {}, reason_code: "", missing: {}, eligible: null, competing: [], ...change,
});
const open = (reason_code: string, eligible: number, competing: string[], reason: string): Partial<Booking> => ({
  instructor: "", name: "", score: null, members: [], origin: "unassigned", reason, reason_code, eligible, competing,
  issues: [issue("unassigned", "required", reason)],
});

function slot(index: number, results: Record<string, Booking>, membership: Record<string, string[]>, change: Record<string, unknown> = {}): Slot {
  const assigned = Object.entries(results).filter(([, { instructor }]) => instructor);
  const scores = assigned.flatMap(([, { members }]) => members.map(({ score }) => score));
  const known = scores.filter(score => score !== null);
  return {
    index, weekday: "Monday", weekdays: ["Monday"], date: "2026-01-05", through: "2026-03-09", term: "Winter", start: `${16 + index}:00`, end: `${16 + index}:30`,
    classes: 1, enrolled: 1, bookings: Object.keys(results).length, available: 2, assigned_groups: assigned.length, existing: [], messages: [], overlaps: [],
    status: "complete", exported: true, membership, results, stale: false, finalized: false, changes: [], review_state: "Draft", held: 0, shortage: 0, other_unassigned: 0,
    types: Object.fromEntries(Object.entries(membership).map(([id, ids]) => [id, ids.length === 2 ? "semi-private" : "private"])),
    score_summary: {
      assessed_swimmers: known.length, unassessed_swimmers: scores.length - known.length,
      average_compatibility: known.length ? known.reduce((sum, score) => sum + score, 0) / known.length : null,
      assigned_swimmers: scores.length, unassigned_swimmers: 0, assigned_bookings: assigned.length, unassigned_bookings: 0, capacity_shortage: 0, usable_instructors: 2,
    }, ...change,
  } as unknown as Slot;
}

const absent: TeachingHistory = { state: "absent", instructor_id: null, counts: {}, explanation: "No record of this swimmer.", records: [], ordered: false };
const person = (swimmer_id: string, name: string, change: Partial<SwimmerEvidence> = {}): SwimmerEvidence => ({
  swimmer_id, name, dob: "2018-01-05", age_months: 96, age_source: "dob", needs: [], adapted: "none", personality: "The Fearless/Energetic", corrected: [], history: absent, ...change,
});
const past = (instructor_id: string, term: string, change: Partial<TeachingHistory["records"][number]> = {}): TeachingHistory["records"][number] => ({
  instructor_id, term, evidence: "3 reported lessons", state: "counted", first: null, last: null, covers: 0, corrected: false, ...change,
});

/** Slot 1 has a private booking at 70, a competing pair and two shortages. Slot 2 has a pair at 80. */
function example() {
  const slots = [
    slot(0, {
      "0101": booking([["001", 70]], { lock: "Staff lock" }),
      "0102": booking([["002", null]], open("competing_assignment", 2, ["0101", "0105"], "All eligible instructors are assigned elsewhere.")),
      "0103": booking([["003", null]], open("qualification_failure", 0, [], "No usable instructor meets all teaching qualifications for this booking.")),
      "0105": booking([["006", null]], { instructor: "008", name: "Bea", lock: "Keep" }),
    }, { "0101": ["001"], "0102": ["002"], "0103": ["003"], "0105": ["006"] }),
    slot(1, {
      "0104": booking([["004", 80], ["005", 80]], {
        score: 80, lock: "Manual choice", history: { "004": { instructor_id: "009", counts: { actual: 1, reported: 0 }, familiar: ["007", "009"] } },
        issues: [
          issue("support/004", "suggested", "004 · Adapted-qualified instructor required."), issue("age/005/age_unknown", "suggested", "005 · Age unknown. Baby and adult qualifications required."),
          issue("continuity", "required", "Continuity dispute. Check competing relationships and locks."), issue("fit/005", "required", "005 · Priority review (45%). Preview another instructor.", true),
          issue("pair_age/unknown", "suggested", "Age difference between the booked swimmers could not be verified."),
        ],
      }),
    }, { "0104": ["004", "005"] }),
  ];
  const evidence: ReviewEvidence = {
    version: token(1), source: "database", terms: ["Fall"],
    slots: [
      { index: 0, bookings: { "0101": [person("001", "Ari Alder")], "0102": [person("002", "Bea Birch")], "0103": [person("003", "Cam Cedar", { needs: ["adult"] })], "0105": [person("006", "Fay Fir", { personality: null })] } },
      { index: 1, bookings: { "0104": [
        person("004", "Dev Dogwood", { needs: ["adapted"], adapted: "required", history: {
          state: "confirmed", instructor_id: "009", counts: { actual: 1 }, explanation: "Matching treats this as the current instructor.", ordered: true,
          records: [past("009", "Fall", { evidence: "1 dated actual lessons", first: "2025-10-06T16:00", last: "2025-10-06T16:00" }), past("007", "Spring", { state: "excluded", evidence: "Excluded by staff.", corrected: true })],
        } }),
        person("005", "Eli Elm", { dob: null, age_months: null, age_source: "unknown", needs: ["baby", "adult", "adapted"], adapted: "unknown", personality: null, history: {
          state: "disputed", instructor_id: null, counts: {}, explanation: "Ambiguous teaching history.", ordered: false, records: [past("007", "Fall"), past("008", "Fall")],
        } }),
      ] } },
    ],
    instructors: Object.fromEntries([["007", "Ana"], ["008", "Bea"], ["009", "Cleo"]].map(([id, name]) => [id, {
      name: name!, supplied: id !== "009", captain: false, qualifications: ["Adults"], unrecorded: ["Babies"], colors: ["Blue"], styles: [],
    }])),
  };
  return { slots, evidence };
}

function serve({ slots, evidence }: { slots: Slot[]; evidence?: ReviewEvidence }, change: Partial<Workspace> = {}) {
  let version = 1;
  let report: Workspace = {
    id: JOB, version: token(version), shared: true, monday: "selection", phase: "finished", choice: "keep", staff: { "007": "Ana 007", "008": "Bea 008" },
    pool: ["007", "008"], saved: true, warnings: [], history: true, history_source: "database", selected_session_ids: [1], types: [], slots, ...change,
  };
  const calls: string[] = [];
  const set = (next: Partial<Workspace>, bump = true) => (report = { ...report, ...(bump ? { version: token(++version) } : {}), ...next });
  const handlers: Record<string, (query: URLSearchParams) => unknown> = {
    "/api/heartbeat": () => ({ ok: true }),
    "/api/weekly": () => report,
    "/api/assessments": () => ({ types: [], swimmers: 1, assessed: 0, assessments: [] }),
    [`${WEEK}/import-summary`]: () => ({ groups: [], counts: { usable: 1, held: 0, excluded: 0 }, retry: null }),
    [`${WEEK}/choices`]: () => set({ phase: "finished", slots: report.slots.map(item => (item.status === "ready" ? { ...item, status: "unprocessed" } : item) as Slot) }),
    [`${WEEK}/review-evidence`]: (query) => (query.get("version") === report.version && evidence ? { ...evidence, version: report.version }
      : Response.json({ error: "Results changed. Refresh the review." }, { status: 409 })),
  };
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    const url = new URL(path, "http://127.0.0.1");
    calls.push(url.pathname);
    const handler = handlers[url.pathname];
    if (!handler) throw new Error(`Unexpected request ${path}`);
    const value = await handler(url.searchParams);
    return value instanceof Response ? value : Response.json(value);
  }));
  return { handlers, set, calls };
}

const main = () => screen.getByRole("main");
const button = (name: string | RegExp, scope: HTMLElement = main()) => within(scope).getByRole("button", { name });
const press = (name: string | RegExp, scope?: HTMLElement) => fireEvent.click(button(name, scope));
const panel = () => within(main()).getByRole("complementary", { name: "Booking details" });
const views = () => within(screen.getByRole("group", { name: "Show" })).getAllByRole("button").map(({ textContent }) => textContent);
const shows = (pattern: string | RegExp) => waitFor(() => expect(main().textContent).toMatch(pattern), { timeout: 3000 });
const summary = () => Object.fromEntries([...main().querySelectorAll("header dl > div")].map(item => [item.querySelector("dt")?.textContent, item.querySelector("dd")?.textContent]));

async function start(server: ReturnType<typeof serve>, props: ReviewStepProps = {}, expected: RegExp = /Ari Alder|Swimmer 001/) {
  history.replaceState(null, "", "/#review");
  const source = createImportSource();
  const workflow = createWorkflow();
  render(<WorkflowProvider workflow={workflow}><MatchingApp source={source} steps={{ review: { view: <ReviewStep {...props} /> } }} /></WorkflowProvider>);
  await shows(expected);
  return { ...server, workflow };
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

test("a private 70 and a fully assessed pair at 80 average 76.7%, with separate denominators", async () => {
  await start(serve(example()));
  // Two of the four assigned swimmers' slots are partly unassessed, and nobody unassigned enters the average.
  expect(summary()).toEqual({ "Bookings assigned": "3 of 5", "Swimmers assigned": "4 of 6", Assessed: "3 of 4", Compatibility: "76.7%" });
  press(/^1 16:00/);
  expect(summary()).toEqual({ "Bookings assigned": "2 of 4", "Swimmers assigned": "2 of 4", Assessed: "1 of 2", Compatibility: "70%" });
});

test("a measured zero is not a missing score, and outdated scores leave the average", () => {
  const counts = (...slots: Slot[]) => coverage(records({ slots } as unknown as Workspace, undefined));
  const zero = slot(0, { a: booking([["1", 0]]) }, { a: ["1"] });
  const unknown = slot(1, { b: booking([["2", null]]) }, { b: ["2"] });
  const old = slot(2, { c: booking([["3", 90]]) }, { c: ["3"] }, { stale: true, invalid: { c: "Adult qualification required." } });
  expect(counts(zero)).toMatchObject({ assessed: 1, compatibility: 0 });
  expect(counts(unknown)).toMatchObject({ assessed: 0, scored: 1, compatibility: null });
  // A correction can leave an instructor who is no longer eligible. That booking is not covered.
  expect(counts(zero, unknown, old)).toEqual({ bookings: 3, assignedBookings: 2, swimmers: 3, assignedSwimmers: 2, assessed: 1, scored: 2, compatibility: 0 });
});

test("counts follow search and filters without putting them in the address", async () => {
  await start(serve(example()));
  expect(views()).toEqual(["All bookings 5", "Needs attention 3", "Unassigned 2"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "0102" } });
  expect(views()).toEqual(["All bookings 1", "Needs attention 1", "Unassigned 1"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
  for (const [label, value, count] of [["Type", "semi-private", 1], ["Instructor", "008", 1], ["Lock", "staff", 1]] as const) {
    press("Filter");
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
    press("Filter bookings", dialog);
    expect(views()[0]).toBe(`All bookings ${count}`);
    expect(location.hash).not.toMatch(/008/);
    press(/^Remove filter/);
  }
  expect(within(main()).queryByRole("checkbox")).toBeNull();
});

test("follows a competing booking hidden by the filters, and back to the same list, scroll and link", async () => {
  await start(serve(example()));
  press(/^1 16:00/);
  press(/^Unassigned/);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Birch" } });
  const list = main().querySelector<HTMLElement>("table")!.parentElement!;
  list.scrollTop = 40;
  press(/^Bea Birch/);
  expect(panel().textContent).toMatch(/2 qualified, 0 free/);
  expect(panel().textContent).toMatch(/Ana.*Teaches Ari Alder.*Locked by staff/);
  expect(panel().textContent).toMatch(/Bea.*Teaches Fay Fir.*Kept/);
  press("Ari Alder", panel());
  expect(within(panel()).getByRole("heading", { level: 2 }).textContent).toBe("Ari Alder");
  expect(views()).toEqual(["All bookings 4", "Needs attention 2", "Unassigned 2"]);
  list.scrollTop = 0;
  press(/Back to Bea Birch/, panel());
  expect(within(panel()).getByRole("heading", { level: 2 }).textContent).toBe("Bea Birch");
  expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("Birch");
  expect(views()[2]).toBe("Unassigned 1");
  expect(location.hash).toBe("#review?show=unassigned");
  expect(list.scrollTop).toBe(40);
  expect(document.activeElement?.textContent).toBe("Ari Alder");
  expect(within(panel()).queryByRole("button", { name: /Back to/ })).toBeNull();

  // Closing from the followed booking also returns to the first row.
  press("Fay Fir", panel());
  press("Close booking details", panel());
  expect(within(main()).queryByRole("complementary")).toBeNull();
  expect(views()[2]).toBe("Unassigned 1");
  expect(list.scrollTop).toBe(40);
  expect(document.activeElement).toBe(button(/^Bea Birch/));
});

test("nobody qualified is not the same as nobody free", async () => {
  await start(serve(example()));
  const cells = (name: RegExp) => button(name).closest("tr")?.textContent;
  expect(cells(/^Bea Birch/)).toContain("Nobody free");
  expect(cells(/^Cam Cedar/)).toContain("Nobody qualified");
  press(/^Cam Cedar/);
  expect(panel().textContent).toMatch(/0 qualified, 0 free/);
  expect(panel().textContent).toContain("No usable instructor meets all teaching qualifications");
  expect(panel().textContent).toContain("Adult qualification");
  const one = booking([], open("unassigned_with_eligible_instructor", 2, ["x"], "An eligible instructor remains unassigned."));
  expect(issueTitle(one.issues[0]!, one)).toBe("Qualified instructor free");
});

test("a pair shows every warning, both members and each history state", async () => {
  await start(serve(example()));
  const row = button(/^Dev Dogwood/).closest("tr")!;
  expect(row.textContent).toMatch(/Continuity dispute.*Adapted needs.*2 more/);
  expect(row.textContent).toMatch(/Cleo.*Disputed/);
  press(/^Dev Dogwood/);
  const warnings = within(panel()).getByRole("region", { name: "Warnings" });
  expect(within(warnings).getAllByRole("heading").map(({ textContent }) => textContent)).toEqual(
    ["Continuity dispute", "Adapted needs", "Age missing", "Age gap unknown", "Good match"]);
  expect(warnings.textContent).toMatch(/Dev Dogwood: Adapted-qualified instructor required/);
  expect(warnings.textContent).toMatch(/AcknowledgedEli Elm: Priority review/);
  const [dev, eli] = ["Dev Dogwood", "Eli Elm"].map(name => within(panel()).getByRole("region", { name }).textContent);
  expect(dev).toMatch(/Swimmer ID004.*8 y.*Adapted qualification.*Confirmed: Cleo, 1 lesson taught/);
  expect(dev).toMatch(/This booking changes the instructor to someone who has taught this swimmer before/);
  expect(dev).toMatch(/Cleo, Fall.*2025.*Ana, Spring.*Left out by staff/);
  expect(eli).toMatch(/Birth dateNot recorded.*Unknown.*Baby, adult, and adapted qualifications.*as a precaution.*Not assessed.*Disputed/);
  expect(eli).toMatch(/order is unknown/);
  expect(panel().textContent).toMatch(/Saved history, Fall/);
  expect(panel().textContent).not.toMatch(/confidence/i);
});

test("missing evidence keeps the results readable by ID and can be loaded again", async () => {
  const data = example();
  const server = serve({ slots: data.slots });
  await start(server);
  await shows("Swimmers are listed by ID");
  expect(button(/^Swimmer 001/)).toBeDefined();
  expect(summary().Compatibility).toBe("76.7%");
  server.handlers[`${WEEK}/review-evidence`] = () => ({ ...data.evidence, version: token(1) });
  press("Load details again");
  await shows("Ari Alder");
  expect(main().textContent).not.toContain("listed by ID");
});

test("opened before the waiting slots are released, Review reads and offers one way to finish", async () => {
  const data = example();
  const waiting = { ...slot(2, {}, { "0109": ["009"] }), exported: false, status: "ready" } as Slot;
  const server = await start(serve({ ...data, slots: [...data.slots, waiting] }, { phase: "paused" }));
  await shows("1 selected slot not matched yet");
  press(/^3 18:00/);
  expect(main().textContent).toContain("This slot is not matched");
  press("Leave 1 slot unmatched");
  await waitFor(() => expect(main().textContent).not.toContain("not matched yet"));
  expect(server.calls.filter(path => path.endsWith("/choices"))).toHaveLength(1);
});

test("results that arrive during matching keep the open booking and add no polling", async () => {
  const data = example();
  const next = { ...data.slots[1], exported: false, status: "ready" } as Slot;
  const server = await start(serve({ ...data, slots: [data.slots[0]!, next] }, { phase: "running", active: 1 }));
  await shows("Matching continues");
  press(/^Ari Alder/);
  server.set({ slots: data.slots }, false);
  await shows("Dev Dogwood");
  expect(within(panel()).getByRole("heading", { level: 2 }).textContent).toBe("Ari Alder");
  // One read for each set of finished slots. Progress alone asks for the state of the run.
  expect(server.calls.filter(path => path.endsWith("/review-evidence"))).toHaveLength(2);
  // Completion advances the revision. Keep the booking open and load its new evidence.
  data.evidence.slots[0]!.bookings["0101"]![0]!.name = "Ari Updated";
  server.set({ phase: "finished" });
  await waitFor(() => expect(main().textContent).not.toContain("Matching continues"), { timeout: 3000 });
  await waitFor(() => expect(within(panel()).getByRole("heading", { level: 2 }).textContent).toBe("Ari Updated"));
});

test("later work can add actions with the reason they are unavailable", async () => {
  const data = example();
  const finalized = { ...data.slots[0], finalized: true } as Slot;
  const bulk = vi.fn();
  await start(serve({ ...data, slots: [finalized, data.slots[1]!] }), { actions: {
    booking: ({ record, unavailable }) => <button type="button">Change {record.id}{unavailable}</button>,
    issue: (_, { code }) => <button type="button">Acknowledge {code}</button>, bulk,
  } });
  press(/^Ari Alder/);
  expect(button("Change 0101This slot is finalized.", panel())).toBeDefined();
  press(/^Dev Dogwood/);
  expect(button("Change 0104", panel())).toBeDefined();
  expect(button("Acknowledge support/004", panel())).toBeDefined();
  fireEvent.click(within(main()).getByRole("checkbox", { name: "Select Ari Alder" }));
  press("Act on 1 selected");
  expect(bulk.mock.calls[0]?.[0].map(({ id }: { id: string }) => id)).toEqual(["0101"]);
});

test("names slots by weekday and adds the term only when it is needed", () => {
  const { slots } = example();
  const names = (...changes: Record<string, unknown>[]) => toSlots({ slots: changes.map((change, index) => ({ ...slots[0], index, ...change })), phase: "finished" } as unknown as Workspace)
    .map(({ day, state }) => [day, state?.text]);
  expect(names({}, { weekday: "Tuesday", weekdays: ["Tuesday"], finalized: true })).toEqual([["Monday", "2 unassigned"], ["Tuesday", "Finalized"]]);
  expect(names({ stale: true }, { term: "Spring", held: 1 })).toEqual([["Monday, Winter", "Outdated"], ["Monday, Spring", "1 held, 1 unassigned"]]);
  expect([0, 7, 31, 36, 60].map(ageText)).toEqual(["0 m", "7 m", "2 y 7 m", "3 y", "5 y"]);
});

test("a mismatched evidence version cannot label a current booking", async () => {
  const data = example();
  const server = serve(data);
  server.handlers[`${WEEK}/review-evidence`] = () => ({ ...data.evidence, version: token(2) });
  await start(server);
  await shows("Swimmers are listed by ID");
  expect(main().textContent).not.toContain("Ari Alder");
  expect(summary().Compatibility).toBe("76.7%");
});

test("a held booking stays visible with its remedy but does not count as a staffing shortage", async () => {
  const data = example();
  const first = data.slots[0]!;
  if (!first.exported) throw new Error("Expected a reviewed slot");
  first.held = 1;
  const reason = "Held for review. Check the booked pair.";
  first.held_rosters = { "0103": { ids: ["003"], reason } };
  first.results["0103"] = booking([], {
    ...open("pair_limits", 0, [], reason),
    issues: [issue("unassigned", "block", reason + " Verify membership.")],
  });
  await start(serve(data));
  expect(views()).toEqual(["All bookings 5", "Needs attention 3", "Unassigned 1"]);
  press(/^Cam Cedar/);
  expect(panel().textContent).toContain("Held for review. Check the booked pair. Verify membership.");
});

test("fairness explains the service's minimum, average and displaced alternative", async () => {
  const data = example();
  const first = data.slots[0]!;
  if (!first.exported) throw new Error("Expected a reviewed slot");
  first.results["0101"]!.decisions = [{
    code: "fairness", original_minimum: 45, minimum: 58, maximum_average: 71.5, average: 70,
    alternative_instructor_id: "008", alternative_score: 80,
  }];
  await start(serve(data));
  press(/^Ari Alder/);
  expect(panel().textContent).toContain("Raised the lowest score in this slot from 45% to 58%. The slot average went from 71.5% to 70%. The alternative was Bea, 80%.");
});
