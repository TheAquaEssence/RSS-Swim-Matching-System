import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { mountInstructorEditorPilot } from "../src/main";
import { deferred, fakeBackend, instructor, json, loadClassicSettingsFiles } from "./fakeBackend";

const ROWS = [
  instructor({ instructor_id: "001", first_name: "Avery", last_name: "Example" }),
  instructor({ instructor_id: "1", first_name: "Blake", last_name: "Sample", is_team_captain: 1, can_teach_adults: 1 }),
  instructor({
    instructor_id: "0042",
    first_name: "Casey",
    last_name: "Synthetic",
    secondary_color_id: null,
    secondary_style_id: null,
    can_teach_babies: null,
    can_teach_adults: null,
    can_teach_adapted: null,
    profile_source: 1,
    needs_update: true,
  }),
];

let backend: ReturnType<typeof fakeBackend>;

function setUpPage() {
  // The classic page: opener buttons and the static dialogs the pilot replaces.
  document.body.innerHTML = `
    <button id="manageInstructorsButton" type="button">Manage instructors</button>
    <button id="instructorsDbEditorHintLink" type="button">Manage Instructors</button>
    <dialog id="instructor-editor-modal" data-classic="1"></dialog>
    <dialog id="instructor-edit-form-modal" data-classic="1"></dialog>
    <dialog id="instructor-import-review-modal" data-classic="1"></dialog>`;
  loadClassicSettingsFiles();
  localStorage.setItem("aqua_operator_name", "Synthetic tester");
  act(() => {
    mountInstructorEditorPilot();
  });
}

async function openEditor(user = userEvent.setup()) {
  await user.click(screen.getByRole("button", { name: "Manage instructors" }));
  await screen.findByText("Avery Example (001)");
  return user;
}

const editorDialog = () => document.getElementById("instructor-editor-modal") as HTMLDialogElement;
const editDialog = () => document.getElementById("instructor-edit-form-modal") as HTMLDialogElement;
const patches = () => backend.calls.filter((c) => c.method === "PATCH");

beforeEach(() => {
  backend = fakeBackend(ROWS);
  vi.stubGlobal("fetch", backend.fetch);
  setUpPage();
});

describe("mounting beside the classic page", () => {
  it("replaces the classic dialogs once, keeping their IDs", () => {
    for (const id of ["instructor-editor-modal", "instructor-edit-form-modal", "instructor-import-review-modal"]) {
      expect(document.querySelectorAll(`#${id}`)).toHaveLength(1);
      expect(document.getElementById(id)?.dataset.classic).toBeUndefined();
    }
    expect(window.AquaPilot?.instructorEditor).toBeDefined();
  });

  it("opens from the Matching hint link as well as the Data & settings button", async () => {
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Manage Instructors" }));
    await screen.findByText("Avery Example (001)");
    expect(editorDialog().open).toBe(true);
  });
});

describe("loading", () => {
  it("shows progress, then rows with IDs 001 and 1 kept distinct", async () => {
    const list = deferred<Response>();
    backend.respond((call) => (call.url === "/api/instructors" ? list.promise : undefined));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Manage instructors" }));
    expect(document.getElementById("instructor-editor-meta")?.textContent).toBe("Loading instructors…");

    list.resolve(json({ ok: true, instructors: ROWS }));
    await screen.findByText("Avery Example (001)");
    expect(screen.getByText("Blake Sample (1)")).toBeTruthy();
    expect(document.getElementById("instructor-editor-meta")?.textContent).toBe(
      "2 of 3 profiles complete (67%) · 1 incomplete",
    );
    expect(screen.getByText("Not set: secondary color, secondary style, all teaching qualifications")).toBeTruthy();
  });

  it("reports a failed payload with the server's message", async () => {
    backend.respond((call) => (call.url === "/api/instructors" ? json({ ok: false, error: "Database is locked" }, 500) : undefined));
    await userEvent.setup().click(screen.getByRole("button", { name: "Manage instructors" }));
    await waitFor(() => expect(document.getElementById("instructor-editor-error")?.textContent).toBe("Database is locked"));
    expect(document.getElementById("instructor-editor-meta")?.textContent).toBe("");
  });

  it("reports a network failure as the old editor did", async () => {
    backend.respond((call) => (call.url === "/api/instructors" ? Promise.reject(new TypeError("Failed to fetch")) : undefined));
    await userEvent.setup().click(screen.getByRole("button", { name: "Manage instructors" }));
    await waitFor(() => expect(document.getElementById("instructor-editor-error")?.textContent).toBe("TypeError: Failed to fetch"));
  });

  it("ignores a slow response from an earlier open (stale data)", async () => {
    const first = deferred<Response>();
    let listCalls = 0;
    backend.respond((call) => {
      if (call.url !== "/api/instructors") return undefined;
      listCalls += 1;
      return listCalls === 1 ? first.promise : undefined;
    });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Manage instructors" }));
    await user.keyboard("{Escape}");
    await openEditor(user);

    const stale = [instructor({ instructor_id: "001", first_name: "Stale", last_name: "Copy" })];
    await act(async () => first.resolve(json({ ok: true, instructors: stale })));
    expect(screen.queryByText("Stale Copy (001)")).toBeNull();
    expect(screen.getByText("Avery Example (001)")).toBeTruthy();
  });
});

describe("capability toggles", () => {
  it("patches the instructor whose string ID matches, not its numeric twin", async () => {
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Adults for Avery Example (001)" }));
    await waitFor(() => expect(patches()).toHaveLength(1));
    expect(patches()[0]).toMatchObject({ url: "/api/instructors/001", body: { can_teach_adults: 1, operator: "Synthetic tester" } });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Adults for Avery Example (001)" }).getAttribute("aria-pressed")).toBe("true"),
    );
    expect(backend.state.rows.find((r) => r.instructor_id === "1")?.can_teach_adults).toBe(1);
  });

  it("turning Captain on also sets all three qualifications", async () => {
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Captain for Avery Example (001)" }));
    await waitFor(() => expect(patches()).toHaveLength(1));
    expect(patches()[0]?.body).toEqual({
      is_team_captain: 1,
      can_teach_babies: 1,
      can_teach_adults: 1,
      can_teach_adapted: 1,
      operator: "Synthetic tester",
    });
  });

  it("shows a failed toggle in the editor error region", async () => {
    backend.respond((call) => (call.method === "PATCH" ? json({ ok: false, error: "Locked by import" }, 409) : undefined));
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Babies for Blake Sample (1)" }));
    await waitFor(() =>
      expect(document.getElementById("instructor-editor-error")?.textContent).toBe(
        "Could not update Babies for Blake Sample: Locked by import",
      ),
    );
    expect(screen.getByRole("button", { name: "Babies for Blake Sample (1)" }).hasAttribute("disabled")).toBe(false);
  });
});

describe("edit form", () => {
  it("opens an unset qualification at its Yes/No choice", async () => {
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: /Babies not set for Casey Synthetic \(0042\)/ }));
    await waitFor(() => expect(document.activeElement?.id).toBe("instructor-edit-can-teach-babies"));
    expect((document.activeElement as HTMLSelectElement).value).toBe("");
    expect(document.getElementById("instructor-edit-profile-source-hint")?.textContent).toBe(
      "Not set: secondary color, secondary style, all teaching qualifications. This instructor cannot be matched until it is complete.",
    );
  });

  it("saves the same body as before and returns focus to the row", async () => {
    const user = await openEditor();
    const edit = screen.getByRole("button", { name: "Edit Casey Synthetic (0042)" });
    await user.click(edit);
    const form = within(editDialog());
    expect(form.getByText("ID: 0042")).toBeTruthy();
    await user.clear(form.getByLabelText("First name"));
    await user.type(form.getByLabelText("First name"), "  Casey Ann  ");
    await user.selectOptions(form.getByLabelText("Secondary color"), "Gold");
    await user.selectOptions(form.getByLabelText("Secondary style"), "Calm");
    await user.click(form.getByLabelText("Team captain"));
    expect((form.getByLabelText("Can teach adapted") as HTMLSelectElement).value).toBe("1");
    await user.click(form.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(editDialog().open).toBe(false));
    expect(patches()[0]).toEqual({
      method: "PATCH",
      url: "/api/instructors/0042",
      body: {
        first_name: "Casey Ann",
        last_name: "Synthetic",
        primary_color_id: 1,
        secondary_color_id: 4,
        primary_style_id: 1,
        secondary_style_id: 1,
        can_teach_babies: 1,
        can_teach_adults: 1,
        can_teach_adapted: 1,
        is_team_captain: 1,
        operator: "Synthetic tester",
      },
    });
    expect(await screen.findByText("Casey Ann Synthetic (0042)")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit Casey Ann Synthetic (0042)" }));
    expect(edit.isConnected).toBe(true);
  });

  it("can clear a qualification back to Not set", async () => {
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Edit Avery Example (001)" }));
    await user.selectOptions(within(editDialog()).getByLabelText("Can teach babies"), "Not set");
    await user.click(within(editDialog()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(patches()).toHaveLength(1));
    expect((patches()[0]?.body as Record<string, unknown>).can_teach_babies).toBeNull();
  });

  it("keeps the form open with the old error text when saving fails", async () => {
    backend.respond((call) => (call.method === "PATCH" ? json({ ok: false, error: "Invalid primary_color_id" }, 400) : undefined));
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Edit Avery Example (001)" }));
    await user.click(within(editDialog()).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(document.getElementById("instructor-edit-form-error")?.textContent).toBe("Error: Invalid primary_color_id"),
    );
    expect(editDialog().open).toBe(true);
    expect(within(editDialog()).getByRole("button", { name: "Save" }).hasAttribute("disabled")).toBe(false);
  });

  it("cancels with Escape without saving, and reopening discards the draft", async () => {
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Edit Avery Example (001)" }));
    await user.type(within(editDialog()).getByLabelText("Last name"), "-draft");
    await user.keyboard("{Escape}");
    expect(editDialog().open).toBe(false);
    expect(editorDialog().open).toBe(true);
    await user.click(screen.getByRole("button", { name: "Edit Avery Example (001)" }));
    expect((within(editDialog()).getByLabelText("Last name") as HTMLInputElement).value).toBe("Example");
    expect(patches()).toHaveLength(0);
  });
});

describe("list view", () => {
  it("filters, sorts by status with the keyboard and exports what is shown", async () => {
    const download = vi.fn();
    window.downloadFile = download;
    const user = await openEditor();
    await user.click(screen.getByRole("button", { name: "Incomplete only" }));
    expect(screen.queryByText("Avery Example (001)")).toBeNull();
    expect(document.getElementById("instructor-editor-meta")?.textContent).toContain("· showing 1");
    await user.click(screen.getByRole("button", { name: "Incomplete only" }));

    const status = screen.getByRole("button", { name: "Profile status" });
    status.focus();
    await user.keyboard("{Enter}");
    const names = () => [...document.querySelectorAll("#instructor-editor-body .instructor-editor-name")].map((td) => td.textContent);
    expect(names()).toEqual(["Avery Example (001)", "Blake Sample (1)", "Casey Synthetic (0042)"]);
    await user.keyboard(" ");
    expect(names()[0]).toBe("Casey Synthetic (0042)");

    await user.type(screen.getByLabelText("Find instructor"), "bla");
    await user.click(screen.getByRole("button", { name: /Export CSV/ }));
    expect(download).toHaveBeenCalledWith("/api/instructors/export?q=bla", expect.stringMatching(/^instructors_\d{4}-\d{2}-\d{2}\.csv$/));
  });

  it("closes with Escape, fires the dialog close event and restores focus to the opener", async () => {
    const onClose = vi.fn();
    editorDialog().addEventListener("close", onClose);
    const user = userEvent.setup();
    const opener = screen.getByRole("button", { name: "Manage instructors" });
    opener.focus();
    await user.keyboard("{Enter}");
    await screen.findByText("Avery Example (001)");
    await user.keyboard("{Escape}");
    expect(editorDialog().open).toBe(false);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(opener);
  });
});

describe("import review and undo", () => {
  const preview = {
    ok: true,
    csv: "instructor_id,first_name\n",
    new: [instructor({ instructor_id: "0099", first_name: "Drew", last_name: "Fixture", can_teach_adapted: null })],
    changed: [
      {
        instructor_id: "001",
        name: "Avery Example",
        current_name: "Avery Example",
        changes: [
          { field: "primary_color_id", old: 1, new: 3 },
          { field: "can_teach_adults", old: 0, new: 1 },
        ],
      },
    ],
    unchanged: 1,
    missing_from_csv: [{ instructor_id: "1", name: "Blake Sample" }],
    warnings: [],
  };

  it("applies only the ticked fields, then offers a two-step undo", async () => {
    backend.respond((call) => {
      if (call.url === "/api/instructors/import/preview") return json(preview);
      if (call.url === "/api/instructors/import/apply") return json({ ok: true, created: 1, updated: 1, history_id: 7 });
      if (call.url === "/api/instructors/import/undo") return json({ ok: true, restored: 1, removed: 1, summary: "1 added, 1 updated" });
      return undefined;
    });
    const user = await openEditor();
    const file = new File(["instructor_id\n0099\n"], "synthetic.csv", { type: "text/csv" });
    await user.upload(document.getElementById("instructor-import-file-input") as HTMLInputElement, file);

    const review = within(await waitFor(() => {
      const dialog = document.getElementById("instructor-import-review-modal") as HTMLDialogElement;
      expect(dialog.open).toBe(true);
      return dialog;
    }));
    expect(review.getByText("1 new · 1 changed · 1 unchanged · 1 in database but not in CSV (kept as-is) · 2 selected")).toBeTruthy();
    expect(review.getByText("Adapted not set")).toBeTruthy();
    expect(review.getByText("Green")).toBeTruthy();

    await user.click(review.getByRole("checkbox", { name: /Can teach adults/ }));
    const rowBox = review.getAllByRole("checkbox", { name: /Avery Example/ })[0] as HTMLInputElement;
    expect(rowBox.indeterminate).toBe(true);
    await user.click(review.getByRole("button", { name: "Apply selected" }));

    await waitFor(() => expect(document.getElementById("instructor-import-status-text")?.textContent).toMatch(/^Last import: 1 added, 1 updated · /));
    const apply = backend.calls.find((c) => c.url === "/api/instructors/import/apply");
    expect(apply?.body).toEqual({
      csv: preview.csv,
      accepted_ids: [{ instructor_id: "0099" }, { instructor_id: "001", fields: ["primary_color_id"] }],
      operator: "Synthetic tester",
    });

    const undo = screen.getByRole("button", { name: /^Undo/ });
    await user.click(undo);
    expect(undo.textContent).toBe("Confirm undo?");
    expect(backend.calls.some((c) => c.url === "/api/instructors/import/undo")).toBe(false);
    await user.click(undo);
    await waitFor(() =>
      expect(document.getElementById("instructor-import-status-text")?.textContent).toBe(
        "Undo complete — restored 1, removed 1 (was: 1 added, 1 updated).",
      ),
    );
    expect(document.getElementById("instructor-import-undo-btn")?.classList.contains("hidden")).toBe(true);
  });

  it("refuses to apply nothing", async () => {
    backend.respond((call) => (call.url === "/api/instructors/import/preview" ? json(preview) : undefined));
    const user = await openEditor();
    await user.upload(document.getElementById("instructor-import-file-input") as HTMLInputElement, new File(["x"], "s.csv"));
    const dialog = await waitFor(() => {
      const d = document.getElementById("instructor-import-review-modal") as HTMLDialogElement;
      expect(d.open).toBe(true);
      return d;
    });
    await user.click(within(dialog).getByRole("button", { name: "Skip all" }));
    await user.click(within(dialog).getByRole("button", { name: "Apply selected" }));
    expect(document.getElementById("instructor-import-review-error")?.textContent).toBe(
      "Nothing selected — tick at least one change to apply, or cancel.",
    );
    expect(backend.calls.some((c) => c.url === "/api/instructors/import/apply")).toBe(false);
  });

  it("reports a failed preview inline", async () => {
    backend.respond((call) => (call.url === "/api/instructors/import/preview" ? json({ ok: false, error: "Empty CSV" }, 400) : undefined));
    const user = await openEditor();
    await user.upload(document.getElementById("instructor-import-file-input") as HTMLInputElement, new File([""], "empty.csv"));
    await waitFor(() =>
      expect(document.getElementById("instructor-import-status-text")?.textContent).toBe("Import preview failed: Empty CSV"),
    );
  });
});
