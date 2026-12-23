import { createRequire } from "node:module";
import { afterEach, expect, test, vi } from "vitest";
import * as api from "./generated";
import { z } from "./zod";
import { FilePurpose, openInputFile } from "./native";

afterEach(() => {
  delete window.AquaDesktop;
  vi.unstubAllGlobals();
});

test("preserves string identities, nullable scores and required evidence", () => {
  expect(z.config().jitless).toBe(true);
  const member = { swimmer_id: "001", score: null, label: "", action: "", flags: [] };
  expect(api.Member.parse(member).score).toBeNull();
  expect(api.Member.parse({ ...member, score: 0 }).score).toBe(0);
  expect(api.Member.safeParse({ ...member, score: undefined }).success).toBe(false);
  expect(api.Member.safeParse({ ...member, swimmer_id: 1 }).success).toBe(false);
  expect(api.Existing.safeParse({ class_id: "001", instructors: [[1, ""]] }).success).toBe(false);
  expect(api.Selection.parse({ slots: { "0": {
    default: "keep", bookings: { "001": "keep", "1": "reassign" },
  } } }).slots["0"]?.bookings).toEqual({ "001": "keep", "1": "reassign" });
  expect(api.WeeklyUpload.safeParse({ bundle: new File(["{}"], "file"), choice: "keep", history_source: "unknown" }).success).toBe(false);
});

test("multipart files keep their names and request data stays out of navigation", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({
    ok: true, format_version: 3, review_only: true, held_classes: 1,
    retry_summary: "Unavailable", warnings: [], future: true,
  }));
  vi.stubGlobal("fetch", fetch);
  const file = new File(["{}"], "export.json");
  const result = await api.importBundle({ body: { file, operator: "private" } });
  expect(result).toMatchObject({ review_only: true });
  expect(result).not.toHaveProperty("future");
  expect(fetch).toHaveBeenCalledWith("/api/jackrabbit/import", expect.objectContaining({
    mode: "same-origin", cache: "no-store", redirect: "error", body: expect.any(FormData),
  }));
  expect(fetch.mock.calls[0]?.[1].body.get("file").name).toBe(file.name);
  expect(fetch.mock.calls[0]?.[1].headers).toBeUndefined();
});

test("only validated Keep prompts are returned from a generation conflict", async () => {
  const data = { ok: false, error_kind: "assignment_choice_required", assignment_fingerprint: "a",
    existing_assignments: [{ class_id: "001", instructors: [["1", ""]] }], error: "private" };
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(Response.json(data, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ ...data, assignment_fingerprint: 1 }, { status: 409 })));
  const choice = await api.generate({});
  expect(choice).not.toHaveProperty("error");
  expect(choice).toMatchObject({ assignment_fingerprint: "a" });
  await expect(api.generate({})).rejects.toMatchObject({ kind: "malformed" });
});

test("rejects numeric IDs, unknown keys and path escapes before sending", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const path = { batch_id: "job_x" };
  const body: api.Action = { action: "manual", version: "v", scope: { "0": ["001"] } };
  // @ts-expect-error Inputs from an untyped caller must fail at runtime too.
  await expect(api.proposeReview({ path, body: { ...body, instructor: 1 } })).rejects.toMatchObject({ kind: "invalid" });
  // @ts-expect-error A query cannot include free-form record data.
  await expect(api.weekHistory({ path, query: { name: "private" } })).rejects.toMatchObject({ kind: "invalid" });
  await expect(api.weekHistory({ path: { batch_id: "../other" } })).rejects.toMatchObject({ kind: "invalid" });
  expect(fetch).not.toHaveBeenCalled();
});

test("HTTP, parser, validation and connection failures never expose raw diagnostics", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ error: "private" }, { status: 409 }))
    .mockResolvedValueOnce(new Response("private", { headers: { "content-type": "application/json" } }))
    .mockResolvedValueOnce(Response.json({ slots: "private" }))
    .mockRejectedValueOnce(new Error("private"));
  vi.stubGlobal("fetch", fetch);
  for (const kind of ["outdated", "malformed", "malformed", "failed"]) {
    const error = await api.weekStatus({}).catch(value => value);
    expect(error.kind).toBe(kind);
    expect(String(error) + JSON.stringify(error)).not.toContain("private");
  }
  expect(fetch).toHaveBeenCalledTimes(4);
});

test("checks attachment, requested format and file contents and parses report errors as JSON", async () => {
  const args = { path: { batch_id: "job_x", kind: "assignment", extension: "pdf" }, query: { version: "v" } } as const;
  const file = (content: string, type = "application/pdf") => new Response(content, {
    headers: { "content-type": type, "content-disposition": "attachment; filename=report" },
  });
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(file("%PDF-1.7"))
    .mockResolvedValueOnce(file("a,b", "text/csv"))
    .mockResolvedValueOnce(file('{"error":"private"}'))
    .mockResolvedValueOnce(Response.json({ error: "private" }, { status: 409 }))
    .mockResolvedValueOnce(file("a,b\n1,2", "text/csv; charset=utf-8")));
  expect((await api.downloadReport(args)).type).toBe("application/pdf");
  await expect(api.downloadReport(args)).rejects.toMatchObject({ kind: "malformed" });
  await expect(api.downloadReport(args)).rejects.toMatchObject({ kind: "malformed" });
  await expect(api.downloadReport(args)).rejects.toMatchObject({ kind: "outdated" });
  expect((await api.downloadWeek({ path: { batch_id: "job_x", item: "summary" } })).type).toBe("text/csv");
});

test("preload purpose list agrees with desktop and dialog cancellation is explicit", async () => {
  const contract = createRequire(import.meta.url)("../../../desktop/ipc_contract.cjs");
  expect(new Set(Object.keys(contract.INPUT_FILE_PURPOSES))).toEqual(FilePurpose.values);
  await expect(openInputFile("classes")).rejects.toMatchObject({ kind: "blocked" });
  const open = vi.fn()
    .mockResolvedValueOnce({ cancelled: true })
    .mockResolvedValueOnce({ cancelled: false, path: "C:\\test.xlsx" })
    .mockResolvedValueOnce({ cancelled: false, path: "C:\\test.xlsx" })
    .mockResolvedValueOnce({ cancelled: true, path: "private" })
    .mockResolvedValueOnce({ cancelled: false, path: "relative.csv" })
    .mockRejectedValueOnce(new Error("private"));
  window.AquaDesktop = { dialogs: { openInputFile: open } };
  expect(await openInputFile("classes")).toEqual({ cancelled: true });
  expect(await openInputFile("classes")).toEqual({ cancelled: false, path: "C:\\test.xlsx" });
  for (let i = 0; i < 3; i++) await expect(openInputFile("historical_pairings")).rejects.toMatchObject({ kind: "malformed" });
  await expect(openInputFile("classes")).rejects.toMatchObject({ kind: "failed" });
});

test("only operations marked for the operator show the service's refusal", async () => {
  const refusal = () => Response.json({ ok: false, error: "Line 2:\u0000 check the time." + "x".repeat(2000) }, { status: 400 });
  vi.stubGlobal("fetch", vi.fn(async () => refusal()));
  const file = new File(["{}"], "export.json");
  const shown = await api.importBundle({ body: { file } }).catch((error: unknown) => error);
  expect(shown).toMatchObject({ kind: "invalid", detail: expect.stringMatching(/^Line 2: check the time\./) });
  expect((shown as { detail: string }).detail.length).toBeLessThanOrEqual(1000);
  const hidden = await api.clearFile({ body: { purpose: "classes" } }).catch((error: unknown) => error);
  expect(hidden).toMatchObject({ kind: "invalid", detail: undefined });
});
