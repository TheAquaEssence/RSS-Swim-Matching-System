// Manage Instructors: list, capability toggles, staffing overview, edit form,
// CSV import review and undo. Ported from frontend/instructor_editor.js with
// the same element IDs, requests and messages.
import { useCallback, useLayoutEffect, useRef, useState, type DragEvent } from "react";
import type { CapabilityField, Instructor, InstructorApi, InstructorEdit, ReferenceOption } from "../api/instructors";
import { Dialog, ErrorRegion } from "../components/Dialog";
import type { ClassicShell } from "../shell/classic";
import { EditForm, type EditRequest } from "./EditForm";
import { ImportReview, acceptedPayload, initialReview, type ReviewState } from "./ImportReview";
import {
  CAPABILITIES,
  describeGaps,
  formatWhen,
  fullName,
  isQualificationUnset,
  profileStatus,
  rowLabel,
  summary,
  visibleInstructors,
  type ListView,
  type SortKey,
} from "./profile";
import { StaffingOverview, type StaffingState } from "./StaffingOverview";

export interface EditorController {
  open(): void;
}

interface Props {
  api: InstructorApi;
  shell: ClassicShell;
  /** Receives the open() handle once mounted. */
  register(controller: EditorController): void;
}

interface ImportStatus {
  text: string;
  kind: "" | "error" | "busy";
  undo: boolean;
}

const NO_STATUS: ImportStatus = { text: "", kind: "", undo: false };
const INITIAL_VIEW: ListView = { query: "", incompleteOnly: false, sortKey: null, sortDir: 1 };
const errorText = (e: unknown) => (e instanceof Error ? e.message || String(e) : String(e));

export function InstructorEditor({ api, shell, register }: Props) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [instructors, setInstructors] = useState<Instructor[] | null>(null);
  const [colors, setColors] = useState<ReferenceOption[]>([]);
  const [styles, setStyles] = useState<ReferenceOption[]>([]);
  const [view, setView] = useState<ListView>(INITIAL_VIEW);
  const [error, setError] = useState("");
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());
  const [staffing, setStaffing] = useState<StaffingState | null>(null);
  const [solverHint, setSolverHint] = useState<string | null>(null);
  const [importStatus, setImportStatus] = useState<ImportStatus>(NO_STATUS);
  const [undoConfirming, setUndoConfirming] = useState(false);
  const [undoBusy, setUndoBusy] = useState(false);
  const [importBusy, setImportBusy] = useState(false);
  const [edit, setEdit] = useState<EditRequest | null>(null);
  const [review, setReview] = useState<ReviewState | null>(null);
  const [reviewError, setReviewError] = useState("");
  const [applying, setApplying] = useState(false);
  const [dropping, setDropping] = useState(false);

  // Each open gets a new session; responses from an earlier open are ignored.
  const session = useRef(0);
  const editSerial = useRef(0);
  const dragDepth = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);

  const showStatus = (text: string, kind: ImportStatus["kind"] = "", undo = false) => {
    setImportStatus({ text, kind, undo });
    setUndoConfirming(false);
  };

  const replaceRow = (updated: Instructor) =>
    setInstructors((rows) => rows && rows.map((row) => (row.instructor_id === updated.instructor_id ? updated : row)));

  const refreshList = async (current: number) => {
    try {
      const result = await api.list();
      if (result.ok && session.current === current) setInstructors(result.instructors);
    } catch {
      /* list refresh is best-effort */
    }
  };

  const openEditor = useCallback(() => {
    const current = ++session.current;
    setOpen(true);
    setLoading(true);
    setInstructors(null);
    setColors([]);
    setStyles([]);
    setView(INITIAL_VIEW);
    setError("");
    setStaffing(null);
    setPending(new Set());

    void api
      .lastImport()
      .then((last) => {
        if (session.current !== current) return;
        if (!last) return showStatus("");
        const who = last.imported_by ? ` · by ${last.imported_by}` : "";
        showStatus(`Last import: ${last.summary}${who} · ${formatWhen(last.imported_at)}`, "", true);
      })
      .catch(() => session.current === current && showStatus(""));

    void api
      .usesSavedProfiles()
      .then((usingDb) => {
        if (session.current !== current) return;
        setSolverHint(
          usingDb
            ? "This list includes all saved profiles. Only IDs in the selected pool are available for this slot."
            : "CSV mode uses profiles from the selected file. Turn on “Use saved instructor profiles” in Matching to use these profiles.",
        );
      })
      .catch(() => {});

    void (async () => {
      try {
        const [result, [loadedColors, loadedStyles]] = await Promise.all([
          api.list(),
          Promise.all([
            api.referenceOptions("personality_colors", "color_name"),
            api.referenceOptions("instructor_styles", "style_name"),
          ]),
        ]);
        if (session.current !== current) return;
        setColors(loadedColors);
        setStyles(loadedStyles);
        if (result.ok) setInstructors(result.instructors);
        else setError(result.error);
      } catch (e) {
        if (session.current !== current) return;
        setError(String(e));
      } finally {
        if (session.current === current) setLoading(false);
      }
    })();
  }, [api]);

  useLayoutEffect(() => register({ open: openEditor }), [register, openEditor]);

  const closeEditor = () => {
    session.current += 1;
    setOpen(false);
    setError("");
  };

  const gaps = (inst: Instructor) => describeGaps(inst, colors, styles, shell);

  const openEdit = (instructor: Instructor, focusId?: string) =>
    setEdit({ instructor, serial: ++editSerial.current, ...(focusId ? { focusId } : {}) });

  async function toggleCapability(inst: Instructor, field: CapabilityField, label: string) {
    const key = `${inst.instructor_id}:${field}`;
    const enabled = Boolean(inst[field]);
    // Captain implies all capabilities, as in the edit form.
    const fields: InstructorEdit =
      field === "is_team_captain" && !enabled
        ? { is_team_captain: 1, can_teach_babies: 1, can_teach_adults: 1, can_teach_adapted: 1 }
        : { [field]: enabled ? 0 : 1 };
    setPending((keys) => new Set(keys).add(key));
    try {
      const updated = await api.toggle(inst.instructor_id, fields, shell.operatorName());
      if (updated) {
        replaceRow(updated);
        setError("");
      }
    } catch (e) {
      setError(`Could not update ${label} for ${fullName(inst)}: ${errorText(e)}`);
    } finally {
      setPending((keys) => {
        const next = new Set(keys);
        next.delete(key);
        return next;
      });
    }
  }

  async function toggleStaffing() {
    if (staffing) return setStaffing(null);
    setStaffing({ kind: "loading" });
    const current = session.current;
    try {
      const stats = await api.stats();
      if (session.current === current) setStaffing((s) => (s ? { kind: "ready", stats } : s));
    } catch (e) {
      if (session.current === current) setStaffing((s) => (s ? { kind: "error", message: errorText(e) } : s));
    }
  }

  function exportCsv() {
    // Export what's on screen: respect the active search and incomplete filters.
    const params = new URLSearchParams();
    if (view.incompleteOnly) params.set("needs_update", "true");
    const q = view.query.trim();
    if (q) params.set("q", q);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    shell.download(`/api/instructors/export${suffix}`, `instructors_${new Date().toISOString().slice(0, 10)}.csv`);
  }

  async function startImport(file: File) {
    setError("");
    showStatus(`Analyzing ${file.name}…`, "busy");
    let preview;
    try {
      preview = await api.previewImport(file);
    } catch (e) {
      return showStatus(`Import preview failed: ${errorText(e)}`, "error");
    }
    if (preview.new.length === 0 && preview.changed.length === 0) {
      return showStatus(`No changes — ${file.name} matches the database (${preview.unchanged} instructors checked).`);
    }
    showStatus("");
    setReviewError("");
    setReview(initialReview(preview));
  }

  async function applyReview() {
    if (!review) return;
    const accepted = acceptedPayload(review);
    if (accepted.length === 0) {
      return setReviewError("Nothing selected — tick at least one change to apply, or cancel.");
    }
    setApplying(true);
    try {
      const result = await api.applyImport(review.preview.csv, accepted, shell.operatorName());
      closeReview();
      await refreshList(session.current);
      const when = new Date().toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
      showStatus(`Last import: ${result.created} added, ${result.updated} updated · ${when}`, "", Boolean(result.history_id));
    } catch (e) {
      setReviewError(errorText(e));
    } finally {
      setApplying(false);
    }
  }

  function closeReview() {
    setReview(null);
    setReviewError("");
  }

  async function undo() {
    // Two-click confirm: undo consumes the history entry and cannot be redone.
    if (!undoConfirming) return setUndoConfirming(true);
    setUndoBusy(true);
    try {
      const outcome = await api.undoImport();
      if (!outcome.ok) return showStatus(`Undo failed: ${outcome.error}`, "error");
      await refreshList(session.current);
      const { restored, removed, summary: was } = outcome.result;
      showStatus(`Undo complete — restored ${restored}, removed ${removed} (was: ${was}).`);
    } finally {
      setUndoBusy(false);
      setUndoConfirming(false);
      setImportStatus((s) => ({ ...s, undo: false }));
    }
  }

  const hasFiles = (e: DragEvent) => [...(e.dataTransfer?.types ?? [])].includes("Files");
  const drag = {
    onDragEnter(e: DragEvent<HTMLDialogElement>) {
      if (!hasFiles(e)) return;
      e.preventDefault();
      dragDepth.current += 1;
      setDropping(true);
    },
    onDragOver(e: DragEvent<HTMLDialogElement>) {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
    },
    onDragLeave() {
      dragDepth.current = Math.max(0, dragDepth.current - 1);
      if (dragDepth.current === 0) setDropping(false);
    },
    onDrop(e: DragEvent<HTMLDialogElement>) {
      e.preventDefault();
      dragDepth.current = 0;
      setDropping(false);
      const file = e.dataTransfer?.files?.[0];
      if (!file) return;
      if (!/\.(csv|xlsx|xlsm)$/i.test(file.name)) return showStatus(`"${file.name}" is not a CSV or Excel file.`, "error");
      void startImport(file);
    },
  };

  const toggleSort = (key: SortKey) =>
    setView((v) => (v.sortKey === key ? { ...v, sortDir: v.sortDir === 1 ? -1 : 1 } : { ...v, sortKey: key, sortDir: 1 }));

  const shown = instructors ? visibleInstructors(instructors, view) : [];
  const meta = instructors ? summary(instructors, shown.length) : null;

  return (
    <>
      <Dialog
        id="instructor-editor-modal"
        className={`rankings-editor-modal instructor-editor-modal${dropping ? " instructor-editor-dropping" : ""}`}
        labelledBy="instructor-editor-title"
        open={open}
        onRequestClose={closeEditor}
        {...drag}
      >
        <div className="rankings-editor-header">
          <div>
            <h2 className="rankings-editor-title" id="instructor-editor-title">
              Manage Instructors
            </h2>
            <p className="rankings-editor-subtitle">
              Edit profiles, capabilities, and styles for instructors in the database. Drop a CSV or Excel file here to import.
            </p>
          </div>
          <button className="drawer-close" id="instructor-editor-close" type="button" aria-label="Close instructor editor" onClick={closeEditor}>
            &times;
          </button>
        </div>

        <div className="rankings-editor-toolbar instructor-editor-toolbar">
          <label className="rankings-editor-picker instructor-editor-search-wrap">
            <span>Find instructor</span>
            <input
              id="instructor-editor-search"
              className="rankings-editor-input"
              type="text"
              placeholder="Search by name…"
              autoComplete="off"
              value={view.query}
              onChange={(e) => {
                const query = e.target.value;
                setView((v) => ({ ...v, query }));
              }}
            />
          </label>
          <div className="instructor-editor-toolbar-actions">
            <button
              className={`button button-ghost${view.incompleteOnly ? " button-primary" : ""}`}
              id="instructor-editor-incomplete-toggle"
              type="button"
              onClick={() => setView((v) => ({ ...v, incompleteOnly: !v.incompleteOnly }))}
            >
              Incomplete only
            </button>
            <button
              className={`button button-ghost${staffing ? " button-primary" : ""}`}
              id="instructor-editor-stats-toggle"
              type="button"
              onClick={() => void toggleStaffing()}
            >
              Staffing overview
            </button>
            <input
              ref={fileInput}
              type="file"
              id="instructor-import-file-input"
              aria-label="Instructor import file"
              accept=".csv,.xlsx,.xlsm"
              className="tw:hidden"
              onChange={async (e) => {
                const input = e.currentTarget;
                const file = input.files?.[0];
                if (!file) return;
                input.value = ""; // allow re-selecting the same file
                setImportBusy(true);
                try {
                  await startImport(file);
                } finally {
                  setImportBusy(false);
                }
              }}
            />
            <button
              className="button button-secondary"
              id="instructor-editor-import-btn"
              type="button"
              aria-labelledby="instructor-editor-import-btn instructor-editor-title"
              disabled={importBusy}
              onClick={() => fileInput.current?.click()}
            >
              Import CSV
            </button>
            <button
              className="button button-secondary"
              id="instructor-editor-export-btn"
              type="button"
              aria-labelledby="instructor-editor-export-btn instructor-editor-title"
              onClick={exportCsv}
            >
              Export CSV
            </button>
          </div>
        </div>

        <div className="rankings-editor-meta" id="instructor-editor-meta">
          {loading && !error ? "Loading instructors…" : meta?.counts}
          {!loading && meta?.noCapabilities && <div>{meta.noCapabilities}</div>}
        </div>
        <StaffingOverview state={staffing} />
        <div className={`instructor-editor-solver-hint${solverHint ? "" : " hidden"}`} id="instructor-editor-solver-hint">
          {solverHint}
        </div>
        <div
          className={[
            "instructor-import-status",
            importStatus.text ? "" : "hidden",
            importStatus.kind === "error" ? "instructor-import-status-error" : "",
            importStatus.kind === "busy" ? "instructor-import-status-busy" : "",
          ]
            .filter(Boolean)
            .join(" ")}
          id="instructor-import-status"
        >
          <span id="instructor-import-status-text">{importStatus.text}</span>
          <button
            className={`button button-ghost instructor-import-undo-btn${importStatus.undo ? "" : " hidden"}`}
            id="instructor-import-undo-btn"
            type="button"
            aria-labelledby="instructor-import-undo-btn instructor-editor-title"
            disabled={undoBusy}
            data-confirming={undoConfirming ? "1" : ""}
            onClick={() => void undo()}
          >
            {undoConfirming ? "Confirm undo?" : "Undo"}
          </button>
        </div>
        <ErrorRegion id="instructor-editor-error" message={error} />

        <div className="instructor-editor-table-wrap">
          <table className="results-table instructor-editor-table">
            <thead>
              <tr>
                {(
                  [
                    ["name", "Name"],
                    ["status", "Profile status"],
                  ] as const
                ).map(([key, title]) => (
                  <th
                    key={key}
                    className="instructor-sort-header"
                    data-sort-key={key}
                    role="button"
                    tabIndex={0}
                    onClick={() => toggleSort(key)}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" && e.key !== " ") return;
                      e.preventDefault();
                      toggleSort(key);
                    }}
                  >
                    {title}
                    <span className="instructor-sort-arrow" aria-hidden="true">
                      {view.sortKey === key ? (view.sortDir === 1 ? " ▲" : " ▼") : ""}
                    </span>
                  </th>
                ))}
                <th>Capabilities</th>
                <th>
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody id="instructor-editor-body">
              {instructors && shown.length === 0 && (
                <tr>
                  <td colSpan={4} className="instructor-style-color-editor-empty">
                    {view.query.trim() || view.incompleteOnly ? "No instructors match the current filter." : "No instructors in database."}
                  </td>
                </tr>
              )}
              {shown.map((inst) => {
                const status = profileStatus(inst.profile_source);
                const gapText = gaps(inst);
                const label = rowLabel(inst);
                return (
                  <tr key={inst.instructor_id}>
                    <td className="instructor-editor-name">{label}</td>
                    <td>
                      <span className={`instructor-status-badge ${status.cls}`}>{status.label}</span>
                      {gapText && <div className="instructor-status-gaps">{gapText}</div>}
                    </td>
                    <td>
                      <div className="cap-toggle-wrap">
                        {CAPABILITIES.map(({ field, label: capLabel, cls }) => {
                          if (isQualificationUnset(inst, field)) {
                            // A toggle would have to guess the first answer. Let staff choose Yes or No.
                            return (
                              <button
                                key={field}
                                type="button"
                                className="cap-badge cap-toggle cap-unset"
                                aria-label={`${capLabel} not set for ${fullName(inst)} (${inst.instructor_id}). Choose Yes or No`}
                                title={`Choose Yes or No for ${capLabel}`}
                                onClick={() => openEdit(inst, `instructor-edit-${field.replaceAll("_", "-")}`)}
                              >
                                {`${capLabel} not set`}
                              </button>
                            );
                          }
                          const enabled = Boolean(inst[field]);
                          return (
                            <button
                              key={field}
                              type="button"
                              className={`cap-badge cap-toggle ${cls}${enabled ? "" : " cap-toggle-off"}`}
                              aria-label={`${capLabel} for ${fullName(inst)} (${inst.instructor_id})`}
                              aria-pressed={enabled}
                              title={`Turn ${capLabel} ${enabled ? "off" : "on"}`}
                              disabled={pending.has(`${inst.instructor_id}:${field}`)}
                              onClick={() => void toggleCapability(inst, field, capLabel)}
                            >
                              {capLabel}
                            </button>
                          );
                        })}
                      </div>
                    </td>
                    <td className="tw:text-right!">
                      <button className="button button-ghost tw:px-2.5! tw:py-1! tw:text-[12px]!" aria-label={`Edit ${label}`} onClick={() => openEdit(inst)}>
                        Edit
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="rankings-editor-actions">
          <button className="button button-ghost" id="instructor-editor-cancel" type="button" onClick={closeEditor}>
            Close
          </button>
        </div>
      </Dialog>

      <EditForm
        request={edit}
        colors={colors}
        styles={styles}
        gaps={gaps}
        api={api}
        shell={shell}
        onClose={() => setEdit(null)}
        onSaved={(updated) => {
          if (updated) replaceRow(updated);
          setEdit(null);
        }}
      />

      <ImportReview
        state={review}
        error={reviewError}
        applying={applying}
        colors={colors}
        styles={styles}
        onChange={(update) => setReview((s) => (s ? update(s) : s))}
        onApply={() => void applyReview()}
        onClose={closeReview}
      />
    </>
  );
}
