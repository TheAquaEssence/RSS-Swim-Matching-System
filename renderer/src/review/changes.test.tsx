import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test } from "vitest";
import type { Action, MemberNeeds, Proposal, RequirementChange } from "../api/generated";
import { button, example, issue, main, panel, press, serve, setUp, shows, slot, start as open, tearDown, token, WEEK, type Slot } from "./fixtures";
import { EditableReviewStep } from "./ReviewChanges";

type Matched = Extract<Slot, { exported: true }>;
type Edit = (slot: Matched, bookings: readonly string[]) => void;

beforeEach(setUp);
afterEach(tearDown);

/** The service's part: it previews what `edit` does, then applies exactly that preview when confirmed. */
function service(server: ReturnType<typeof serve>, edit: Edit = () => undefined, extra: Partial<Proposal> = {}, requirements: RequirementChange[] = []) {
  const proposed: Action[] = [];
  const confirmed: { token: string; apply: boolean }[] = [];
  let plan: Proposal | undefined;
  server.handlers[`${WEEK}/review`] = (_, sent) => {
    const body = sent as Action;
    proposed.push(body);
    if (body.version !== server.report().version) return Response.json({ error: "Results changed. Refresh the review." }, { status: 409 });
    // The service chooses what to undo.
    const slots = Object.entries(body.action === "undo" ? { 1: ["0104"] } : body.scope).map(([index, bookings]) => {
      const next = structuredClone(server.report().slots[Number(index)]!);
      edit(next as Matched, bookings);
      return { index: Number(index), affected: bookings, requirements, proposed: next, alternative: null };
    });
    const count = slots.reduce((sum, { affected }) => sum + affected.length, 0);
    plan = { token: token(900 + proposed.length), action: body.action, selected: count, eligible: count, excluded: [], fields: [], slots, ...extra };
    return plan;
  };
  server.handlers[`${WEEK}/confirm`] = (_, sent) => {
    const body = sent as { token: string; apply: boolean };
    confirmed.push(body);
    if (!plan || plan.token !== body.token) return Response.json({ error: "Preview expired. Review the latest results." }, { status: 409 });
    const { slots } = plan;
    plan = undefined;
    if (!body.apply) return server.report();
    return server.set({ can_undo: true, slots: server.report().slots.map((item) => slots.find(({ index }) => index === item.index)?.proposed ?? item) });
  };
  return { proposed, confirmed };
}

const start = (server: ReturnType<typeof serve>) => open(server, <EditableReviewStep />);
const dialog = () => screen.getByRole("dialog");
const appears = (name: string | RegExp) => screen.findByRole("dialog", { name });
const gone = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
const pick = (label: string | RegExp, value: string) => fireEvent.change(within(dialog()).getByLabelText(label), { target: { value } });
const region = (name: string | RegExp) => within(dialog()).getByRole("region", { name });
const off = (element: HTMLElement) => element.getAttribute("aria-disabled") === "true" || (element as HTMLButtonElement).disabled;
const needs = (change: Partial<MemberNeeds>): MemberNeeds => ({ dob: "2018-01-05", age_months: 96, age_source: "dob", needs: [], adapted: "none", ...change });

/** The example with the pair's second swimmer, 005, also booked alone in slot 1. */
function shared() {
  const data = example();
  const first = data.slots[0] as Matched;
  first.membership["0105"] = ["005"];
  data.evidence.slots[0]!.bookings["0105"] = data.evidence.slots[1]!.bookings["0104"]!.slice(1);
  return data;
}

test("a birth date is entered in a native field, reaches every slot of the swimmer, and names both swimmers before anything changes", async () => {
  const requirements: RequirementChange[] = [{
    booking: "0104",
    members: [
      { swimmer_id: "004", before: needs({ needs: ["adapted"], adapted: "required" }), after: needs({ needs: ["adapted"], adapted: "required" }) },
      { swimmer_id: "005", before: needs({ dob: null, age_months: null, age_source: "unknown", needs: ["baby", "adult"] }), after: needs({ dob: "2023-07-05", age_months: 29, needs: ["baby"] }) },
    ],
    warnings: [{ code: "age/005/age_unknown", before: "005 · Age unknown.", after: null }, { code: "pair_age/over", before: null, after: "Booked swimmers are more than two years apart. The existing booking can continue." }],
  }];
  const server = await start(serve(shared()));
  const calls = service(server, (item) => { item.stale = true; }, { fields: [
    { slot: 0, booking: "0105", swimmer: "005", field: "dob", before: "", after: "2023-07-05", conflict: false }, { slot: 1, booking: "0104", swimmer: "005", field: "dob", before: "", after: "2023-07-05", conflict: false },
  ] }, requirements);
  press(/^Dev Dogwood/);
  press("Correct details for Eli Elm", panel());
  const date = within(dialog()).getByLabelText<HTMLInputElement>("Birth date");
  // An unknown date starts empty. Nothing suggests one.
  expect([date.type, date.value, date.min]).toEqual(["date", "", "1900-01-01"]);
  expect(server.source.store.getState().drafts).toEqual([]);
  press("Preview correction", dialog());
  expect(dialog().textContent).toContain("Enter a full date from 1900 to today.");
  pick("Birth date", "2999-01-01");
  expect(dialog().textContent).toContain("Enter a full date from 1900 to today.");
  expect(calls.proposed).toEqual([]);
  pick("Birth date", "2023-07-05");
  expect(server.source.store.getState().drafts).toEqual(["review"]);
  press("Preview correction", dialog());
  await appears("Preview correction");
  expect(calls.proposed).toEqual([{ action: "correct", version: token(1), swimmer: "005", field: "dob", value: "2023-07-05", missing: false, scope: { 0: ["0105"], 1: ["0104"] } }]);
  const ages = region("Ages and qualifications").textContent;
  expect(ages).toMatch(/Dev Dogwood.*adapted qualification.*No change/);
  expect(ages).toMatch(/Eli Elm.*Age unknown.*2 y 5 m, baby qualification/);
  expect(region("Warnings when matched again").textContent).toMatch(/Resolved.*New.*Over 2 years apart/);
  expect(dialog().textContent).toMatch(/Slots 1 and 2 become outdated until matched again/);
  // Nothing has changed yet. Back keeps what was entered.
  expect(server.report().version).toBe(token(1));
  press("Back", dialog());
  await appears(/^Correct details/);
  expect(within(dialog()).getByLabelText<HTMLInputElement>("Birth date").value).toBe("2023-07-05");
  press("Preview correction", dialog());
  await appears("Preview correction");
  expect(calls.confirmed).toEqual([{ token: token(901), apply: false }]);
  press("Apply correction", dialog());
  await gone();
  expect(calls.confirmed.at(-1)).toEqual({ token: token(902), apply: true });
  await shows("A correction made slots 1 and 2 outdated");
  expect(server.source.store.getState().drafts).toEqual([]);
});

test("other details use supplied choices, one slot or missing values only, and cancelling sends nothing", async () => {
  const data = shared();
  const server = await start(serve(data, { types: [{ id: "2", name: "The Cautious" }] as never }));
  const calls = service(server);
  press(/^Dev Dogwood/);
  press("Correct details for Eli Elm", panel());
  pick("Detail", "age");
  expect(dialog().textContent).toContain("no birth date is worked out from it");
  pick("Age in years", "101");
  press("Preview correction", dialog());
  expect(dialog().textContent).toContain("Enter years from 0 to 100.");
  pick("Detail", "swimmer_type_id");
  pick("Personality", "2");
  pick("Detail", "history");
  pick("Earlier instructor", "008");
  pick("Term", "Fall, late");
  press("Preview correction", dialog());
  expect(dialog().textContent).toContain("Enter the term without a comma.");
  pick("Term", "Fall");
  pick("Lessons taught", "3");
  pick("Apply to", "here");
  press("Preview correction", dialog());
  await appears("Preview correction");
  expect(calls.proposed[0]).toMatchObject({ field: "history", value: "008,Fall,3", scope: { 1: ["0104"] }, missing: false });
  press("Back", dialog());
  await appears(/^Correct details/);
  pick("Detail", "has_special_needs");
  pick("Adapted-qualified instructor", "1");
  pick("Apply to", "import");
  fireEvent.click(within(dialog()).getByLabelText("Only where this detail is missing"));
  press("Preview correction", dialog());
  await appears("Preview correction");
  expect(calls.proposed[1]).toMatchObject({ field: "has_special_needs", value: "1", missing: true, scope: { 0: ["0105"], 1: ["0104"] } });
  const before = server.report();
  press("Cancel", dialog());
  await gone();
  await waitFor(() => expect(calls.confirmed.at(-1)?.apply).toBe(false));
  expect(server.report()).toBe(before);
});

test("instructors are listed with the reason others cannot teach, and the preview shows who loses a lesson", async () => {
  const data = example();
  (data.slots[0] as Matched).results["0105"]!.lock = "";
  const server = await start(serve(data));
  const calls = service(server, (item) => {
    Object.assign(item.results["0102"]!, { instructor: "008", name: "Bea", lock: "Manual choice", issues: [] });
    Object.assign(item.results["0105"]!, { instructor: "", name: "", issues: [issue("unassigned", "required", "No instructor is free.")] });
  }, { eligible: 1 });
  server.handlers[`${WEEK}/alternatives`] = (query) => ({ version: query.get("version"), slot: 0, booking: "0102", instructors: [
    { instructor_id: "007", eligible: true, missing: [], unknown: [], booking: "0101", locked: true },
    { instructor_id: "008", eligible: true, missing: [], unknown: [], booking: "0105", locked: false },
    { instructor_id: "009", eligible: false, missing: ["adult", "baby"], unknown: ["baby"], booking: null, locked: false },
  ] });
  press(/^Bea Birch/);
  press("Choose instructor…", panel());
  await within(dialog()).findByRole("radio", { name: /^Bea/ });
  expect(within(dialog()).getAllByRole("radio")).toHaveLength(1);
  expect(region("Not available").textContent).toMatch(/Ana.*Locked to Ari Alder.*Cleo.*No adult qualification\. Baby qualification not recorded/);
  expect(off(button("Preview change", dialog()))).toBe(true);
  fireEvent.click(within(dialog()).getByRole("radio", { name: /^Bea/ }));
  press("Preview change", dialog());
  await appears("Preview instructor change");
  expect(calls.proposed[0]).toEqual({ action: "manual", version: token(1), scope: { 0: ["0102"] }, instructor: "008" });
  const rows = within(region("Bookings")).getAllByRole("row").slice(1).map(({ textContent }) => textContent);
  // The loss is listed first.
  expect(rows[0]).toMatch(/Fay Fir.*Bea.*Unassigned/);
  expect(rows[1]).toMatch(/Bea Birch.*Unassigned.*Bea/);
  expect(region("Effect").textContent).toMatch(/Bookings assigned2 of 42 of 4/);
  expect(region("Warnings").textContent).toMatch(/Fay Fir.*New/);
  press("Change 2 bookings", dialog());
  await gone();
  expect(calls.confirmed).toHaveLength(1);
});

test("locking and acknowledging one item apply at once and can be undone as a whole", async () => {
  const data = example();
  (data.slots[1] as Matched).results["0104"]!.lock = "";
  const server = await start(serve(data));
  const calls = service(server, (item, [id]) => {
    const target = item.results[id!]!;
    if (calls.proposed.at(-1)!.action === "lock") target.lock = "Staff lock";
    else target.issues.find(({ code }) => code === "support/004")!.acknowledged = true;
  });
  press(/^Dev Dogwood/);
  press("Acknowledge Adapted needs for Dev Dogwood", panel());
  await waitFor(() => expect(within(panel()).queryByRole("button", { name: /Acknowledge Adapted/ })).toBeNull());
  // Only the warning that was answered. Its neighbours still need an answer.
  expect(calls.proposed[0]).toEqual({ action: "acknowledge", version: token(1), scope: { 1: ["0104"] }, issue: "support/004" });
  expect(button("Acknowledge Continuity dispute", panel())).toBeDefined();
  await waitFor(() => expect(document.activeElement).toBe(within(panel()).getByRole("heading", { level: 2 })));
  press("Lock", panel());
  await waitFor(() => expect(button("Unlock…", panel())).toBeDefined());
  expect(off(button("Change instructor…", panel()))).toBe(true);
  expect(calls.proposed.map(({ action, version }) => [action, version])).toEqual([["acknowledge", token(1)], ["lock", token(2)]]);
  press("Undo last change…");
  await appears("Undo last change");
  expect(calls.proposed[2]).toMatchObject({ action: "undo", scope: {} });
  press("Cancel", dialog());
  await gone();
  expect(server.report().version).toBe(token(3));
});

test("a lock names its origin, and unlocking shows what matching again would do", async () => {
  const server = await start(serve(example()));
  const seen: Action[] = [];
  server.handlers[`${WEEK}/review`] = (_, sent) => {
    seen.push(sent as Action);
    const proposed = structuredClone(server.report().slots[1] as Matched);
    proposed.results["0104"]!.lock = "";
    const alternative = structuredClone(proposed);
    Object.assign(alternative.results["0104"]!, { instructor: "008", name: "Bea" });
    return { token: token(901), action: "unlock", selected: 1, eligible: 1, excluded: [], fields: [], slots: [{ index: 1, affected: ["0104"], requirements: [], proposed, alternative }] };
  };
  press(/^Dev Dogwood/);
  expect(panel().textContent).toContain("AnaManual");
  expect(off(button("Change instructor…", panel()))).toBe(true);
  press("Unlock…", panel());
  await appears("Preview unlock");
  expect(dialog().textContent).toContain("Unlocking changes no instructor now. If you then match slot 2 again:");
  expect(region("Bookings").textContent).toMatch(/Ana.*Bea/);
  expect(button("Keep locked", dialog())).toBeDefined();
  expect(seen[0]).toEqual({ action: "unlock", version: token(1), scope: { 1: ["0104"] } });
});

test("bulk acknowledgement covers one kind of warning in the selected bookings and lists what cannot change", async () => {
  const server = await start(serve(example()));
  const calls = service(server, (item, ids) => ids.forEach((id) => item.results[id]!.issues.forEach((entry) => { if (entry.code.startsWith("age")) entry.acknowledged = true; })),
    { eligible: 1, selected: 2, excluded: [{ slot: 0, bookings: ["0102"], reason: "No matching concern to acknowledge" }] });
  for (const name of ["Select Dev Dogwood and Eli Elm", "Select Bea Birch"]) fireEvent.click(within(main()).getByRole("checkbox", { name }));
  press("Act on 2 selected");
  expect(within(dialog()).getByLabelText<HTMLSelectElement>("Action").value).toBe("lock");
  pick("Action", "acknowledge");
  const kinds = within(within(dialog()).getByLabelText("Warnings")).getAllByRole("option").map(({ textContent }) => textContent);
  expect(kinds).toEqual(expect.arrayContaining(["All warnings (5)", "Ages (1)", "Adapted needs (1)", "Unassigned bookings (1)"]));
  // An acknowledged warning is not offered again.
  expect(kinds.join()).not.toContain("Compatibility");
  pick("Warnings", "age");
  press("Preview change", dialog());
  await appears("Preview acknowledgement");
  expect(calls.proposed[0]).toEqual({ action: "acknowledge", version: token(1), scope: { 0: ["0102"], 1: ["0104"] }, issue: "age" });
  expect(region("1 booking will not change").textContent).toMatch(/Bea Birch.*Nothing to acknowledge/);
  expect(region("Warnings").textContent).toMatch(/Acknowledged.*Age missing/);
  press("Acknowledge 1 warning", dialog());
  await gone();
  expect(main().textContent).not.toContain("Act on 2 selected");
});

test("nothing can be proposed while slots are being matched, also from a dialog opened before", async () => {
  const data = example();
  const server = await start(serve(data));
  const calls = service(server);
  fireEvent.click(within(main()).getByRole("checkbox", { name: "Select Ari Alder" }));
  press("Act on 1 selected");
  server.set({ phase: "paused" }, false);
  await act(() => server.workflow.refresh());
  press("Preview change", dialog());
  await waitFor(() => expect(dialog().textContent).toContain("Finish or leave the remaining slots first."));
  expect(calls.proposed).toEqual([]);
  press("Cancel", dialog());
  await gone();
  for (const name of ["Act on 1 selected", "Match again…"]) expect(off(button(name))).toBe(true);
});

test("finalized slots offer no change, and outdated slots only corrections and matching again", async () => {
  const data = shared();
  Object.assign(data.slots[0]!, { finalized: true });
  Object.assign(data.slots[1]!, { stale: true });
  const server = await start(serve(data));
  service(server);
  press(/^Ari Alder/);
  expect(within(panel()).queryByRole("button", { name: /Lock|Unlock|Change instructor|Correct details|Acknowledge/ })).toBeNull();
  press(/^Dev Dogwood/);
  for (const name of ["Change instructor…", "Unlock…", "Acknowledge Continuity dispute"]) expect(off(button(name, panel()))).toBe(true);
  press("Correct details for Eli Elm", panel());
  expect(dialog().textContent).toMatch(/Slot 1 is finalized and keeps its details\. 1 slot can change/);
  press("Cancel", dialog());
  await gone();
  press("Match again…");
  expect(within(dialog()).getAllByRole("checkbox")).toHaveLength(1);
  expect(dialog().textContent).toContain("Slot 1 is finalized.");
});

test("an outdated slot is matched whole, once, and a lost lock is announced first", async () => {
  const data = example();
  Object.assign(data.slots[1]!, { stale: true, invalid: { "0104": "Adult qualification required." }, changes: [{ slot: 1, booking: "0104", swimmer: "005", field: "dob", before: "", after: "1990-01-01", conflict: false }] });
  const server = await start(serve(data));
  const calls = service(server, (item) => {
    Object.assign(item, { stale: false, invalid: {}, changes: [] });
    const target = item.results["0104"]!;
    Object.assign(target, { instructor: "", name: "", lock: "", members: [] });
    // The same warning about different facts must be read again.
    target.issues = target.issues.map((entry) => (entry.code === "fit/005" ? { ...entry, text: "005 · Priority review (25%). Preview another instructor.", acknowledged: false } : entry));
  });
  await shows("A correction made slot 2 outdated");
  press("Match slot 2 again…");
  const [first, second] = within(dialog()).getAllByRole<HTMLInputElement>("checkbox");
  expect([first!.checked, second!.checked]).toEqual([false, true]);
  expect(dialog().textContent).toMatch(/no longer qualifies for Dev Dogwood and Eli Elm.*removes that lock/);
  expect(region("Corrections to use").textContent).toMatch(/Eli Elm, slot 2.*Birth date: Not recorded to Jan.* 1, 1990/);
  press("Preview new results", dialog());
  await appears("Preview new results");
  expect(calls.proposed).toEqual([{ action: "regenerate", version: token(1), scope: { 1: ["0104"] } }]);
  expect(region("Bookings").textContent).toMatch(/Dev Dogwood and Eli Elm.*Ana.*Unassigned/);
  expect(region("Warnings").textContent).toMatch(/Reopened.*25%/);
  press("Replace slot 2", dialog());
  await gone();
  expect(calls.proposed).toHaveLength(1);
  expect(calls.confirmed).toEqual([{ token: token(901), apply: true }]);
  // Slot 1 is untouched.
  expect(server.report().slots[0]).toBe(data.slots[0]);
  await waitFor(() => expect(main().textContent).not.toContain("outdated"));
});

test("a stale correction is refused, keeps its values, and applies to the reloaded review", async () => {
  const server = await start(serve(shared()));
  const calls = service(server);
  press(/^Dev Dogwood/);
  press("Correct details for Eli Elm", panel());
  pick("Birth date", "2019-02-03");
  server.set({ slots: server.report().slots.map((item, index) => (index === 0 ? { ...item, finalized: true } as Slot : item)) });
  press("Preview correction", dialog());
  await waitFor(() => expect(dialog().textContent).toContain("Results changed. Refresh the review."));
  press("Reload results", dialog());
  await waitFor(() => expect(dialog().textContent).toContain("Slot 1 is finalized"));
  expect(within(dialog()).getByLabelText<HTMLInputElement>("Birth date").value).toBe("2019-02-03");
  press("Preview correction", dialog());
  await appears("Preview correction");
  expect(calls.proposed.map(({ version }) => version)).toEqual([token(1), token(2)]);
});

test("a change is never sent twice when its reply is lost", async () => {
  const server = await start(serve(example()));
  const calls = service(server, (item, [id]) => { item.results[id!]!.lock = ""; });
  const confirm = server.handlers[`${WEEK}/confirm`]!;
  // Saved, but the reply is lost.
  server.handlers[`${WEEK}/confirm`] = (...args) => { confirm(...args); throw new Error("connection lost"); };
  press(/^Dev Dogwood/);
  press("Unlock…", panel());
  await appears("Preview unlock");
  press("Unlock 1 booking", dialog());
  await gone();
  await shows("The review changed, but the reply was lost");
  expect(calls.confirmed).toHaveLength(1);
  expect(button("Lock", panel())).toBeDefined();
  // Not saved. The operator is told that nothing changed.
  server.handlers[`${WEEK}/confirm`] = () => Response.json({ error: "Cannot verify local inputs or save changes. Retry." }, { status: 409 });
  press("Undo last change…");
  await appears("Undo last change");
  press("Undo last change", dialog());
  await gone();
  await shows("Cannot verify local inputs or save changes. Retry. Nothing changed.");
  expect(server.report().version).toBe(token(2));
});

test("an unreadable preview or an ineligible quick action changes nothing", async () => {
  const data = example();
  (data.slots[1] as Matched).results["0104"]!.lock = "";
  const server = await start(serve(data));
  const calls = service(server, undefined, { eligible: 0, slots: [], excluded: [{ slot: 1, bookings: ["0104"], reason: "Already locked" }] });
  press(/^Dev Dogwood/);
  press("Lock", panel());
  await shows("Already locked.");
  await waitFor(() => expect(calls.confirmed).toEqual([{ token: token(901), apply: false }]));
  server.handlers[`${WEEK}/review`] = () => ({ token: "x" });
  await waitFor(() => expect(off(button("Lock", panel()))).toBe(false));
  press("Lock", panel());
  await shows("The local service returned unexpected data");
  expect(calls.confirmed).toHaveLength(1);
  expect(server.report().version).toBe(token(1));
});

test("results from the last session cannot be changed", async () => {
  const server = serve(example(), { readonly: true, can_undo: true });
  await start(server);
  press(/^Dev Dogwood/);
  expect(within(main()).queryByRole("checkbox")).toBeNull();
  expect(within(main()).queryByRole("button", { name: /Lock|Match again|Undo|Correct|Acknowledge|instructor…/ })).toBeNull();
});

test("a slot without a result can still be corrected through its swimmer, and says when it applies", async () => {
  const data = shared();
  const waiting = { ...slot(2, {}, { "0109": ["005"] }), exported: false, status: "unprocessed" } as Slot;
  const server = await start(serve({ ...data, slots: [...data.slots, waiting] }));
  const calls = service(server, (item) => { if (item.exported) item.stale = true; });
  press(/^Dev Dogwood/);
  press("Correct details for Eli Elm", panel());
  pick("Birth date", "2019-02-03");
  press("Preview correction", dialog());
  await appears("Preview correction");
  expect(calls.proposed[0]!.scope).toEqual({ 0: ["0105"], 1: ["0104"], 2: ["0109"] });
  expect(dialog().textContent).toContain("Slot 3 will use the correction when matched.");
});
