import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../App";
import { createWorkflow } from "../state/workflow";
import { WorkflowProvider } from "../state/WorkflowProvider";
import { readOperator, saveOperator } from "./shared";
import { useMaintenance } from ".";

const digest = (letter: string) => letter.repeat(64);
const job = `job_${"a".repeat(32)}`;
const json = (body: unknown, status = 200) => Response.json(body, { status });
const stale = () => json({ ok: false, error: "private detail" }, 409);

type Reply = unknown | ((body: unknown, url: URL) => Response);
let replies: Record<string, Reply>;
let sent: { key: string; url: URL; body: unknown }[];

/** Answer like the local service. Any request the test did not expect fails it. */
async function serve(input: RequestInfo | URL, init: RequestInit = {}) {
  const url = new URL(String(input), "http://127.0.0.1");
  const key = `${init.method ?? "GET"} ${decodeURIComponent(url.pathname)}`;
  if (key === "POST /api/heartbeat") return json({ ok: true });
  let body: unknown = typeof init.body === "string" ? JSON.parse(init.body)
    : init.body instanceof FormData ? Object.fromEntries(init.body) : undefined;
  const purpose = (body as { purpose?: string } | undefined)?.purpose;
  const found = [purpose && key.endsWith("/load") ? `${key} ${purpose}` : "", key].find((name) => name in replies);
  if (key !== "POST /api/heartbeat") sent.push({ key, url, body });
  if (!found) throw new Error(`Unexpected request: ${key}`);
  const reply = replies[found];
  return typeof reply === "function" ? reply(body, url) as Response : json(reply);
}

const writes = (key: string) => sent.filter((request) => request.key === key).map(({ body }) => body);

const table = (purpose: string, title: string, names: string[], extra: object[] = []) => ({
  ok: true, purpose, version: digest("a"), path: "table.csv", item_singular: "color", item_plural: "colors",
  title_field: title, field_columns: [title, "traits"],
  items: names.map((name, index) => ({
    client_key: `existing-${index + 1}`, id: String(index + 1), fields: { [title]: name, traits: "" }, ...extra[index] })),
});

const instructor = (instructor_id: string, change = {}) => ({
  instructor_id, first_name: "Ada", last_name: "Example", primary_color_id: "1", secondary_color_id: "2",
  primary_style_id: "1", secondary_style_id: "1", is_team_captain: 0, can_teach_babies: 0, can_teach_adults: 1,
  can_teach_adapted: null, profile_source: 2, needs_update: true, updated_at: "2026-12-01T10:00:00+00:00", updated_by: null, ...change,
});

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("CSS", { escape: (value: string) => value });
  vi.stubGlobal("fetch", vi.fn(serve));
  sent = [];
  replies = {
    "POST /api/reference_table/load personality_colors": table("personality_colors", "color_name", ["Blue", "Gold", "Old"], [{}, {}, { retired: true }]),
    "POST /api/reference_table/load instructor_styles": table("instructor_styles", "style_name", ["Calm"]),
    "GET /api/instructors": { ok: true, instructors: [instructor("001"), instructor("1", { first_name: "Bo", needs_update: false, can_teach_adapted: 1 })] },
    "GET /api/instructors/import/last": { ok: true, last_import: null },
  };
});

afterEach(() => {
  cleanup();
  history.replaceState(null, "", "/");
  localStorage.clear();
  saveOperator("");
  delete window.AquaDesktop;
  vi.unstubAllGlobals();
});

function Renderer() {
  return <App {...useMaintenance()} />;
}

function open(view: string, workflow = createWorkflow()) {
  history.replaceState(null, "", `/#${view}`);
  return render(<WorkflowProvider workflow={workflow}><Renderer /></WorkflowProvider>);
}

const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const upload = (label: string, name = "file.csv") => fireEvent.change(
  screen.getByLabelText(label, { selector: "input" }), { target: { files: [new File(["a,b\n"], name)] } });
const dialog = () => within(screen.getByRole("dialog"));
const unsaved = () => (history.state as { unsaved?: boolean } | null)?.unsaved === true;

test("profiles keep literal IDs, send only edits and hold a stale draft", async () => {
  replies["PATCH /api/instructors/001"] = stale;
  saveOperator("Synthetic Operator");
  open("instructors");
  fireEvent.click(await screen.findByRole("button", { name: /Ada Example 001/ }));
  expect(screen.getByRole("heading", { name: "Ada Example" })).toBe(document.activeElement);
  expect(screen.getByRole("button", { name: "Save profile" }).getAttribute("aria-disabled")).toBe("true");
  // An unset qualification stays unset until staff answer it. A retired color cannot be newly chosen.
  const adapted = within(screen.getByRole("group", { name: "Adapted needs" }));
  expect((adapted.getByLabelText("Not set") as HTMLInputElement).checked).toBe(true);
  expect(within(screen.getByLabelText("Primary color")).queryByRole("option", { name: /Old/ })).toBeNull();
  fireEvent.click(adapted.getByLabelText("No"));
  type("First name", "Adah");
  expect(unsaved()).toBe(true);
  press("Save profile");
  expect((await screen.findByRole("alert")).textContent).toMatch(/changed after you opened it. Nothing was saved/);
  expect(document.body.textContent).not.toContain("private detail");
  expect(writes("PATCH /api/instructors/001")).toEqual([{
    first_name: "Adah", can_teach_adapted: 0, expected_updated_at: "2026-12-01T10:00:00+00:00", operator: "Synthetic Operator",
  }]);
  expect((screen.getByLabelText("First name") as HTMLInputElement).value).toBe("Adah");

  replies["PATCH /api/instructors/001"] = { ok: true, instructor: instructor("001", { first_name: "Adah", can_teach_adapted: 0, needs_update: false }) };
  press("Save profile");
  await screen.findByRole("button", { name: /Adah Example 001/ });
  await waitFor(() => expect(unsaved()).toBe(false));
});

test("asks before discarding a draft, and Escape uses the same question", async () => {
  open("instructors");
  fireEvent.click(await screen.findByRole("button", { name: /Ada Example 001/ }));
  fireEvent.click(screen.getByLabelText(/Team captain/));
  expect(["Babies", "Adults", "Adapted needs"].map((name) => (
    within(screen.getByRole("group", { name })).getByLabelText("Yes") as HTMLInputElement).checked)).toEqual([true, true, true]);
  press(/Bo Example/);
  fireEvent.click(dialog().getByRole("button", { name: "Keep editing" }));
  expect(screen.getByRole("complementary", { name: "Ada Example" })).toBeDefined();
  fireEvent.keyDown(screen.getByLabelText("First name"), { key: "Escape" });
  fireEvent.click(dialog().getByRole("button", { name: "Discard changes" }));
  expect(screen.queryByRole("complementary")).toBeNull();
  expect(writes("PATCH /api/instructors/001")).toEqual([]);
});

test("a draft survives leaving the view, and a clean view reloads on return", async () => {
  open("instructors");
  fireEvent.click(await screen.findByRole("button", { name: /Ada Example 001/ }));
  type("First name", "Draft");
  const reads = () => sent.filter(({ key }) => key === "GET /api/instructors").length;
  expect(reads()).toBe(1);
  press("Import");
  history.back();
  await waitFor(() => expect(location.hash).toBe("#instructors"));
  expect((screen.getByLabelText("First name") as HTMLInputElement).value).toBe("Draft");
  expect(reads()).toBe(1);
  type("First name", "Ada");
  await waitFor(() => expect(reads()).toBe(2));
});

test("import review saves only chosen fields against the reviewed version, then undo names its import", async () => {
  replies["POST /api/instructors/import/preview"] = {
    ok: true, csv: "checked text", version: digest("b"), unchanged: 0, warnings: ["One row was skipped."],
    new: [{ ...instructor("0007"), first_name: "New" }],
    changed: [{ instructor_id: "001", name: "Ada Example", current_name: "Ada Example", changes: [
      { field: "primary_color_id", old: "1", new: "2" }, { field: "can_teach_babies", old: 0, new: 1 }] }],
    missing_from_csv: [{ instructor_id: "1", name: "Bo Example" }],
  };
  replies["POST /api/instructors/import/apply"] = { ok: true, created: 0, updated: 1, history_id: 4 };
  open("instructors");
  await screen.findByRole("button", { name: /Ada Example 001/ });
  upload("Import profiles…");
  const heading = await screen.findByRole("heading", { name: "Review profile import" });
  await waitFor(() => expect(document.activeElement).toBe(heading));
  expect(screen.getByRole("row", { name: /Primary color Blue Gold/ })).toBeDefined();
  fireEvent.click(screen.getByLabelText("Add New Example, 0007"));
  fireEvent.click(screen.getByLabelText("Use the file value for Ada Example, Teaches babies"));
  replies["GET /api/instructors/import/last"] = { ok: true, last_import: {
    id: 4, imported_at: "2026-12-02T10:00:00+00:00", summary: "1 updated", imported_by: null } };
  press("Save 1 profile");
  fireEvent.click(await screen.findByRole("button", { name: "Undo last import…" }));
  expect(writes("POST /api/instructors/import/apply")).toEqual([{
    csv: "checked text", version: digest("b"), accepted_ids: [{ instructor_id: "001", fields: ["primary_color_id"] }] }]);
  expect(dialog().getByText(/including any edits made since/)).toBeDefined();
  replies["POST /api/instructors/import/undo"] = { ok: true, restored: 1, removed: 0, summary: "1 updated" };
  fireEvent.click(dialog().getByRole("button", { name: "Undo import" }));
  await waitFor(() => expect(writes("POST /api/instructors/import/undo")).toEqual([{ history_id: 4 }]));
});

test("a failed read keeps the last valid records", async () => {
  open("instructors");
  await screen.findByRole("button", { name: /Ada Example 001/ });
  replies["GET /api/instructors"] = { ok: true, instructors: [{ ...instructor("001"), instructor_id: 1 }] };
  press("Import");
  history.back();
  expect((await screen.findByRole("alert")).textContent).toMatch(/Could not load instructor profiles.*last loaded values are shown/);
  expect(screen.getByRole("button", { name: /Ada Example 001/ })).toBeDefined();
});

test("the selected instructor file saves touched fields by row and version", async () => {
  const row = {
    source_row_number: 3, instructor_id: "", name: "Ada Example", position: "Coach", primary_color_id: "3", secondary_color_id: null,
    primary_style_id: null, secondary_style_id: null, can_teach_babies: null, can_teach_adults: false, can_teach_adapted: null,
    missing_fields: ["secondary_color_id"],
  };
  const file = {
    ok: true, source_file_name: "staff.csv", source_version: digest("c"), instructors: [row],
    colors: [{ id: "1", name: "Blue" }, { id: "3", name: "Old", retired: true }], styles: [],
  };
  replies["POST /api/instructor_style_color_editor/load"] = file;
  replies["POST /api/instructor_style_color_editor/save"] = { ...file, source_version: digest("d"), instructors: [{ ...row, can_teach_babies: false }] };
  const saved = replies["POST /api/instructor_style_color_editor/save"];
  open("instructor-file");
  fireEvent.click(await screen.findByRole("button", { name: /Ada Example Row 3/ }));
  expect(within(screen.getByLabelText("Primary color")).getByRole("option", { name: "Old (retired)" })).toBeDefined();
  fireEvent.click(within(screen.getByRole("group", { name: "Babies" })).getByLabelText("No"));
  replies["POST /api/instructor_style_color_editor/save"] = () => json({ ok: false, error: "private detail" }, 400);
  press("Save to file");
  expect((await screen.findByRole("alert")).textContent).toMatch(/Nothing was saved. The file may have changed.*Reload saved data/);
  replies["POST /api/instructor_style_color_editor/save"] = saved;
  press("Save to file");
  await waitFor(() => expect(writes("POST /api/instructor_style_color_editor/save").slice(1)).toEqual([
    { source_version: digest("c"), updates: [{ source_row_number: 3, can_teach_babies: false }] }]));
  await waitFor(() => expect(unsaved()).toBe(false));
});

test("swimmer details reject bad values here and stay open while matching blocks a save", async () => {
  const swimmer = {
    swimmer_id: "0101", first_name: "Cy", last_name: "Sample", dob: "", age: "7", swimmer_type_id: "", has_special_needs: "",
    special_needs_details: "Line one\r\nLine two",
  };
  replies["GET /api/swimmers/current"] = { ok: true, version: digest("e"), swimmers: [swimmer], types: [{ id: "2", name: "Brave" }] };
  replies["POST /api/swimmers/current"] = stale;
  open("swimmers");
  fireEvent.click(await screen.findByRole("button", { name: /Cy Sample 0101/ }));
  type("Age in years", "101");
  expect(screen.getByText("Enter an age from 0 to 100.")).toBeDefined();
  press("Save swimmer details");
  expect(writes("POST /api/swimmers/current")).toEqual([]);
  type("Age in years", "8");
  press("Save swimmer details");
  expect((await screen.findByRole("alert")).textContent).toMatch(/Matching is running/);
  // Untouched text is not sent, so its line endings stay as they are in the file.
  expect(writes("POST /api/swimmers/current")).toEqual([{ swimmer_id: "0101", version: digest("e"), changes: { age: "8" } }]);
});

const assessment = {
  assessment_id: 9, swimmer_id: "0101", swimmer_type_id: "2", type_name: "Brave", assessment_date: "2026-01-02",
  updated_at: "2026-01-03T00:00:00+00:00", origin: "manual", active: 1,
};
const assessments = {
  types: [{ id: "2", name: "Brave" }, { id: "3", name: "Steady" }], swimmers: 2, assessed: 1,
  assessments: [{ ...assessment, name: "Cy Sample", current: true }],
};

test("assessments restore against the version seen and delete only on the exact ID", async () => {
  replies["GET /api/assessments"] = assessments;
  replies["GET /api/assessments/0101"] = { swimmer_id: "0101", versions: [
    assessment, { ...assessment, assessment_id: 5, type_name: "Steady", swimmer_type_id: "3", active: 0 }] };
  replies["POST /api/assessments/0101/restore"] = assessments;
  replies["DELETE /api/assessments/0101"] = { ...assessments, assessed: 0, assessments: [] };
  open("assessments");
  fireEvent.click(await screen.findByRole("button", { name: /Cy Sample 0101/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Use Steady, 2026-01-02" }));
  await waitFor(() => expect(writes("POST /api/assessments/0101/restore")).toEqual([{ assessment_id: 5, expected_assessment_id: 9 }]));
  press("Delete with history…");
  fireEvent.change(dialog().getByLabelText("Student ID"), { target: { value: "101" } });
  fireEvent.click(dialog().getByRole("button", { name: "Delete permanently" }));
  expect(writes("DELETE /api/assessments/0101")).toEqual([]);
  fireEvent.change(dialog().getByLabelText("Student ID"), { target: { value: "0101" } });
  fireEvent.click(dialog().getByRole("button", { name: "Delete permanently" }));
  await screen.findByText("No saved assessments.");
  expect(writes("DELETE /api/assessments/0101")).toEqual([{ confirm: "0101" }]);
});

test("assessment import previews each choice and saves the reviewed version", async () => {
  const outcome = {
    line: 2, status: "conflict", swimmer_id: "0101", message: "Different types.", incoming: "Steady", incoming_date: "", saved: "Brave", saved_date: "",
  };
  replies["GET /api/assessments"] = assessments;
  replies["POST /api/assessments/import"] = (body: unknown) => {
    const { decisions, apply } = body as Record<string, string>;
    const chosen = decisions !== "{}";
    return json({ version: digest("f"), applied: apply === "1", saving: Number(chosen), outcomes: [{ ...outcome, status: chosen ? "use_file" : "conflict" }] });
  };
  open("assessments");
  await screen.findByRole("button", { name: /Cy Sample 0101/ });
  upload("Import assessments…");
  fireEvent.click(await screen.findByRole("button", { name: "Use the file value for line 2" }));
  fireEvent.click(await screen.findByRole("button", { name: "Save 1 assessment" }));
  await screen.findByRole("heading", { level: 1, name: "Assessments" });
  const [first, second, third] = writes("POST /api/assessments/import") as Record<string, unknown>[];
  expect(first).toMatchObject({ decisions: "{}" });
  expect(second).toMatchObject({ decisions: '{"2":{"use":"file"}}' });
  expect(third).toMatchObject({ decisions: '{"2":{"use":"file"}}', apply: "1", version: digest("f") });
});

test("history import replaces a verified value only after its own confirmation", async () => {
  const row = { swimmer_id: "0101", instructor_id: "001", session: "Fall 2026", kind: "count", stored: "4 reported lessons", incoming: "6 reported lessons" };
  replies["GET /api/sessions"] = { ok: true, sessions: [] };
  replies["POST /api/history/preview"] = { ok: true, notices: [], csv: "", outcomes: [
    { ...row, id: "aa", status: "conflict", verified: "2026-11-01T00:00:00", origin: "staff" },
    { ...row, id: "bb", swimmer_id: "101", status: "conflict", verified: "", origin: "history_csv" }] };
  open("history");
  await screen.findByText("No saved teaching history.");
  upload("Import history…");
  fireEvent.click(await screen.findByRole("button", { name: "Use 1 file value not verified by staff" }));
  await waitFor(() => expect(writes("POST /api/history/preview")).toHaveLength(2));
  expect(writes("POST /api/history/preview")[1]).toMatchObject({ decisions: '{"bb":"incoming"}' });
  await waitFor(() => expect(screen.getByRole("button", { name: "Cancel import" })).toBeDefined());
  press("Use the file value for swimmer 0101, instructor 001, Fall 2026");
  fireEvent.click(dialog().getByRole("button", { name: "Use file value" }));
  await waitFor(() => expect(writes("POST /api/history/preview")[2]).toMatchObject({ decisions: '{"bb":"incoming","aa":"confirm_verified"}' }));
});

test("terms rename and delete against the listed version", async () => {
  const term = { id: 3, label: "Fall 2026", imported_at: "2026-12-01T00:00:00", pairing_count: 2, sources: ["history_csv"], version: digest("1") };
  replies["GET /api/sessions"] = { ok: true, sessions: [term, { ...term, id: 2, label: "Spring 2026" }] };
  replies["PATCH /api/sessions/3"] = { ok: true };
  replies["DELETE /api/sessions/3"] = { ok: true };
  open("history");
  fireEvent.click(await screen.findByRole("button", { name: /Fall 2026/ }));
  type("Term name", "spring 2026");
  expect(screen.getByRole("button", { name: "Rename term" }).getAttribute("aria-disabled")).toBe("true");
  type("Term name", " Autumn 2026 ");
  press("Rename term");
  await waitFor(() => expect(writes("PATCH /api/sessions/3")).toEqual([{ label: "Autumn 2026", version: digest("1") }]));
  await waitFor(() => expect((screen.getByLabelText("Term name") as HTMLInputElement).value).toBe("Fall 2026"));
  press("Delete term…");
  fireEvent.click(dialog().getByRole("button", { name: "Delete term" }));
  await waitFor(() => expect(sent.find(({ key }) => key === "DELETE /api/sessions/3")?.url.searchParams.get("version")).toBe(digest("1")));
});

test("rankings move around a retired item, keep focus and submit every type", async () => {
  const items = [["1", "Blue"], ["2", "Old"], ["3", "Gold"]].map(([id, name], index) => ({
    client_key: `existing-${id}`, id, name, rank: index + 1, ...(name === "Old" && { retired: true }) }));
  replies["POST /api/rankings_editor/load"] = {
    ok: true, purpose: "swimmer_type_color_rankings", version: digest("2"), kind: "color", item_singular: "color", item_plural: "colors",
    rankings_path: "r.csv", lookup_path: "l.csv", swimmer_types: [{ id: "01", name: "Shy", items }, { id: "1", name: "Bold", items }],
  };
  replies["POST /api/rankings_editor/save"] = { ok: true };
  open("rankings");
  fireEvent.click(await screen.findByRole("button", { name: "Move Blue down" }));
  expect(screen.getAllByRole("listitem").map(({ textContent }) => textContent).filter((text) => /^\d(Blue|Old|Gold)/.test(text ?? "")))
    .toEqual(["1GoldUpDown", "2OldRetired, rank kept", "3BlueUpDown"]);
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Move Blue down" }));
  type("New color name", "gold");
  expect(screen.getByText("Another item uses this name.")).toBeDefined();
  type("New color name", "");
  press("Save color rankings");
  await waitFor(() => expect(writes("POST /api/rankings_editor/save")).toEqual([{
    purpose: "swimmer_type_color_rankings", version: digest("2"),
    items: items.map(({ id, client_key, name }) => ({ id, client_key, name })),
    swimmer_types: [
      { id: "1", item_keys: ["existing-1", "existing-2", "existing-3"] },
      { id: "01", item_keys: ["existing-3", "existing-2", "existing-1"] },
    ],
  }]));
});

test("reference tables retire instead of deleting saved colors and reject repeated names", async () => {
  replies["POST /api/reference_table/save"] = stale;
  open("references");
  fireEvent.click(await screen.findByRole("button", { name: /Blue 1/ }));
  expect(screen.queryByRole("button", { name: "Remove color" })).toBeNull();
  press("Retire color");
  press("Add color");
  type("Color name", "GOLD");
  expect(screen.getByRole("button", { name: "Save colors" }).getAttribute("aria-disabled")).toBe("true");
  type("Color name", "Green");
  press("Save colors");
  expect((await screen.findByRole("alert")).textContent).toMatch(/Nothing was saved/);
  const [body] = writes("POST /api/reference_table/save") as { version: string; items: object[] }[];
  expect(body?.version).toBe(digest("a"));
  expect(body?.items).toMatchObject([
    { fields: { color_name: "Green" } }, { id: "1", retired: true }, { id: "2" }, { id: "3", retired: true }]);
  expect(body?.items[0]).not.toHaveProperty("id");
  fireEvent.change(screen.getByLabelText("Table"), { target: { value: "instructor_styles" } });
  expect(dialog().getByText("Your edits here have not been saved.")).toBeDefined();
});

test("a table loaded earlier is read again when it is shown", async () => {
  open("references");
  await screen.findByRole("button", { name: /Blue/ });
  type("Table", "instructor_styles");
  await screen.findByRole("button", { name: /Calm/ });
  replies["POST /api/reference_table/load personality_colors"] = () => json({ ok: false, error: "private path" }, 500);
  type("Table", "personality_colors");
  expect((await screen.findByRole("alert")).textContent).toMatch(/Could not load colors.*last loaded values are shown/);
  expect(document.body.textContent).not.toContain("private path");
  replies["POST /api/reference_table/load personality_colors"] = table("personality_colors", "color_name", ["Teal"]);
  press("Try again");
  await screen.findByRole("button", { name: /Teal/ });
  expect(sent.filter(({ key }) => key === "POST /api/reference_table/load")).toHaveLength(4);
});

test("settings choose a reference file through the desktop dialog", async () => {
  const path = "C:\\synthetic\\colors.csv";
  const settings = {
    source_readiness: { status: "blocked", can_generate: false, error_kind: "missing_source" }, use_db_instructors: false,
    deselected_session_ids: [], default_files: { personality_colors: "data/colors.csv" },
    last_selected_files: { personality_colors: "data/colors.csv", swimmer_types: "" },
  };
  const pool = { ok: true, status: "no_pool", mode: "csv", selected_ids: [], complete_ids: [], missing_ids: [], incomplete_ids: [], duplicate_ids: [], missing_fields: {}, conflict_fields: {} };
  replies["GET /api/settings"] = settings;
  replies["GET /api/instructors/pool-readiness"] = pool;
  replies["POST /api/pick_file"] = () => {
    replies["GET /api/settings"] = { ...settings, last_selected_files: { personality_colors: path } };
    return json({ ok: true });
  };
  const workflow = createWorkflow();
  open("settings", workflow);
  fireEvent.click(await screen.findByRole("button", { name: "Choose colors file" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/dialog is unavailable/);
  const openInputFile = vi.fn().mockResolvedValueOnce({ cancelled: true }).mockResolvedValueOnce({ cancelled: false, path });
  window.AquaDesktop = { dialogs: { openInputFile } };
  press("Choose colors file");
  await waitFor(() => expect(openInputFile).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.getByRole("button", { name: "Choose colors file" }).getAttribute("aria-disabled")).toBeNull());
  expect(writes("POST /api/pick_file")).toEqual([]);
  // Only a changed file ends the confirmation for a pending match.
  workflow.confirmPool("confirmed");
  expect(workflow.choices.getState()).toMatchObject({ epoch: 0, pool: "confirmed" });
  press("Choose colors file");
  await screen.findByRole("button", { name: "Use the default colors file" });
  expect(writes("POST /api/pick_file")).toEqual([{ purpose: "personality_colors", selected_path: path }]);
  expect(workflow.choices.getState()).toMatchObject({ epoch: 1, pool: undefined });
  type("Name", "Synthetic Operator");
  press("Save name");
  expect(readOperator()).toBe("Synthetic Operator");
  expect(localStorage.getItem("aqua_operator_name")).toBeNull();
});

const recorded = {
  type: "individual", instructor_id: "001", instructor_name: "Ada Example", class_id: "0201", swimmer_id: "0101", swimmer_name: "Cy Sample",
  match_type: "compatibility", compatibility_score: 0, review_label: "Priority review", reason: "Recorded reason.",
};
const part = { score: 12.5, detail: { primary_color: { label: "Blue", rank: 4, of: 4, weighted: 1 } } };

test("explanations show the recorded score, blocked comparisons and a replaced run", async () => {
  replies["GET /xai/api/matches"] = { ok: true, run: job, summary: { assigned_bookings: 1 }, matches: [recorded], unassigned: [{ swimmer_id: 7 }] };
  replies["GET /xai/api/match/0"] = { ok: true, run: job, match: recorded, breakdown: part, legacy_scoring: true };
  replies["GET /xai/api/match/0/alternatives"] = {
    ok: true, run: job, current: { ...part, instructor_id: "001", instructor_name: "Ada Example" },
    alternatives: [{ ...part, instructor_id: "1", instructor_name: "Bo Example", eligible: false, blocked_by: ["adapted"] }] };
  open("explanations");
  const row = await screen.findByRole("button", { name: /Cy Sample 0101.*0\.0% Priority review/ });
  fireEvent.click(row);
  const panel = within(screen.getByRole("complementary"));
  expect(panel.getByText("0.0%")).toBeDefined();
  expect(await panel.findByText(/used earlier scoring rules/)).toBeDefined();
  expect(await panel.findByRole("row", { name: /Bo Example 1 12\.5% No\. adapted/ })).toBeDefined();
  expect(sent.find(({ key }) => key === "GET /xai/api/match/0")?.url.searchParams.get("run")).toBe(job);
  fireEvent.click(panel.getByRole("button", { name: "Close details" }));

  replies["GET /xai/api/match/0"] = stale;
  press("Import");
  history.back();
  fireEvent.click(await screen.findByRole("button", { name: /Cy Sample 0101/ }));
  expect(await screen.findByText(/A newer run replaced|used earlier scoring rules/)).toBeDefined();
});

test("a run replaced while its list is open cannot explain another booking", async () => {
  replies["GET /xai/api/matches"] = { ok: true, run: job, summary: {}, matches: [recorded], unassigned: [] };
  replies["GET /xai/api/match/0"] = stale;
  replies["GET /xai/api/match/0/alternatives"] = stale;
  open("explanations");
  fireEvent.click(await screen.findByRole("button", { name: /Cy Sample 0101/ }));
  await screen.findByText("A newer run replaced these results.");
  press("Show the latest run");
  await waitFor(() => expect(sent.filter(({ key }) => key === "GET /xai/api/matches")).toHaveLength(2));
  expect(screen.queryByRole("complementary")).toBeNull();
});

test("prior results keep a recovered week read-only beside the latest single slot", async () => {
  replies["GET /api/latest_generation_result"] = {
    ok: true, has_result: true, run: job, matches: [{ ...recorded, swimmer_id: 101 }], unassigned: [{ swimmer_id: 7, reason: "No qualified instructor." }],
    result_files: { filled_classes_export: `/jobs/${job}/classes_filled.csv` },
  };
  replies["GET /api/weekly"] = {
    id: job, phase: "finished", monday: "2026-12-07", pool: ["001"], saved: true, warnings: [], history: false, history_source: "none",
    selected_session_ids: [], shared: false, choice: "keep",
    slots: [{ date: "2026-12-07", start: "09:00", classes: 1, enrolled: 1, available: 1, bookings: 1, assigned_groups: 1, messages: [], status: "complete", exported: true }],
  };
  open("results");
  expect((await screen.findByRole("link", { name: "Download summary CSV" })).getAttribute("href")).toBe(`/api/weekly/${job}/summary.csv`);
  expect(screen.queryByRole("button", { name: "Open Review" })).toBeNull();
  expect(screen.getAllByRole("link", { name: "Download assignments CSV" }).map((link) => link.getAttribute("href"))).toEqual([
    `/api/weekly/${job}/assignments.csv`, `/jobs/${job}/classes_filled.csv`]);
  expect(await screen.findByText("No qualified instructor.")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: /2026-12-07 09:00/ }));
  expect(screen.getByRole("complementary").textContent).toMatch(/1 of 1 booking assigned/);
  expect(sent.every(({ key }) => key.startsWith("GET "))).toBe(true);
});

test("an unavailable breakdown keeps only the selected booking's recorded explanation", async () => {
  const next = { ...recorded, swimmer_id: "0102", swimmer_name: "Dee Example", class_id: "0202",
    reason: "Second recorded reason.", compatibility_score: 71 };
  replies["GET /xai/api/matches"] = { ok: true, run: job, summary: {}, matches: [recorded, next], unassigned: [] };
  replies["GET /xai/api/match/0"] = { ok: true, run: job, match: recorded, breakdown: part, legacy_scoring: true };
  replies["GET /xai/api/match/0/alternatives"] = {
    ok: true, run: job, current: { ...part, instructor_id: "001", instructor_name: "Ada Example" }, alternatives: [] };
  replies["GET /xai/api/match/1"] = () => json({ ok: false, error: "private path" }, 500);
  replies["GET /xai/api/match/1/alternatives"] = () => json({ ok: false, error: "private path" }, 500);
  open("explanations");
  fireEvent.click(await screen.findByRole("button", { name: /Cy Sample 0101/ }));
  await screen.findByText(/used earlier scoring rules/);
  press("Next");
  const panel = within(await screen.findByRole("complementary", { name: "Dee Example" }));
  await panel.findByText(/could not load the score breakdown/i);
  expect(panel.getByText("71.0%")).toBeDefined();
  expect(panel.getByText("Second recorded reason.")).toBeDefined();
  expect(panel.queryByText("Recorded reason.")).toBeNull();
  expect(panel.queryByText(/used earlier scoring rules/)).toBeNull();
  expect(document.body.textContent).not.toContain("private path");
});
