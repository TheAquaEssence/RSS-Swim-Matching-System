import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { expect, vi } from "vitest";
import type { Booking, ReviewEvidence, SwimmerEvidence, TeachingHistory, Workspace } from "../api/generated";
import { createImportSource } from "../import/source";
import { MatchingApp } from "../MatchingApp";
import { WorkflowProvider } from "../state/WorkflowProvider";
import { createWorkflow } from "../state/workflow";

// Synthetic results and a stand-in for the service, for tests only.

export type Slot = Workspace["slots"][number];

export const JOB = "job_" + "1".repeat(32);
export const WEEK = `/api/weekly/${JOB}`;
export const token = (value: number) => value.toString(16).padStart(32, "0");

export const issue = (code: string, level: "block" | "required" | "suggested" | "info", text: string, acknowledged = false) => ({ code, level, text, acknowledged });
export const booking = (members: [string, number | null][], change: Partial<Booking> = {}): Booking => ({
  instructor: "007", name: "Ana", score: members[0]?.[1] ?? null, fit: "", origin: "compatibility", reason: "Best available fit with Ana.", issues: [], lock: "",
  members: members.map(([swimmer_id, score]) => ({ swimmer_id, score, action: "", flags: [], label: score === null ? "Insufficient information" : "Good match" })),
  original: [], decisions: [], tied: false, history: {}, reason_code: "", missing: {}, eligible: null, competing: [], ...change,
});
export const open = (reason_code: string, eligible: number, competing: string[], reason: string): Partial<Booking> => ({
  instructor: "", name: "", score: null, members: [], origin: "unassigned", reason, reason_code, eligible, competing,
  issues: [issue("unassigned", "required", reason)],
});

export function slot(index: number, results: Record<string, Booking>, membership: Record<string, string[]>, change: Record<string, unknown> = {}): Slot {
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

export const absent: TeachingHistory = { state: "absent", instructor_id: null, counts: {}, explanation: "No record of this swimmer.", records: [], ordered: false };
export const person = (swimmer_id: string, name: string, change: Partial<SwimmerEvidence> = {}): SwimmerEvidence => ({
  swimmer_id, name, dob: "2018-01-05", age_months: 96, age_source: "dob", needs: [], adapted: "none", personality: "The Fearless/Energetic", corrected: [], history: absent, ...change,
});
export const past = (instructor_id: string, term: string, change: Partial<TeachingHistory["records"][number]> = {}): TeachingHistory["records"][number] => ({
  instructor_id, term, evidence: "3 reported lessons", state: "counted", first: null, last: null, covers: 0, corrected: false, ...change,
});

/** Slot 1 has a private booking at 70, a competing pair and two shortages. Slot 2 has a pair at 80. */
export function example() {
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

export function serve({ slots, evidence }: { slots: Slot[]; evidence?: ReviewEvidence }, change: Partial<Workspace> = {}) {
  let version = 1;
  let report: Workspace = {
    id: JOB, version: token(version), shared: true, monday: "selection", phase: "finished", choice: "keep", staff: { "007": "Ana 007", "008": "Bea 008" },
    pool: ["007", "008"], saved: true, warnings: [], history: true, history_source: "database", selected_session_ids: [1], types: [], slots, ...change,
  };
  const calls: string[] = [];
  const set = (next: Partial<Workspace>, bump = true) => (report = { ...report, ...(bump ? { version: token(++version) } : {}), ...next });
  const handlers: Record<string, (query: URLSearchParams, body: unknown) => unknown> = {
    "/api/heartbeat": () => ({ ok: true }),
    "/api/weekly": () => report,
    "/api/assessments": () => ({ types: [], swimmers: 1, assessed: 0, assessments: [] }),
    [`${WEEK}/import-summary`]: () => ({ groups: [], counts: { usable: 1, held: 0, excluded: 0 }, retry: null }),
    [`${WEEK}/choices`]: () => set({ phase: "finished", slots: report.slots.map(item => (item.status === "ready" ? { ...item, status: "unprocessed" } : item) as Slot) }),
    [`${WEEK}/review-evidence`]: (query) => (query.get("version") === report.version && evidence ? { ...evidence, version: report.version }
      : Response.json({ error: "Results changed. Refresh the review." }, { status: 409 })),
  };
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const url = new URL(path, "http://127.0.0.1");
    calls.push(url.pathname);
    const handler = handlers[url.pathname];
    if (!handler) throw new Error(`Unexpected request ${path}`);
    const value = await handler(url.searchParams, typeof init?.body === "string" ? JSON.parse(init.body) : undefined);
    return value instanceof Response ? value : Response.json(value);
  }));
  return { handlers, set, calls, report: () => report };
}

export const main = () => screen.getByRole("main");
export const button = (name: string | RegExp, scope: HTMLElement = main()) => within(scope).getByRole("button", { name });
export const press = (name: string | RegExp, scope?: HTMLElement) => fireEvent.click(button(name, scope));
export const panel = () => within(main()).getByRole("complementary", { name: "Booking details" });
export const views = () => within(screen.getByRole("group", { name: "Show" })).getAllByRole("button").map(({ textContent }) => textContent);
export const shows = (pattern: string | RegExp) => waitFor(() => expect(main().textContent).toMatch(pattern), { timeout: 3000 });
export const summary = () => Object.fromEntries([...main().querySelectorAll("header dl > div")].map(item => [item.querySelector("dt")?.textContent, item.querySelector("dd")?.textContent]));

export async function start(server: ReturnType<typeof serve>, view: ReactElement, expected: RegExp = /Ari Alder|Swimmer 001/, finalize?: ReactElement) {
  history.replaceState(null, "", finalize ? "/#finalize" : "/#review");
  const source = createImportSource();
  const workflow = createWorkflow();
  render(<WorkflowProvider workflow={workflow}><MatchingApp source={source} steps={{ review: { view }, ...(finalize ? { finalize: { view: finalize } } : {}) }} /></WorkflowProvider>);
  await shows(expected);
  return { ...server, workflow, source };
}

export function setUp() {
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
}

export function tearDown() {
  cleanup();
  history.replaceState(null, "", "/");
  localStorage.clear();
  vi.unstubAllGlobals();
}
