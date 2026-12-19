// Typed client for the routes the instructor editor uses. It sends the same
// requests as frontend/instructor_editor.js and keeps its error wording.
import {
  boolean,
  id,
  lenientArray,
  nullable,
  number,
  object,
  optional,
  string,
  type Decoder,
} from "./decode";

/** 1 = yes, 0 = no, null = not set (a teaching qualification may be unknown). */
export type Qualification = 0 | 1 | null;

const flag: Decoder<0 | 1> = (value, path) => (number(value, path) ? 1 : 0);
const qualification: Decoder<Qualification> = (value, path) =>
  value === null || value === undefined ? null : flag(value, path);

export const decodeInstructor = object({
  instructor_id: id,
  first_name: optional(string, ""),
  last_name: optional(string, ""),
  primary_color_id: nullable(number),
  secondary_color_id: nullable(number),
  primary_style_id: nullable(number),
  secondary_style_id: nullable(number),
  is_team_captain: flag,
  can_teach_babies: qualification,
  can_teach_adults: qualification,
  can_teach_adapted: qualification,
  profile_source: number,
  needs_update: boolean,
  updated_at: nullable(string),
  updated_by: nullable(string),
});
export type Instructor = ReturnType<typeof decodeInstructor>;

export type QualificationField = "can_teach_babies" | "can_teach_adults" | "can_teach_adapted";
export type CapabilityField = QualificationField | "is_team_captain";
export type TraitField = "primary_color_id" | "secondary_color_id" | "primary_style_id" | "secondary_style_id";

/** Body of PATCH /api/instructors/{id}; mirrors backend EditableFields. */
export interface InstructorEdit {
  first_name?: string;
  last_name?: string;
  primary_color_id?: number | null;
  secondary_color_id?: number | null;
  primary_style_id?: number | null;
  secondary_style_id?: number | null;
  is_team_captain?: 0 | 1;
  can_teach_babies?: Qualification;
  can_teach_adults?: Qualification;
  can_teach_adapted?: Qualification;
}

export interface ReferenceOption {
  id: number;
  name: string;
}

const distributionEntry = object({
  id: nullable(number),
  name: nullable(string),
  primary: optional(number, 0),
  secondary: optional(number, 0),
});
export type DistributionEntry = ReturnType<typeof distributionEntry>;

export const decodeStats = object({
  total: optional(number, 0),
  complete: optional(number, 0),
  capabilities: object({
    can_teach_babies: optional(number, 0),
    can_teach_adults: optional(number, 0),
    can_teach_adapted: optional(number, 0),
    is_team_captain: optional(number, 0),
  }),
  colors: lenientArray(distributionEntry),
  styles: lenientArray(distributionEntry),
});
export type StaffingStats = ReturnType<typeof decodeStats>;

const fieldValue: Decoder<string | number | null> = (value, path) => {
  if (value === null || value === undefined) return null;
  if (typeof value === "number") return value;
  return string(value, path);
};

const importChange = object({ field: string, old: fieldValue, new: fieldValue });
export type ImportChange = ReturnType<typeof importChange>;

const newImportRow = object({
  instructor_id: id,
  first_name: optional(string, ""),
  last_name: optional(string, ""),
  primary_color_id: nullable(number),
  secondary_color_id: nullable(number),
  primary_style_id: nullable(number),
  secondary_style_id: nullable(number),
  is_team_captain: optional(flag, 0),
  can_teach_babies: qualification,
  can_teach_adults: qualification,
  can_teach_adapted: qualification,
});
export type NewImportRow = ReturnType<typeof newImportRow>;

const changedImportRow = object({
  instructor_id: id,
  name: optional(string, ""),
  current_name: optional(string, ""),
  changes: lenientArray(importChange),
});
export type ChangedImportRow = ReturnType<typeof changedImportRow>;

const missingImportRow = object({ instructor_id: id, name: optional(string, "") });
export type MissingImportRow = ReturnType<typeof missingImportRow>;

export const decodeImportPreview = object({
  csv: optional(string, ""),
  new: lenientArray(newImportRow),
  changed: lenientArray(changedImportRow),
  unchanged: optional(number, 0),
  missing_from_csv: lenientArray(missingImportRow),
  warnings: lenientArray(string),
});
export type ImportPreview = ReturnType<typeof decodeImportPreview>;

export const decodeApplyResult = object({
  created: optional(number, 0),
  updated: optional(number, 0),
  history_id: nullable(number),
});
export const decodeUndoResult = object({
  restored: optional(number, 0),
  removed: optional(number, 0),
  summary: optional(string, ""),
});
export const decodeLastImport = nullable(
  object({ imported_at: string, summary: string, imported_by: nullable(string) }),
);
export type LastImport = NonNullable<ReturnType<typeof decodeLastImport>>;

export interface AcceptedImport {
  instructor_id: string;
  fields?: string[];
}

/**
 * Error carrying the server's message, or the old editor's fallback text.
 * It keeps the default name, so String(error) reads "Error: ..." as before.
 */
export class ApiError extends Error {}

type Fetch = typeof fetch;
type Body = Record<string, unknown>;

const NO_STORE = { cache: "no-store" } as const;

const asBody = (data: unknown): Body =>
  data !== null && typeof data === "object" && !Array.isArray(data) ? (data as Body) : {};

/** The old editor parsed some responses strictly (a bad body throws) and others leniently. */
async function readBody(response: Response, lenient: boolean): Promise<Body> {
  return asBody(lenient ? await response.json().catch(() => ({})) : await response.json());
}

const serverError = (body: Body): string | null =>
  typeof body.error === "string" && body.error ? body.error : null;

const json = (method: string, payload: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(payload),
  ...NO_STORE,
});

export function createInstructorApi(fetchImpl: Fetch = (...args) => fetch(...args)) {
  return {
    /**
     * GET /api/instructors. Only the payload's ok flag counts, as before. A
     * failed payload is a result (shown as-is); a network or parse failure throws.
     */
    async list(): Promise<{ ok: true; instructors: Instructor[] } | { ok: false; error: string }> {
      const body = await readBody(await fetchImpl("/api/instructors", NO_STORE), false);
      if (body.ok !== true) return { ok: false, error: serverError(body) ?? "Failed to load instructors." };
      return { ok: true, instructors: lenientArray(decodeInstructor)(body.instructors, "instructors") };
    },

    /** Capability toggle: needs both HTTP success and ok: true. */
    async toggle(instructorId: string, fields: InstructorEdit, operator: string): Promise<Instructor | null> {
      const response = await fetchImpl(`/api/instructors/${encodeURIComponent(instructorId)}`, json("PATCH", { ...fields, operator }));
      const body = await readBody(response, true);
      if (!response.ok || body.ok !== true) throw new ApiError(serverError(body) ?? `HTTP ${response.status}`);
      return optionalInstructor(body.instructor);
    },

    /** Edit form save: HTTP success is enough, as in the old editor. */
    async save(instructorId: string, fields: InstructorEdit, operator: string): Promise<Instructor | null> {
      const response = await fetchImpl(`/api/instructors/${encodeURIComponent(instructorId)}`, json("PATCH", { ...fields, operator }));
      if (!response.ok) {
        const body = await readBody(response, true);
        throw new ApiError(serverError(body) ?? `Save failed (HTTP ${response.status})`);
      }
      return optionalInstructor((await readBody(response, false)).instructor);
    },

    async stats(): Promise<StaffingStats> {
      const body = await readBody(await fetchImpl("/api/instructors/stats", NO_STORE), false);
      if (body.ok !== true) throw new ApiError(serverError(body) ?? "Failed to load stats");
      return decodeStats(body, "stats");
    },

    /** Same request and mapping as AquaSettingsFiles.loadReferenceTableOptions. */
    async referenceOptions(purpose: string, labelField: string): Promise<ReferenceOption[]> {
      const url = "/api/reference_table/load";
      const response = await fetchImpl(url, json("POST", { purpose }));
      const body = await readBody(response, true);
      if (!response.ok) throw new ApiError(serverError(body) ?? `Request failed: ${url}`);
      const items = Array.isArray(body.items) ? body.items : [];
      return items
        .map((item: unknown) => {
          const source = asBody(item);
          const fields = asBody(source.fields);
          return { id: Number(source.id), name: String(fields[labelField] || source.id || "") };
        })
        .filter((item) => Number.isFinite(item.id) && item.id > 0);
    },

    async usesSavedProfiles(): Promise<boolean> {
      const body = await readBody(await fetchImpl("/api/settings", NO_STORE), false);
      return Boolean(body.use_db_instructors);
    },

    async lastImport(): Promise<LastImport | null> {
      const body = await readBody(await fetchImpl("/api/instructors/import/last", NO_STORE), false);
      return decodeLastImport(body.last_import, "last_import");
    },

    async previewImport(file: File): Promise<ImportPreview> {
      const form = new FormData();
      form.append("file", file);
      const response = await fetchImpl("/api/instructors/import/preview", { method: "POST", body: form });
      const body = await readBody(response, false);
      if (!response.ok || body.ok !== true) throw new ApiError(serverError(body) ?? `Preview failed (HTTP ${response.status})`);
      return decodeImportPreview(body, "preview");
    },

    async applyImport(csv: string, accepted: AcceptedImport[], operator: string) {
      const response = await fetchImpl("/api/instructors/import/apply", json("POST", { csv, accepted_ids: accepted, operator }));
      const body = await readBody(response, true);
      if (!response.ok || body.ok !== true) throw new ApiError(serverError(body) ?? `Import failed (HTTP ${response.status})`);
      return decodeApplyResult(body, "apply");
    },

    /** Undo reports failures inline ("Undo failed: ..."), so it returns them. */
    async undoImport(): Promise<{ ok: true; result: ReturnType<typeof decodeUndoResult> } | { ok: false; error: string }> {
      const response = await fetchImpl("/api/instructors/import/undo", json("POST", {}));
      const body = await readBody(response, true);
      if (!response.ok || body.ok !== true) return { ok: false, error: serverError(body) ?? `HTTP ${response.status}` };
      return { ok: true, result: decodeUndoResult(body, "undo") };
    },
  };
}

const optionalInstructor = (value: unknown): Instructor | null =>
  value === undefined || value === null ? null : decodeInstructor(value, "instructor");

export type InstructorApi = ReturnType<typeof createInstructorApi>;
