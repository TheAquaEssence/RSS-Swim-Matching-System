import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Workspace } from "../api/generated";
import { MatchingApp } from "../MatchingApp";
import { WorkflowProvider } from "../state/WorkflowProvider";
import { createWorkflow } from "../state/workflow";
import { createImportSource, unsaved } from "./source";

type Handler = (body: FormData | Record<string, unknown> | undefined) => unknown;
type Call = { path: string; body: Parameters<Handler>[0] };

const JOB = "job_" + "1".repeat(32);
const counts = { usable: 1, held: 1, excluded: 2 };

function week(change: Partial<Workspace> = {}): Workspace {
  return {
    id: JOB, version: "a".repeat(32), shared: true, monday: "selection", phase: "preview", choice: "keep", staff: {},
    pool: ["001", "1"], saved: true, warnings: [], history: false, history_source: "database", selected_session_ids: [], types: [],
    history_summary: { source: "database", terms: [], slots: 1, swimmers: 2, covered: 1, links: 1, message: "" },
    slots: [
      { index: 0, weekday: "Monday", date: "", term: "", start: "16:00", classes: 1, enrolled: 1, bookings: 1, available: 2,
        assigned_groups: 0, membership: { "0201": ["001"] }, messages: [], status: "unprocessed", exported: false },
      { index: 1, weekday: "Tuesday", date: "", term: "", start: "16:00", classes: 1, enrolled: 1, bookings: 1, available: 2,
        assigned_groups: 0, messages: ["CAT 1 is blank."], status: "blocked", lesson: "0202", names: { "0202": "Beginner" },
        category: "", exported: false } as Workspace["slots"][number],
    ],
    ...change,
  };
}

const summary = (groups: unknown[] = [], retry: unknown = null) => ({ groups, counts, retry });
const settings = (files: Record<string, string> = {}, ready = true) => ({
  source_readiness: ready ? {
    status: "ready", can_generate: true, sources: {}, group_count: 1, incomplete_groups: [], unregistered_swimmer_ids: [],
    existing_assignment_count: 0, pool: { mode: "csv", usable: 1, incomplete: 0, disputed: 0 },
  } : { status: "blocked", error_kind: "source", can_generate: false, error: "Select a fixed class roster for this slot.", sources: {} },
  default_files: {}, deselected_session_ids: [],
  last_selected_files: { classes: "", swimmers: "", instructors: "", historical_pairings: "", ...files },
  use_db_instructors: true,
});

/** Answer by path. An unexpected request fails the test instead of passing quietly. */
function serve(handlers: Record<string, Handler | unknown>) {
  const calls: Call[] = [];
  const all: Record<string, unknown> = {
    "/api/heartbeat": { ok: true }, "/api/weekly": {},
    "/api/assessments": { types: [], swimmers: 2, assessed: 1, assessments: [] },
    [`/api/weekly/${JOB}/import-summary`]: summary(), ...handlers,
  };
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit = {}) => {
    const body = init.body instanceof FormData ? init.body : init.body ? JSON.parse(String(init.body)) : undefined;
    if (!(path in all)) throw new Error(`Unexpected request ${path}`);
    if (path !== "/api/heartbeat") calls.push({ path, body });
    const answer = all[path];
    const value = await (typeof answer === "function" ? (answer as Handler)(body) : answer);
    return value instanceof Response ? value : Response.json(value);
  }));
  return { calls, handlers: all, sent: (path: string) => calls.filter(call => call.path === path) };
}

const refuse = (error: string, status = 400) => () => Response.json({ ok: false, error }, { status });
const text = (name: string, content = "x") => new File([content], name);
const button = (name: string | RegExp, scope: HTMLElement = screen.getByRole("main")) => within(scope).getByRole("button", { name });
const press = (name: string | RegExp, scope?: HTMLElement) => fireEvent.click(button(name, scope));
const answer = (name: string | RegExp) => press(name, screen.getByRole("dialog"));
const choose = (name: string, file: File) => fireEvent.change(screen.getByLabelText(`${name} input`), { target: { files: [file] } });
const pick = (name: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
const shows = (pattern: string | RegExp) => waitFor(() => expect(screen.getByRole("main").textContent).toMatch(pattern));

function open(handlers: Record<string, unknown>) {
  const server = serve(handlers);
  const source = createImportSource();
  const workflow = createWorkflow();
  const view = render(<WorkflowProvider workflow={workflow}><MatchingApp source={source} /></WorkflowProvider>);
  return { ...server, ...view, source, workflow };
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
  delete window.AquaDesktop;
  vi.unstubAllGlobals();
});

async function checked(handlers: Record<string, unknown> = {}) {
  const app = open({ "/api/weekly/preview": () => week(), ...handlers });
  await waitFor(() => expect(button("Choose Jackrabbit bundle").getAttribute("aria-disabled")).not.toBe("true"));
  choose("Choose Jackrabbit bundle", text("export.json"));
  choose("Choose available instructors", text("pool.csv"));
  press("Check files");
  await shows("Ready to match1 booking");
  return app;
}

test("checks a bundle with saved history by default and reports reconciled counts", async () => {
  const { sent, source } = await checked();
  const body = sent("/api/weekly/preview")[0]?.body as FormData;
  expect(Object.fromEntries([...body].filter(([, value]) => typeof value === "string"))).toEqual({
    mode: "shared", choice: "keep", profileSource: "saved", history_source: "database",
  });
  expect((body.get("bundle") as File).name).toBe("export.json");
  expect((body.get("profiles") as File).name).toBe("pool.csv");
  await shows(/Held1Other programs and sizes2/);
  expect(unsaved(source.store.getState())).toBe(false);
  // The booking is matched only after another step asks about it.
  expect(sent(`/api/weekly/${JOB}/run`)).toEqual([]);
});

test("a history file covers one run and the next bundle returns to saved history", async () => {
  const { sent, source } = await checked();
  pick("Teaching history", "csv");
  expect(button("Check files").getAttribute("aria-disabled")).toBe("true");
  choose("Choose history file", text("one-run.csv"));
  press("Check files");
  await waitFor(() => expect(sent("/api/weekly/preview")).toHaveLength(2));
  const body = sent("/api/weekly/preview")[1]?.body as FormData;
  expect([body.get("history_source"), (body.get("history") as File).name]).toEqual(["csv", "one-run.csv"]);
  expect(sent("/api/history/import")).toEqual([]);
  await waitFor(() => expect(source.store.getState().changed).toBe(false));
  choose("Change Jackrabbit bundle", text("next.json"));
  expect(source.store.getState()).toMatchObject({ history: undefined, historyFile: undefined });
});

test("a reloaded import shows the history it was checked with", async () => {
  open({ "/api/weekly": week({ history_source: "csv" }) });
  await shows("File from the last check");
  expect((screen.getByLabelText("Teaching history") as HTMLSelectElement).value).toBe("csv");
});

test("a rejected replacement keeps the last import and shows only the operator's message", async () => {
  const { handlers, workflow } = await checked();
  const before = workflow.snapshot();
  handlers["/api/weekly/preview"] = refuse("Class 0203: check the time.\u0007");
  choose("Change Jackrabbit bundle", text("broken.json"));
  press("Check files");
  await shows(/Class 0203: check the time\.The last checked import is still open/);
  expect(workflow.snapshot()).toBe(before);
  // The open import no longer matches the chosen files, so matching waits.
  expect(button("Check files")).toBeDefined();
  press("Keep checked files");
  expect(button("Select slots")).toBeDefined();
  expect(screen.getByRole("main").textContent).toContain("export.json");
  expect(screen.getByRole("main").textContent).not.toContain("0203: check");
  choose("Change Jackrabbit bundle", text("broken.json"));
  handlers["/api/weekly/preview"] = () => new Response("private trace", { status: 500 });
  press("Check files");
  await shows("The last checked import is still open.");
  expect(screen.getByRole("main").textContent).not.toContain("private");
});

test("a file chosen during a check still needs its own check", async () => {
  const { handlers, source } = await checked();
  let finish!: (value: unknown) => void;
  handlers["/api/weekly/preview"] = () => new Promise((resolve) => { finish = resolve; });
  choose("Change available instructors", text("second.csv"));
  press("Check files");
  await waitFor(() => expect(finish).toBeDefined());
  act(() => source.change({ pool: text("third.csv") }));
  await act(async () => finish(week({ version: "b".repeat(32) })));
  await waitFor(() => expect(button("Check files")).toBeDefined());
  expect(source.store.getState()).toMatchObject({ changed: true, pool: { name: "third.csv" } });
});

test("a cancelled check discards the late reply", async () => {
  const { handlers, workflow } = await checked();
  let finish!: (value: unknown) => void;
  handlers["/api/weekly/preview"] = () => new Promise((resolve) => { finish = resolve; });
  choose("Change available instructors", text("second.csv"));
  press("Check files");
  await waitFor(() => expect(finish).toBeDefined());
  press("Cancel check");
  await act(async () => finish(week({ version: "b".repeat(32) })));
  expect(workflow.snapshot()?.version).toBe("a".repeat(32));
});

test("answers are lost only after a warning", async () => {
  const { handlers, sent } = await checked();
  handlers[`/api/weekly/${JOB}/adjust`] = () => week({ version: "b".repeat(32),
    history_edits: [{ swimmer_id: "001", instructor_id: "1", session: "Old", action: "exclude" }] });
  press(/^Confirm program/);
  expect(screen.getByRole("dialog").textContent).toMatch(/Cancel to keep it held/);
  answer("Include as Ready Set Swim");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(sent(`/api/weekly/${JOB}/adjust`)[0]?.body).toEqual({ version: "a".repeat(32), lessons: ["0202"] });
  choose("Change Jackrabbit bundle", text("next.json"));
  press("Check files");
  expect(sent("/api/weekly/preview")).toHaveLength(1);
  answer("Cancel");
  expect(sent("/api/weekly/preview")).toHaveLength(1);
  press("Check files");
  answer("Replace import");
  await waitFor(() => expect(sent("/api/weekly/preview")).toHaveLength(2));
});

test("a failed answer keeps its dialog and the import", async () => {
  await checked({ [`/api/weekly/${JOB}/adjust`]: refuse("Refresh before changing this import.", 409) });
  press(/^Confirm program/);
  answer("Include as Ready Set Swim");
  await waitFor(() => expect(screen.getByRole("dialog").textContent).toContain("Refresh before changing this import."));
  expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Reload import" })).toBeDefined();
});

test("retry outcomes and a failed capture stay separate from adapted needs", async () => {
  const item = (code: string, title: string) => ({ code, title, count: 1, source: "", assumption: "", action: "Confirm it.", bookings: [[0, "0201"]] });
  const { sent } = await checked({ [`/api/weekly/${JOB}/import-summary`]: summary(
    [{ code: "optional", title: "Optional", items: [item("support_unknown", "Adapted requirement unknown"), item("support", "Adapted requirement")] }],
    { outcome: "auth_lost", records_without_id: 0, files: [{ file: "students.csv", records: 3, eligible: 3, recovered: 2, unresolved: 1 }] }) });
  await shows("Adapted requirement unknown");
  await shows("The sign-in ended before every failed read was tried again.");
  expect(screen.getByRole("row", { name: "students.csv 3 3 2 1" })).toBeDefined();
  // Showing the outcome reads the stored summary and nothing else.
  expect(new Set(sent(`/api/weekly/${JOB}/import-summary`).map(({ body }) => body))).toEqual(new Set([undefined]));
});

test("an export without retry evidence never claims success", async () => {
  await checked();
  await shows("blank fields are not confirmed as empty");
});

test("profile conflicts wait for a choice and saving is separate", async () => {
  const conflict = (choice: "" | "incoming") => [{ instructor_id: "001", name: "Synthetic One", missing: [], filled: {},
    conflicts: [{ field: "can_teach_adapted", stored: "1", incoming: "0", applied: "0", choice, labels: ["1", "0"] }] }];
  const { handlers, sent, source } = await checked({ "/api/weekly/preview": () => week({ staff_review: conflict("") }) });
  expect((screen.getByLabelText("Teaches adapted for Synthetic One") as HTMLSelectElement).value).toBe("");
  expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
  pick("Teaches adapted for Synthetic One", "incoming");
  expect(unsaved(source.store.getState())).toBe(true);
  handlers[`/api/weekly/${JOB}/adjust`] = () => week({ version: "b".repeat(32), staff_review: conflict("incoming") });
  press("Apply 1 choice…");
  answer("Apply 1 choice");
  await waitFor(() => expect(button("Save 1 file value…")).toBeDefined());
  press("Save 1 file value…");
  answer("Save 1 value");
  await waitFor(() => expect(sent(`/api/weekly/${JOB}/adjust`)).toHaveLength(2));
  expect(sent(`/api/weekly/${JOB}/adjust`).map(({ body }) => body)).toEqual([
    { version: "a".repeat(32), profiles: { "001": { can_teach_adapted: "incoming" } } },
    { version: "b".repeat(32), save_profiles: true },
  ]);
});

const outcome = (id: string, status: string, more = {}) => ({
  id, status, kind: "reported", swimmer_id: "001", instructor_id: "1", session: id || "New", stored: "4", incoming: "6",
  origin: "staff", verified: "", ...more,
});

test("history updates save only reviewed values and never bulk-replace verified ones", async () => {
  const { sent } = await checked({
    "/api/history/preview": (body: unknown) => {
      const chosen = JSON.parse(String((body as FormData).get("decisions")));
      const state = (id: string) => ({ stored: "kept", incoming: "use_incoming", confirm_verified: "use_incoming" }[chosen[id] as string] ?? "conflict");
      return { ok: true, notices: [], csv: "rows", outcomes: [
        outcome("", "new"), outcome("Fall", state("Fall")), outcome("Spring", state("Spring")),
        outcome("Winter", state("Winter"), { verified: "2026-01-01T00:00:00" })] };
    },
    "/api/history/import": { ok: true, imported: 3, skipped: 0, unresolved: 1, sessions: ["Fall"] },
  });
  choose("Update saved history…", text("history.csv"));
  await shows("3 different values");
  expect(document.activeElement?.textContent).toBe("Update saved history");
  press("Use file for 2");
  await waitFor(() => expect(button("Save 3 relationships…")).toBeDefined());
  expect(screen.getByRole<HTMLSelectElement>("combobox", { name: /Winter/ }).value).toBe("");
  press("Save 3 relationships…");
  expect(sent("/api/history/import")).toEqual([]);
  answer("Save 3 relationships");
  await shows("3 relationships saved. 1 undecided value kept.");
  const body = sent("/api/history/import")[0]?.body as FormData;
  expect(JSON.parse(String(body.get("decisions")))).toEqual({ Fall: "incoming", Spring: "incoming" });
  press("Return to files");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Import files");
});

test("assessments offer a name match, save only when linked and update the open import", async () => {
  const { sent } = await checked({
    "/api/assessments/import": (body: unknown) => {
      const form = body as FormData, link = JSON.parse(String(form.get("decisions")))["2"]?.link;
      return { version: "f".repeat(64), saving: link ? 1 : 0, applied: form.get("apply") === "1", outcomes: [
        { line: 2, status: link ? "new" : "suggested", swimmer_id: link ?? "", message: "Confirm the swimmer.", ...(link ? { linked: true } : { candidates: ["001", "1"] }) },
        { line: 3, status: "invalid", swimmer_id: "", message: "Check the swimmer type." }] };
    },
    [`/api/weekly/${JOB}/adjust`]: () => week({ version: "b".repeat(32) }),
  });
  choose("Choose assessment file", text("assessments.csv"));
  await shows("2 rows to review");
  expect(button("Save…").getAttribute("aria-disabled")).toBe("true");
  pick("Swimmer for line 2", "001");
  await waitFor(() => expect(button("Save 1 assessment…")).toBeDefined());
  press("Save 1 assessment…");
  answer("Save 1 assessment");
  await shows("1 assessment saved. 1 row left unchanged.");
  expect((sent("/api/assessments/import").at(-1)?.body as FormData).get("version")).toBe("f".repeat(64));
  expect((sent("/api/assessments/import").at(-1)?.body as FormData).get("apply")).toBe("1");
  await waitFor(() => expect(sent(`/api/weekly/${JOB}/adjust`)).toHaveLength(1));
});

test("relationship changes stay in this run and enrollment links show no credit", async () => {
  const row = (session: string, state: "counted" | "link") => ({ swimmer_id: "001", instructor_id: "1", session, evidence: "4 reported lessons",
    count: "", state, action: "", linked: state === "link" });
  const { sent } = await checked({
    [`/api/weekly/${JOB}/history`]: { rows: [row("Fall", "counted"), row("Spring", "link")], summary: week().history_summary },
    [`/api/weekly/${JOB}/adjust`]: () => week({ version: "b".repeat(32) }),
  });
  press(/^Review 1 of 2 swimmers/);
  await shows("Enrollment link only, not counted");
  pick("Use for swimmer 001, instructor 1, Spring", "count");
  expect(button("Apply 1 change…").getAttribute("aria-disabled")).toBe("true");
  pick("Lessons for swimmer 001, instructor 1, Spring", "3");
  press("Apply 1 change…");
  answer("Apply 1 change");
  await waitFor(() => expect(sent(`/api/weekly/${JOB}/adjust`)[0]?.body).toEqual({ version: "a".repeat(32),
    history: [{ swimmer_id: "001", instructor_id: "1", session: "Spring", action: "count", count: "3" }] }));
  expect(sent("/api/history/import")).toEqual([]);
});

function native(path: string) {
  const openInputFile = vi.fn(async () => ({ cancelled: false, path }));
  window.AquaDesktop = { dialogs: { openInputFile } };
  return openInputFile;
}
const FILES = { classes: "C:\\files\\classes.csv", swimmers: "C:\\files\\swimmers.csv" };

test("separate files use the native dialog and refresh after a refusal", async () => {
  const dialog = native("C:\\files\\pool.csv");
  const { handlers, sent } = open({ "/api/settings": settings(FILES), "/api/pick_file": refuse("Keep the evidence file beside its CSV.") });
  pick("Import from", "files");
  await shows("classes.csv");
  fireEvent.click(screen.getByLabelText(/Require the exporter/));
  press("Choose available instructors file");
  await shows("Keep the evidence file beside its CSV.The files above are the current selection.");
  expect(dialog).toHaveBeenCalledExactlyOnceWith("instructors");
  expect(sent("/api/pick_file")[0]?.body).toEqual({ purpose: "instructors", selected_path: "C:\\files\\pool.csv", require_evidence: true });
  expect(sent("/api/settings").length).toBeGreaterThan(1);
  expect(screen.getByRole("main").textContent).not.toContain("C:\\");
  handlers["/api/pick_file"] = { ok: true, review_only: true, retry_summary: "Still missing: 1", warnings: ["Class 0201 is held."] };
  press("Choose available instructors file");
  await shows("No class slot could be verified. The selected files did not change.");
});

test("choosing another class list warns before discarding history changes", async () => {
  native("C:\\files\\other.csv");
  const { sent, source } = open({ "/api/settings": settings(FILES), "/api/pick_file": { ok: true } });
  pick("Import from", "files");
  await shows("classes.csv");
  act(() => source.setEdits([{ swimmer_id: "001", instructor_id: "1", session: "Old", action: "exclude" }]));
  press("Change class list file");
  answer("Cancel");
  expect(sent("/api/pick_file")).toEqual([]);
  press("Change class list file");
  answer("Replace selection");
  await waitFor(() => expect(sent("/api/pick_file")).toHaveLength(1));
  await waitFor(() => expect(source.store.getState().edits).toEqual([]));
});

test("a failed launch read can be tried again", async () => {
  const { handlers } = open({ "/api/weekly": () => new Response("", { status: 500 }) });
  await shows("Could not load the current import.");
  handlers["/api/weekly"] = {};
  press("Load import again");
  await waitFor(() => expect(screen.getByRole("main").textContent).not.toContain("Could not load"));
});
