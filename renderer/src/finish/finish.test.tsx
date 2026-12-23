import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Action, Proposal, ReportPreview } from "../api/generated";
import { booking, button, example, issue, main, open, panel, person, press, serve, setUp, shows, slot, start as mount, tearDown, token, WEEK, type Slot } from "../review/fixtures";
import { EditableReviewStep } from "../review/ReviewChanges";
import { FinalizeStep, ToFinalize } from "./FinalizeStep";

type Matched = Extract<Slot, { exported: true }>;

beforeEach(() => {
  setUp();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:report"), revokeObjectURL: vi.fn() }));
});
afterEach(tearDown);

const dialog = () => screen.getByRole("dialog");
const gone = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
const off = (element: HTMLElement) => element.getAttribute("aria-disabled") === "true";
const box = (name: string | RegExp) => within(main()).getByRole<HTMLInputElement>("checkbox", { name });
const pick = (label: string, value: string, scope: HTMLElement = main()) => fireEvent.change(within(scope).getByLabelText(label), { target: { value } });
const start = (server: ReturnType<typeof serve>, expected: RegExp = /Finalize & export/) =>
  mount(server, <EditableReviewStep actions={{ page: () => <ToFinalize /> }} />, expected, <FinalizeStep />);

/** Five slots. 1, 3 and 5 are ready, 2 is short of staff and 4 has a continuity dispute. */
function five() {
  const single = (index: number, change = {}) => slot(index, { [`020${index}`]: booking([[`01${index}`, 80]], change) }, { [`020${index}`]: [`01${index}`] });
  const slots = [
    single(0), single(1, open("capacity_shortage", 1, [], "All eligible instructors are occupied.")), single(2, { issues: [issue("fit/012", "suggested", "012 · Insufficient information.")] }),
    single(3, { issues: [issue("continuity", "required", "Continuity dispute. Check competing relationships.")] }), single(4),
  ];
  const evidence = example().evidence;
  evidence.slots = slots.map(({ index }) => ({ index, bookings: { [`020${index}`]: [person(`01${index}`, `Swimmer Five${index}`)] } }));
  return { slots, evidence };
}

/** The service's part of finalizing. Its own rules decide, never the page. */
function finalizing(server: ReturnType<typeof serve>) {
  const proposed: Action[] = [];
  const confirmed: { token: string; apply: boolean }[] = [];
  let plan: Proposal | undefined;
  server.handlers[`${WEEK}/review`] = (_, sent) => {
    const body = sent as Action;
    proposed.push(body);
    if (body.version !== server.report().version) return Response.json({ error: "Results changed. Refresh the review." }, { status: 409 });
    plan = { token: token(900 + proposed.length), action: body.action, selected: 0, eligible: 0, excluded: [], fields: [], slots: [] };
    for (const [key, bookings] of Object.entries(body.scope)) {
      const next = structuredClone(server.report().slots[Number(key)]) as Matched;
      plan.selected += bookings.length;
      const pending = bookings.filter((id) => next.results[id]!.issues.some(({ level, acknowledged }) => level === "required" && !acknowledged));
      if (body.action === "finalize" && pending.length) {
        plan.excluded.push({ slot: next.index, bookings: pending, reason: "Acknowledge required concerns" });
        continue;
      }
      if (body.action === "finalize") Object.assign(next, { finalized: true, review_state: "Finalized" });
      plan.eligible += bookings.length;
      plan.slots.push({ index: next.index, affected: bookings, requirements: [], proposed: next, alternative: null });
    }
    return plan;
  };
  server.handlers[`${WEEK}/confirm`] = (_, sent) => {
    const body = sent as { token: string; apply: boolean };
    confirmed.push(body);
    if (!plan || plan.token !== body.token) return Response.json({ error: "Preview expired. Review the latest results." }, { status: 409 });
    const { slots, action } = plan;
    plan = undefined;
    if (!body.apply || action === "export") return server.report();
    return server.set({ slots: server.report().slots.map((item) => slots.find(({ index }) => index === item.index)?.proposed ?? item) });
  };
  return { proposed, confirmed };
}

/** Rows as the service projects them, with the request that asked for them. */
function reporting(server: ReturnType<typeof serve>) {
  const asked: Record<string, string>[] = [];
  const reply = (): ReportPreview => ({
    version: server.report().version, slots: [0], fields: ["date"], outcome: "draft",
    counts: { bookings: 2, assigned: 1, unassigned: 1, held: 0, unmatched: 0, draft: 2 },
    rows: [["0201", "Ana"], ["0202", ""]].map(([class_id, instructor_name]) => ({ section: "2026-01-05 Monday 16:00", values: {
      date: "2026-01-05", weekday: "Monday", start: "16:00", review_state: "Draft · Incomplete", status: instructor_name ? "Assigned" : "Unassigned",
      booking_type: "Private", swimmer_1_name: `Child ${class_id}`, swimmer_1_age: "8", swimmer_1_id: "001", class_id: class_id!, instructor_name: instructor_name!, instructor_id: instructor_name ? "007" : "",
      swimmer_2_name: "", swimmer_2_id: "", swimmer_2_age: "", lock_origin: "", additional_swimmer_ids: "", reason: "Nobody free", next_step: "Review the pool.",
    } })),
  });
  for (const kind of ["assignment", "analysis", "unassigned"]) {
    server.handlers[`${WEEK}/report-preview/${kind}`] = (query) => {
      asked.push({ kind, ...Object.fromEntries(query) });
      return query.get("version") === server.report().version ? reply() : Response.json({ error: "Review changed. Refresh the selection." }, { status: 409 });
    };
    for (const [extension, type, text] of [["pdf", "application/pdf", "%PDF-1.4"], ["csv", "text/csv", "date,start\r\n"]] as const) {
      server.handlers[`${WEEK}/reports/${kind}.${extension}`] = (query) => {
        asked.push({ kind, extension, ...Object.fromEntries(query) });
        return new Response(text, { headers: { "Content-Type": type, "Content-Disposition": `attachment; filename="x.${extension}"` } });
      };
    }
  }
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(this: HTMLAnchorElement) { saved.push(this.download); });
  return { asked, saved };
}

test("three of five slots are ready, and only those are finalized", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const calls = finalizing(server);
  expect([0, 1, 2, 3, 4].map((index) => box(new RegExp(`^Slot ${index + 1},`)).checked)).toEqual([true, false, true, false, true]);
  // Grouped by what has to be done. A missing assessment is optional.
  const work = (name: RegExp) => within(within(main()).getByRole("region", { name })).getAllByRole("button").map(({ textContent }) => textContent);
  expect(work(/^Acknowledge/)).toEqual([expect.stringMatching(/Swimmer Five1Slot 2/), expect.stringMatching(/Swimmer Five3Slot 4Continuity dispute/)]);
  expect(work(/^Optional/)).toEqual([expect.stringMatching(/Swimmer Five2Slot 3/)]);
  // Asking for all five is allowed. The service says which two stay.
  fireEvent.click(box(/^Slot 2,/));
  fireEvent.click(box(/^Slot 4,/));
  press("Finalize slots 1, 2, 3, 4 and 5…");
  await screen.findByRole("dialog", { name: "Preview finalizing" });
  expect(calls.proposed).toEqual([{ action: "finalize", version: token(1), scope: { 0: ["0200"], 1: ["0201"], 2: ["0202"], 3: ["0203"], 4: ["0204"] } }]);
  expect(within(dialog()).getByRole("region", { name: "2 slots not finalized" }).textContent).toMatch(/Has a warning to acknowledge first.*Swimmer Five1.*Swimmer Five3/);
  expect(server.report().version).toBe(token(1));
  press("Finalize slots 1, 3 and 5", dialog());
  await gone();
  expect(calls.confirmed).toEqual([{ token: token(901), apply: true }]);
  expect(server.report().slots.map((item) => (item as Matched).finalized)).toEqual([true, false, true, false, true]);
  // Finalized slots cannot be chosen again.
  expect(within(main()).getAllByRole("checkbox").map((item) => item.getAttribute("aria-label")?.slice(0, 6))).toEqual(["Slot 2", "Slot 4"]);
  expect(off(button(/^Finalize slots…/))).toBe(true);
});

test("cancelling a preview releases it and finalizes nothing", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const calls = finalizing(server);
  press("Finalize slots 1, 3 and 5…");
  await screen.findByRole("dialog");
  press("Cancel", dialog());
  await gone();
  await waitFor(() => expect(calls.confirmed).toEqual([{ token: token(901), apply: false }]));
  expect(server.report().version).toBe(token(1));
});

test("results that change while the preview is open are not finalized", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const calls = finalizing(server);
  press("Finalize slots 1, 3 and 5…");
  await screen.findByRole("dialog");
  server.set({ phase: "paused" }, false);
  act(() => { server.workflow.client.setQueryData(["matching", server.workflow.choices.getState().scope, "workspace"], server.report()); });
  press("Finalize slots 1, 3 and 5", dialog());
  await gone();
  await shows("Finish or leave the remaining slots first.");
  expect(calls.confirmed).toEqual([]);
  expect(off(button(/^Finalize slots 1/))).toBe(true);
});

test("a refused or lost confirmation is read back and never repeated", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const calls = finalizing(server);
  const confirm = server.handlers[`${WEEK}/confirm`]!;
  server.handlers[`${WEEK}/confirm`] = () => Response.json({ error: "Inputs changed. Preview the import again." }, { status: 409 });
  press("Finalize slots 1, 3 and 5…");
  await screen.findByRole("dialog");
  press("Finalize slots 1, 3 and 5", dialog());
  await gone();
  await shows("Inputs changed. Preview the import again. Nothing changed.");
  server.handlers[`${WEEK}/confirm`] = (...args) => { confirm(...args); throw new Error("connection lost"); };
  press("Finalize slots 1, 3 and 5…");
  await screen.findByRole("dialog");
  press("Finalize slots 1, 3 and 5", dialog());
  await gone();
  await shows("the reply was lost");
  expect(calls.confirmed).toHaveLength(1);
  expect(main().textContent).toMatch(/Finalized/);
});

test("open work leads to its booking in Review and back", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  press("Reports");
  press("Finalize");
  press(/Swimmer Five3.*Continuity dispute/);
  await waitFor(() => expect(within(panel()).getByRole("heading", { level: 2 }).textContent).toBe("Swimmer Five3"));
  expect(location.hash).toBe("#review");
  expect(server.workflow.choices.getState().target).toBeUndefined();
  press("Back to Finalize & export", panel());
  expect(location.hash).toBe("#finalize");
  // A filter that hides the next booking gives way to it.
  press(/Swimmer Five1/);
  await waitFor(() => expect(within(panel()).getByRole("heading", { level: 2 }).textContent).toBe("Swimmer Five1"));
});

test("results from the last session can be downloaded but not finalized", async () => {
  const server = await start(serve(five(), { readonly: true }), /last session/);
  const { asked } = reporting(server);
  expect(within(main()).queryByRole("checkbox")).toBeNull();
  expect(within(main()).queryByRole("button", { name: /^Finalize slot/ })).toBeNull();
  press("View reports");
  await shows("Child 0201");
  expect(asked[0]).toMatchObject({ kind: "assignment", version: token(1), slots: "all" });
});

test("reports show the service's own rows, and the file uses the same request", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const { asked, saved } = reporting(server);
  press("Reports");
  await shows("2 bookings, 1 assigned, 1 unassigned");
  expect(within(main()).getByRole("region", { name: "Report preview" }).textContent).toMatch(/Draft.*Child 0201.*Child 0202/);
  press("Download PDF for management");
  await waitFor(() => expect(saved).toEqual(["management-assignment-draft.pdf"]));
  const { extension, ...request } = asked[1]!;
  expect(extension).toBe("pdf");
  expect(request).toEqual(asked[0]);
  // An individual copy has one kind and names the person by position, never by ID.
  pick("Report", "analysis");
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ kind: "analysis", layout: "time" }));
  pick("For", "0");
  expect(within(main()).queryByLabelText("Report")).toBeNull();
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ kind: "assignment", audience: "individual", instructor: "0" }));
  expect(JSON.stringify(asked)).not.toContain("007");
  pick("Format", "csv");
  await waitFor(() => expect(off(button("Download CSV for Ana"))).toBe(false));
  press("Download CSV for Ana");
  await waitFor(() => expect(saved.at(-1)).toBe("individual-assignment-draft.csv"));
  // Nothing was finalized or changed by downloading.
  expect(server.report().version).toBe(token(1));
});

test("days, slots and finalized-only narrow the request, and an empty choice asks for nothing", async () => {
  const data = five();
  Object.assign(data.slots[0]!, { finalized: true });
  Object.assign(data.slots[4]!, { weekday: "Tuesday", weekdays: ["Tuesday"] });
  const server = await start(serve(data), /Swimmer Five1/);
  const { asked } = reporting(server);
  press("Reports");
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ finalized: "true", slots: "all" }));
  pick("Include", "slots");
  await shows("Select a slot.");
  const before = asked.length;
  expect(off(button(/^Download/))).toBe(true);
  fireEvent.click(box(/^Tuesday/));
  await shows("None of these slots is finalized.");
  expect(asked).toHaveLength(before);
  fireEvent.click(box("Finalized slots only"));
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ finalized: "false", slots: "4" }));
  fireEvent.click(box(/^Monday/));
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ slots: "0,1,2,3,4" }));
});

test("an instructor's copy says which bookings it leaves out", async () => {
  const data = five();
  Object.assign(data.slots[0]!, { stale: true, invalid: { "0200": "Adult qualification required." } });
  const server = await start(serve(data), /Swimmer Five1/);
  reporting(server);
  expect(main().textContent).toContain("Slot 1 is outdated. Match again before finalizing.");
  press("Reports");
  pick("For", "0");
  await shows("1 booking left out. Ana is no longer eligible for Swimmer Five0.");
});

test("a failed report keeps the choices and is read again on request", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const { asked } = reporting(server);
  const good = server.handlers[`${WEEK}/report-preview/analysis`]!;
  server.handlers[`${WEEK}/report-preview/analysis`] = () => Response.json({ error: "Inputs changed. Preview the import again." }, { status: 409 });
  press("Reports");
  pick("Report", "analysis");
  await shows("Inputs changed. Preview the import again.");
  expect(off(button(/^Download/))).toBe(true);
  server.handlers[`${WEEK}/report-preview/analysis`] = good;
  press("Load report again");
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ kind: "analysis" }));
  await shows("Child 0201");
});

/** 24 bookings in three slots. Three need a review and one has no instructor. */
function twentyFour() {
  const slots = [0, 1, 2].map((index) => {
    const ids = Array.from({ length: 8 }, (_, n) => `0${index}${n}0`);
    return slot(index, Object.fromEntries(ids.map((id, n) => [id, booking([[`s${id}`, 80]],
      index === 0 && n < 3 ? { issues: [issue("continuity", "required", "Continuity dispute.")] }
        : index === 0 && n === 3 ? open("capacity_shortage", 1, [], "All eligible instructors are occupied.") : {})])),
    Object.fromEntries(ids.map((id) => [id, [`s${id}`]])));
  });
  return { slots };
}

test("accepting 24 bookings confirms 20, and selected, listed and filtered stay apart", async () => {
  const server = await start(serve(twentyFour()));
  const proposed: Action[] = [];
  server.handlers[`${WEEK}/review`] = (_, sent) => {
    const body = sent as Action;
    proposed.push(body);
    const excluded: Proposal["excluded"] = [];
    const slots = Object.entries(body.scope).map(([key, ids]) => {
      const next = structuredClone(server.report().slots[Number(key)]) as Matched;
      const affected = ids.filter((id) => {
        const item = next.results[id]!;
        const reason = !item.instructor ? "Unassigned" : item.issues.length ? "Review first" : "";
        if (reason) excluded.push({ slot: next.index, bookings: [id], reason });
        else item.lock = "Confirmed";
        return !reason;
      });
      return { index: next.index, affected, requirements: [], proposed: next, alternative: null };
    });
    return { token: token(901), action: body.action, selected: Object.values(body.scope).flat().length, eligible: slots.flatMap(({ affected }) => affected).length, excluded, fields: [], slots };
  };
  act(() => { location.hash = "review"; window.dispatchEvent(new PopStateEvent("popstate")); });
  await shows("All bookings 24");
  press("Bulk actions");
  const options = () => within(within(dialog()).getByLabelText("Bookings")).getAllByRole("option").map(({ textContent }) => textContent);
  expect(options()).toEqual(["Listed now (20)", "All that match the filters (24)", "Days or slots", "All matched bookings (24)"]);
  press("Cancel", dialog());
  await gone();
  fireEvent.click(box("Select Swimmer s0040"));
  press("Act on 1 selected");
  expect(options()[0]).toBe("Selected (1)");
  pick("Bookings", "slots", dialog());
  expect(off(button("Preview change", dialog()))).toBe(true);
  fireEvent.click(within(dialog()).getByRole("checkbox", { name: /^Slot 2,/ }));
  expect(within(dialog()).getByRole("heading", { level: 2 }).textContent).toBe("Act on 8 bookings");
  pick("Bookings", "filtered", dialog());
  pick("Action", "accept", dialog());
  press("Preview change", dialog());
  await screen.findByRole("dialog", { name: "Preview confirmation" });
  expect(Object.values(proposed[0]!.scope).flat()).toHaveLength(24);
  expect(dialog().textContent).toContain("20 of 24 bookings will be locked as confirmed. 3 stay under review. 1 is unassigned. No warning is acknowledged.");
  expect(button("Confirm 20 bookings", dialog())).toBeDefined();
});

test("bookings chosen in Review become the report, and a changed review never widens them", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  finalizing(server);
  const { asked } = reporting(server);
  press(/Swimmer Five1/);
  await waitFor(() => expect(panel()).toBeDefined());
  fireEvent.click(box("Select Swimmer Five1"));
  press("Act on 1 selected");
  pick("Action", "export", dialog());
  press("Preview change", dialog());
  await screen.findByRole("dialog", { name: "Preview report selection" });
  press("Use 1 booking", dialog());
  await waitFor(() => expect(location.hash).toBe("#finalize"));
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ slots: "all", finalized: "false", selection: token(901) }));
  expect(server.report().version).toBe(token(1));
  const count = asked.length;
  server.set({});
  await act(() => server.workflow.refresh());
  await shows("The results changed, so the chosen bookings no longer apply.");
  expect(asked).toHaveLength(count);
  expect(off(button(/^Download/))).toBe(true);
});

test("switching to an instructor while waiting never offers the management file", async () => {
  const server = await start(serve(five()), /Swimmer Five1/);
  const { saved } = reporting(server);
  const pending = Promise.withResolvers<Response>();
  const path = `${WEEK}/reports/assignment.pdf`;
  server.handlers[path] = () => pending.promise;
  press("Reports");
  await shows("Child 0201");
  press("Download PDF for management");
  await waitFor(() => expect(server.calls).toContain(path));
  pick("For", "0");
  await act(async () => pending.resolve(new Response("%PDF-1.4", { headers: {
    "Content-Type": "application/pdf", "Content-Disposition": 'attachment; filename="management.pdf"',
  } })));
  await waitFor(() => expect(off(button("Download PDF for Ana"))).toBe(false));
  expect(saved).toEqual([]);
});
