import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { Workspace } from "../api/generated";
import { createWorkflow, evidenceKey } from "./workflow";
import { useWorkspace, WorkflowProvider } from "./WorkflowProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function week(version = "a"): Workspace {
  return {
    id: "job_" + "1".repeat(32), version: version.repeat(32), shared: true,
    monday: "selection", phase: "preview", choice: "reassign", staff: {}, pool: ["001", "1"],
    slots: [{ index: 0, weekday: "Monday", date: "", term: "", start: "10:00",
      classes: 1, enrolled: 1, bookings: 1, available: 2, assigned_groups: 0,
      membership: { "001": ["1"] }, messages: [], status: "unprocessed", exported: false }],
    saved: false, warnings: [], history: false, history_source: "none", selected_session_ids: [], types: [],
  };
}

function deferred() {
  let resolve!: (value: Response) => void;
  const response = new Promise<Response>(done => { resolve = done; });
  return { response, send: (value: unknown) => resolve(Response.json(value)) };
}

test("the provider subscribes without fetching, persisting or duplicating server data", async () => {
  const workflow = createWorkflow();
  const request = vi.fn().mockResolvedValueOnce(Response.json(week()));
  vi.stubGlobal("fetch", request);
  const storage = vi.spyOn(Storage.prototype, "setItem");
  const { result, unmount } = renderHook(useWorkspace, {
    wrapper: ({ children }) => <WorkflowProvider workflow={workflow}>{children}</WorkflowProvider>,
  });
  expect(result.current).toBeUndefined();
  await act(() => workflow.restore());
  expect(result.current).toEqual(week());
  expect(workflow.choices.getState()).not.toHaveProperty("slots");
  expect(workflow.client.getDefaultOptions()).toMatchObject({
    queries: { retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false, refetchOnMount: false, refetchInterval: false },
    mutations: { retry: false },
  });
  window.dispatchEvent(new Event("focus"));
  window.dispatchEvent(new Event("online"));
  unmount();
  expect(request).toHaveBeenCalledTimes(1);
  expect(storage).not.toHaveBeenCalled();
  storage.mockRestore();
});

test("a late read cannot replace the latest validated version even if it ignores the signal", async () => {
  const late = deferred();
  const request = vi.fn().mockResolvedValueOnce(Response.json(week()))
    .mockReturnValueOnce(late.response).mockResolvedValueOnce(Response.json(week("b")));
  vi.stubGlobal("fetch", request);
  const workflow = createWorkflow();
  await workflow.restore();
  const earlier = workflow.refresh();
  await workflow.refresh();
  late.send(week());
  await expect(earlier).rejects.toMatchObject({ kind: "cancelled" });
  expect(workflow.snapshot()).toEqual(week("b"));
  expect(workflow.client.getQueryCache().getAll()).toHaveLength(1);
});

test("cancellation and source changes discard late completions, including a reused server ID", async () => {
  const cancelled = deferred(), stale = deferred();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(Response.json(week()))
    .mockReturnValueOnce(cancelled.response).mockReturnValueOnce(stale.response)
    .mockResolvedValueOnce(Response.json(week("b"))));
  const workflow = createWorkflow();
  await workflow.restore();
  const first = workflow.refresh();
  workflow.cancel();
  cancelled.send(week("c"));
  await expect(first).rejects.toMatchObject({ kind: "cancelled" });
  expect(workflow.snapshot()).toEqual(week());
  workflow.select([0]);
  const second = workflow.refresh();
  workflow.reset();
  expect(workflow.snapshot()).toBeUndefined();
  await workflow.restore();
  stale.send(week("d"));
  await expect(second).rejects.toMatchObject({ kind: "cancelled" });
  expect(workflow.snapshot()).toEqual(week("b"));
  expect(workflow.choices.getState().selected).toEqual([]);
});

test("wrong run, malformed slots, rejected replacement and failed writes preserve the last view", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json(week()))
    .mockResolvedValueOnce(Response.json({ ...week(), id: "job_" + "2".repeat(32) }))
    .mockResolvedValueOnce(Response.json({ ...week(), slots: [{ ...week().slots[0], exported: true, results: {} }] }))
    .mockResolvedValueOnce(Response.json({ error: "private" }, { status: 400 }))
    .mockRejectedValueOnce(new Error("private"));
  vi.stubGlobal("fetch", request);
  const workflow = createWorkflow();
  await workflow.restore();
  const original = workflow.snapshot();
  await expect(workflow.refresh()).rejects.toMatchObject({ kind: "outdated" });
  await expect(workflow.refresh()).rejects.toMatchObject({ kind: "malformed" });
  const file = new File(["{}"], "example.json");
  await expect(workflow.preview({ mode: "shared", bundle: file, profiles: file, choice: "keep" }))
    .rejects.toMatchObject({ kind: "invalid" });
  await expect(workflow.adjust({ version: week().version, lessons: ["001"] })).rejects.toMatchObject({ kind: "failed" });
  expect(workflow.snapshot()).toBe(original);
  expect(request).toHaveBeenCalledTimes(5);
});

test("selection changes invalidate reviewed choices and only the new revision starts a run", async () => {
  const totals = { selected: 1, blocked: 0, existing: 0, eligible: 0, locked: 0 };
  const revision = "d".repeat(32);
  const request = vi.fn().mockResolvedValueOnce(Response.json(week()))
    .mockResolvedValueOnce(Response.json({ ...week("b"), totals, revision: "b".repeat(32) }))
    .mockResolvedValueOnce(Response.json({ ...week("c"), totals, revision }))
    .mockResolvedValueOnce(Response.json({ ...week("c"), phase: "running" }));
  vi.stubGlobal("fetch", request);
  const workflow = createWorkflow();
  await workflow.restore();
  const slots = { "0": { default: "keep" as const, bookings: {} } };
  workflow.select([0]);
  await workflow.reviewChoices(week().version, slots);
  workflow.select([]);
  await expect(workflow.run("b".repeat(32))).rejects.toMatchObject({ kind: "blocked" });
  workflow.select([0]);
  await workflow.reviewChoices(week("b").version, slots);
  await expect(workflow.run("b".repeat(32))).rejects.toMatchObject({ kind: "outdated" });
  await expect(workflow.run(revision)).rejects.toMatchObject({ kind: "blocked" });
  workflow.confirmPool(revision);
  await workflow.run(revision);
  expect(JSON.parse(request.mock.lastCall?.[1].body)).toEqual({ revision, confirmed: true });
  expect(workflow.snapshot()?.phase).toBe("running");
  expect(workflow.choices.getState().reviewed).toBe(false);
});

test("proposals are scoped to the reviewed version and writers cannot race", async () => {
  const wait = deferred();
  const request = vi.fn().mockResolvedValueOnce(Response.json({ ...week(), phase: "finished" }))
    .mockReturnValueOnce(wait.response).mockResolvedValueOnce(Response.json({ ...week("b"), phase: "finished" }));
  vi.stubGlobal("fetch", request);
  const workflow = createWorkflow();
  await workflow.restore();
  const token = "f".repeat(32);
  await expect(workflow.propose({ version: week("b").version, action: "undo", scope: {} }))
    .rejects.toMatchObject({ kind: "outdated" });
  const first = workflow.propose({ version: week().version, action: "undo", scope: {} });
  await expect(workflow.confirm(token, true)).rejects.toMatchObject({ kind: "busy" });
  expect(JSON.parse(request.mock.lastCall?.[1].body).version).toBe(week().version);
  wait.send({ action: "undo", token, selected: 0, eligible: 0, slots: [], excluded: [], fields: [] });
  await first;
  expect(workflow.proposal()?.token).toBe(token);
  await expect(workflow.confirm("0".repeat(32), true)).rejects.toMatchObject({ kind: "outdated" });
  await workflow.confirm(token, true);
  expect(JSON.parse(request.mock.lastCall?.[1].body)).toEqual({ token, apply: true });
  expect(workflow.proposal()).toBeUndefined();
  await expect(workflow.confirm(token, true)).rejects.toMatchObject({ kind: "outdated" });
});

test("releasing a checked selection sends no slots and clears every confirmation", async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json(week())).mockResolvedValueOnce(Response.json(week("b")));
  vi.stubGlobal("fetch", request);
  const workflow = createWorkflow();
  await workflow.restore();
  workflow.select([0]);
  workflow.answer(0, { "001": "keep" });
  workflow.confirmPool("c".repeat(32));
  await workflow.release();
  expect(JSON.parse(request.mock.calls[1]?.[1].body)).toEqual({ slots: {}, version: "a".repeat(32) });
  expect(workflow.choices.getState()).toMatchObject({ selected: [], pool: undefined, reviewed: false });
});

test("matching separate files blocks other writes and leaves the open review unchanged when cancelled", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(Response.json(week()))
    .mockImplementationOnce((_, { signal }) => new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)))));
  const workflow = createWorkflow();
  await workflow.restore();
  workflow.confirmPool("files");
  const generating = workflow.generate({ history_source: "none" }, "files");
  expect(workflow.choices.getState().generating).toBe(true);
  await expect(workflow.release()).rejects.toMatchObject({ kind: "busy" });
  workflow.cancel();
  await expect(generating).rejects.toMatchObject({ kind: "cancelled" });
  expect(workflow.choices.getState().generating).toBe(false);
  expect(workflow.snapshot()).toEqual(week());
});

test("an applied change is published together with its details, and still applies when they cannot load", async () => {
  const exported = (version: string) => ({ ...week(version), phase: "finished", slots: [{ ...week().slots[0]!, exported: true, status: "complete", results: {}, membership: {},
    stale: false, finalized: false, changes: [], review_state: "Draft", held: 0, shortage: 0, other_unassigned: 0, types: {}, end: "10:30", enrolled: 0, bookings: 0, existing: [], overlaps: [],
    score_summary: { assessed_swimmers: 0, unassessed_swimmers: 0, average_compatibility: null, assigned_swimmers: 0, unassigned_swimmers: 0, assigned_bookings: 0, unassigned_bookings: 0, capacity_shortage: 0, usable_instructors: 2 } }] });
  const token = "f".repeat(32);
  const plan = { action: "undo", token, selected: 0, eligible: 0, slots: [], excluded: [], fields: [] };
  const evidence = deferred();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(Response.json(exported("a")))
    .mockResolvedValueOnce(Response.json(plan)).mockResolvedValueOnce(Response.json(exported("b"))).mockReturnValueOnce(evidence.response)
    .mockResolvedValueOnce(Response.json(plan)).mockResolvedValueOnce(Response.json(exported("c"))).mockRejectedValueOnce(new Error("private")));
  const workflow = createWorkflow();
  await workflow.restore();
  const undo = () => workflow.propose({ version: workflow.snapshot()!.version, action: "undo", scope: {} });
  const held = () => workflow.client.getQueryData(evidenceKey(workflow.choices.getState().scope, workflow.snapshot()));
  await undo();
  const applied = workflow.confirm(token, true);
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(4));
  expect(workflow.snapshot()?.version).toBe("a".repeat(32));
  const details = { version: "b".repeat(32), source: "none", terms: [], slots: [], instructors: {} };
  evidence.send(details);
  await applied;
  expect(workflow.snapshot()?.version).toBe("b".repeat(32));
  expect(held()).toEqual(details);
  await undo();
  await workflow.confirm(token, true);
  expect(workflow.snapshot()?.version).toBe("c".repeat(32));
  expect(held()).toBeUndefined();
});
