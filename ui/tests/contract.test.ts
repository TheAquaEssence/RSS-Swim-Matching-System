// The pytest contract test (frontend/tests/test_instructor_editor_pilot.py)
// records real FastAPI responses here; the typed client must accept them.
import { describe, expect, it } from "vitest";
import { ContractError } from "../src/api/decode";
import { createInstructorApi, decodeInstructor } from "../src/api/instructors";
import { json } from "./fakeBackend";
import apply from "./contract/import_apply.json";
import last from "./contract/import_last.json";
import preview from "./contract/import_preview.json";
import undo from "./contract/import_undo.json";
import patch from "./contract/instructor_patch.json";
import missing from "./contract/instructor_patch_missing.json";
import instructors from "./contract/instructors.json";
import colors from "./contract/reference_colors.json";
import settings from "./contract/settings.json";
import stats from "./contract/stats.json";

const FIXTURES: Record<string, unknown> = {
  "GET /api/instructors": instructors,
  "PATCH /api/instructors/001": patch,
  "PATCH /api/instructors/01": missing,
  "GET /api/instructors/stats": stats,
  "GET /api/instructors/import/last": last,
  "POST /api/instructors/import/preview": preview,
  "POST /api/instructors/import/apply": apply,
  "POST /api/instructors/import/undo": undo,
  "POST /api/reference_table/load": colors,
  "GET /api/settings": settings,
};

const api = createInstructorApi(async (input, init) => {
  const key = `${init?.method ?? "GET"} ${String(input)}`;
  const body = FIXTURES[key];
  if (body === undefined) throw new Error(`No fixture for ${key}`);
  const failed = (body as { ok?: boolean }).ok === false;
  return json(body, failed ? 404 : 200);
});

describe("recorded FastAPI responses decode", () => {
  it("instructor list keeps string IDs with leading zeroes", async () => {
    const result = await api.list();
    if (!result.ok) throw new Error(result.error);
    expect(result.instructors.map((i) => i.instructor_id).sort()).toEqual(["001", "0042", "1"]);
    expect(result.instructors.find((i) => i.instructor_id === "0042")?.can_teach_babies).toBeNull();
  });

  it("every other editor route", async () => {
    expect((await api.toggle("001", { can_teach_adults: 1 }, ""))?.can_teach_adults).toBe(1);
    await expect(api.save("01", { first_name: "X" }, "")).rejects.toThrow("Instructor not found");
    expect((await api.stats()).total).toBe(3);
    expect((await api.lastImport())?.summary).toMatch(/added/);
    const decoded = await api.previewImport(new File(["x"], "synthetic.csv"));
    expect(decoded.new.map((r) => r.instructor_id)).toEqual(["0099"]);
    expect(decoded.changed[0]?.changes[0]).toEqual({ field: "primary_color_id", old: 1, new: 3 });
    expect((await api.applyImport("csv", [{ instructor_id: "001" }], "")).history_id).toBeTypeOf("number");
    expect(await api.undoImport()).toMatchObject({ ok: true });
    expect((await api.referenceOptions("personality_colors", "color_name")).length).toBeGreaterThan(0);
    expect(await api.usesSavedProfiles()).toBe(true);
  });
});

describe("drift is reported, not coerced", () => {
  it("rejects a numeric instructor ID, which would merge 001 and 1", () => {
    const row = { ...instructors.instructors[0], instructor_id: 1 };
    expect(() => decodeInstructor(row, "instructor")).toThrow(ContractError);
  });

  it("rejects a renamed field", () => {
    const { profile_source: _dropped, ...row } = instructors.instructors[0] as Record<string, unknown>;
    expect(() => decodeInstructor({ ...row, profileSource: 0 }, "instructor")).toThrow(/profile_source/);
  });
});
