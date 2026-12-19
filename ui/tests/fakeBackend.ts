// In-memory stand-in for the instructor routes, answering through fetch so the
// typed client runs unchanged. Synthetic records only.
import settingsFilesSource from "../../frontend/settings_files.js?raw";

export interface Call {
  method: string;
  url: string;
  body: unknown;
}

export type Responder = (call: Call) => Response | Promise<Response> | undefined;

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

export function instructor(overrides: Record<string, unknown>) {
  return {
    first_name: "Avery",
    last_name: "Example",
    primary_color_id: 1,
    secondary_color_id: 2,
    primary_style_id: 1,
    secondary_style_id: 2,
    is_team_captain: 0,
    can_teach_babies: 1,
    can_teach_adults: 0,
    can_teach_adapted: 1,
    used_default_profile: 0,
    profile_source: 0,
    updated_at: null,
    updated_by: null,
    needs_update: false,
    ...overrides,
  };
}

export const COLORS = ["Blue", "Orange", "Green", "Gold"].map((color_name, i) => ({ id: i + 1, fields: { color_name } }));
export const STYLES = ["Calm", "Playful", "Structured", "Encouraging"].map((style_name, i) => ({ id: i + 1, fields: { style_name } }));

export function fakeBackend(rows: Array<Record<string, unknown>>) {
  const calls: Call[] = [];
  const overrides: Responder[] = [];
  const state = { rows: rows.map((r) => ({ ...r })), settings: { use_db_instructors: true } };

  const fetchImpl = async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body ?? null;
    const call = { method, url, body };
    calls.push(call);
    for (const responder of overrides) {
      const response = await responder(call);
      if (response) return response;
    }
    if (url === "/api/instructors") return json({ ok: true, instructors: state.rows });
    if (url === "/api/settings") return json(state.settings);
    if (url === "/api/instructors/import/last") return json({ ok: true, last_import: null });
    if (url === "/api/reference_table/load") {
      const purpose = (body as { purpose: string }).purpose;
      return json({ ok: true, items: purpose === "personality_colors" ? COLORS : STYLES });
    }
    const patch = /^\/api\/instructors\/([^/?]+)$/.exec(url);
    if (patch && method === "PATCH") {
      const id = decodeURIComponent(patch[1] ?? "");
      const row = state.rows.find((r) => r.instructor_id === id);
      if (!row) return json({ ok: false, error: "Instructor not found" }, 404);
      const { operator, ...fields } = body as Record<string, unknown>;
      Object.assign(row, fields, { updated_by: operator || null, updated_at: "2026-12-17T12:00:00" });
      return json({ ok: true, instructor: row });
    }
    return json({ ok: false, error: `Unhandled ${method} ${url}` }, 404);
  };

  return {
    calls,
    state,
    fetch: fetchImpl as typeof fetch,
    /** Answer matching requests before the defaults; return undefined to pass. */
    respond(responder: Responder) {
      overrides.unshift(responder);
    },
  };
}

/** Load the real settings_files.js so profile-gap wording keeps its one owner. */
export function loadClassicSettingsFiles() {
  // Indirect eval runs the classic script in the jsdom global scope (tests only;
  // the built pilot contains no eval and the page CSP forbids it).
  (0, eval)(settingsFilesSource);
}

export function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}
