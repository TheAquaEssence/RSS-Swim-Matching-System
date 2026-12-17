import { useEffect, useRef, type ReactNode } from "react";
import type { AcceptedImport, ChangedImportRow, ImportPreview, ReferenceOption } from "../api/instructors";
import { Dialog, ErrorRegion } from "../components/Dialog";
import { capabilityBadges, IMPORT_FIELD_LABELS, importValueLabel } from "./profile";

/** Everything starts accepted: new rows wholesale, changed rows per field. */
export interface ReviewState {
  preview: ImportPreview;
  acceptedNew: ReadonlySet<string>;
  acceptedFields: ReadonlyMap<string, ReadonlySet<string>>;
  query: string;
  sectionsOpen: Record<SectionKey, boolean>;
}

type SectionKey = "changed" | "new" | "missing";

const allFields = (entry: ChangedImportRow) => entry.changes.map((c) => c.field);

export function initialReview(preview: ImportPreview): ReviewState {
  return {
    preview,
    acceptedNew: new Set(preview.new.map((r) => r.instructor_id)),
    acceptedFields: new Map(preview.changed.map((e) => [e.instructor_id, new Set(allFields(e))])),
    query: "",
    sectionsOpen: { changed: true, new: true, missing: false },
  };
}

export function setAll(state: ReviewState, accepted: boolean): ReviewState {
  return {
    ...state,
    acceptedNew: new Set(accepted ? state.preview.new.map((r) => r.instructor_id) : []),
    acceptedFields: new Map(state.preview.changed.map((e) => [e.instructor_id, new Set(accepted ? allFields(e) : [])])),
  };
}

export function selectedCount(state: ReviewState): number {
  let count = state.acceptedNew.size;
  state.acceptedFields.forEach((fields) => {
    if (fields.size > 0) count += 1;
  });
  return count;
}

/** The accepted_ids payload, in the old editor's order: new rows, then changed rows. */
export function acceptedPayload(state: ReviewState): AcceptedImport[] {
  const accepted: AcceptedImport[] = [];
  state.preview.new.forEach((r) => {
    if (state.acceptedNew.has(r.instructor_id)) accepted.push({ instructor_id: r.instructor_id });
  });
  state.preview.changed.forEach((e) => {
    const fields = state.acceptedFields.get(e.instructor_id);
    if (fields?.size) accepted.push({ instructor_id: e.instructor_id, fields: [...fields] });
  });
  return accepted;
}

export function reviewMeta(state: ReviewState): string {
  const { preview } = state;
  const parts = [`${preview.new.length} new`, `${preview.changed.length} changed`, `${preview.unchanged} unchanged`];
  if (preview.missing_from_csv.length) parts.push(`${preview.missing_from_csv.length} in database but not in CSV (kept as-is)`);
  return `${parts.join(" · ")} · ${selectedCount(state)} selected`;
}

interface Props {
  state: ReviewState | null;
  error: string;
  applying: boolean;
  colors: ReferenceOption[];
  styles: ReferenceOption[];
  onChange(update: (state: ReviewState) => ReviewState): void;
  onApply(): void;
  onClose(): void;
}

export function ImportReview({ state, error, applying, colors, styles, onChange, onApply, onClose }: Props) {
  return (
    <Dialog
      id="instructor-import-review-modal"
      className="rankings-editor-modal instructor-import-review-modal"
      labelledBy="instructor-import-review-title"
      open={state !== null}
      onRequestClose={onClose}
    >
      <div className="rankings-editor-header">
        <div>
          <h3 className="rankings-editor-title" id="instructor-import-review-title">
            Review import
          </h3>
          <p className="rankings-editor-subtitle" id="instructor-import-review-subtitle">
            Choose which changes to apply. Nothing is saved until you confirm.
          </p>
        </div>
        <button className="drawer-close" id="instructor-import-review-close" type="button" aria-label="Close import review" onClick={onClose}>
          &times;
        </button>
      </div>

      <div className="rankings-editor-meta" id="instructor-import-review-meta">
        {state ? reviewMeta(state) : ""}
      </div>
      <ErrorRegion id="instructor-import-review-error" message={error} />

      <div className="instructor-import-review-toolbar">
        <input
          id="instructor-import-review-search"
          aria-label="Filter by name or ID"
          className="rankings-editor-input instructor-import-review-search"
          type="text"
          placeholder="Filter by name or ID…"
          autoComplete="off"
          value={state?.query ?? ""}
          onChange={(e) => {
            const query = e.target.value;
            onChange((s) => ({ ...s, query }));
          }}
        />
        <button className="button button-ghost" id="instructor-import-accept-all" type="button" onClick={() => onChange((s) => setAll(s, true))}>
          Accept all
        </button>
        <button className="button button-ghost" id="instructor-import-skip-all" type="button" onClick={() => onChange((s) => setAll(s, false))}>
          Skip all
        </button>
      </div>

      <div className="instructor-import-review-list" id="instructor-import-review-list">
        {state && <ReviewList state={state} colors={colors} styles={styles} onChange={onChange} />}
      </div>

      <div className="rankings-editor-actions">
        <button className="button button-ghost" id="instructor-import-review-cancel" type="button" onClick={onClose}>
          Cancel
        </button>
        <button className="button button-primary" id="instructor-import-review-apply" type="button" disabled={applying} onClick={onApply}>
          Apply selected
        </button>
      </div>
    </Dialog>
  );
}

function ReviewList({
  state,
  colors,
  styles,
  onChange,
}: {
  state: ReviewState;
  colors: ReferenceOption[];
  styles: ReferenceOption[];
  onChange: Props["onChange"];
}) {
  const { preview } = state;
  const q = state.query.trim().toLowerCase();
  const matches = (name: string, id: string) => !q || name.toLowerCase().includes(q) || id.includes(q);
  const label = (field: string, value: string | number | null) => importValueLabel(field, value, colors, styles);

  const changedVisible = preview.changed.filter((e) => matches(e.current_name || e.name, e.instructor_id));
  const newVisible = preview.new.filter((r) => matches(`${r.first_name} ${r.last_name}`, r.instructor_id));
  const missingVisible = preview.missing_from_csv.filter((m) => matches(m.name, m.instructor_id));

  const toggleSection = (key: SectionKey, open: boolean) =>
    onChange((s) => ({ ...s, sectionsOpen: { ...s.sectionsOpen, [key]: open } }));

  const setFields = (id: string, fields: Set<string>) =>
    onChange((s) => ({ ...s, acceptedFields: new Map(s.acceptedFields).set(id, fields) }));

  return (
    <>
      {preview.changed.length > 0 && (
        <Section sectionKey="changed" title="Changed" shown={changedVisible.length} total={preview.changed.length} state={state} onToggle={toggleSection}>
          {changedVisible.map((entry) => {
            const id = entry.instructor_id;
            const fields = allFields(entry);
            const selected = state.acceptedFields.get(id) ?? new Set<string>();
            return (
              <RowShell
                key={id}
                id={id}
                name={entry.current_name || entry.name || `Instructor ${id}`}
                badge="Changed"
                badgeCls="instructor-status-partial"
                checked={selected.size === fields.length && fields.length > 0}
                indeterminate={selected.size > 0 && selected.size < fields.length}
                skipped={selected.size === 0}
                onCheck={(checked) => setFields(id, new Set(checked ? fields : []))}
              >
                <ul className="instructor-import-changes">
                  {entry.changes.map((change) => {
                    const on = selected.has(change.field);
                    return (
                      <li key={change.field} className={on ? undefined : "instructor-import-change-skipped"}>
                        <label className="instructor-import-change-label">
                          <input
                            type="checkbox"
                            className="instructor-import-field-checkbox"
                            checked={on}
                            onChange={(e) => {
                              const next = new Set(selected);
                              if (e.target.checked) next.add(change.field);
                              else next.delete(change.field);
                              setFields(id, next);
                            }}
                          />
                          <span className="instructor-import-change-field">{`${IMPORT_FIELD_LABELS[change.field] ?? change.field}: `}</span>
                          <span className="instructor-import-change-old">{label(change.field, change.old)}</span>
                          <span className="instructor-import-change-arrow">{" → "}</span>
                          <span className="instructor-import-change-new">{label(change.field, change.new)}</span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              </RowShell>
            );
          })}
        </Section>
      )}

      {preview.new.length > 0 && (
        <Section sectionKey="new" title="New" shown={newVisible.length} total={preview.new.length} state={state} onToggle={toggleSection}>
          {newVisible.map((row) => {
            const id = row.instructor_id;
            const checked = state.acceptedNew.has(id);
            const badges = capabilityBadges(row);
            return (
              <RowShell
                key={id}
                id={id}
                name={[row.first_name, row.last_name].filter(Boolean).join(" ") || `Instructor ${id}`}
                badge="New"
                badgeCls="instructor-status-complete"
                checked={checked}
                indeterminate={false}
                skipped={!checked}
                onCheck={(on) =>
                  onChange((s) => {
                    const next = new Set(s.acceptedNew);
                    if (on) next.add(id);
                    else next.delete(id);
                    return { ...s, acceptedNew: next };
                  })
                }
              >
                <div>
                  {badges.length === 0 ? (
                    <span className="tw:text-[12px] tw:text-(--muted)">None</span>
                  ) : (
                    badges.map((b) => (
                      <span key={b.label} className={`cap-badge ${b.cls}`}>
                        {b.label}
                      </span>
                    ))
                  )}
                </div>
                <ul className="instructor-import-changes">
                  {(["primary_color_id", "secondary_color_id", "primary_style_id", "secondary_style_id"] as const).map((field) => (
                    <li key={field}>
                      <span className="instructor-import-change-field">{`${IMPORT_FIELD_LABELS[field]}: `}</span>
                      <span className="instructor-import-change-new">{label(field, row[field])}</span>
                    </li>
                  ))}
                </ul>
              </RowShell>
            );
          })}
        </Section>
      )}

      {preview.missing_from_csv.length > 0 && (
        <Section
          sectionKey="missing"
          title="In database but not in file — kept unchanged"
          shown={missingVisible.length}
          total={preview.missing_from_csv.length}
          state={state}
          onToggle={toggleSection}
        >
          {missingVisible.map((m) => (
            <div className="instructor-import-row instructor-import-row-missing" key={m.instructor_id}>
              <span className="instructor-editor-name">{m.name || `Instructor ${m.instructor_id}`}</span>
              <span className="instructor-import-row-id">{`ID: ${m.instructor_id}`}</span>
            </div>
          ))}
        </Section>
      )}

      {q && changedVisible.length === 0 && newVisible.length === 0 && missingVisible.length === 0 && (
        <div className="instructor-import-review-empty">No instructors match the filter.</div>
      )}

      {preview.warnings.length > 0 && (
        <div className="instructor-import-warnings">
          <div>{`${preview.warnings.length} warning(s) from the CSV:`}</div>
          <ul>
            {preview.warnings.slice(0, 20).map((w, index) => (
              <li key={index}>{w}</li>
            ))}
            {preview.warnings.length > 20 && <li>{`…and ${preview.warnings.length - 20} more`}</li>}
          </ul>
        </div>
      )}
    </>
  );
}

function Section({
  sectionKey,
  title,
  shown,
  total,
  state,
  onToggle,
  children,
}: {
  sectionKey: SectionKey;
  title: string;
  shown: number;
  total: number;
  state: ReviewState;
  onToggle(key: SectionKey, open: boolean): void;
  children: ReactNode;
}) {
  return (
    <details
      className="instructor-import-section"
      open={state.sectionsOpen[sectionKey] !== false}
      onToggle={(e) => onToggle(sectionKey, e.currentTarget.open)}
    >
      <summary className="instructor-import-section-summary">{shown === total ? `${title} (${total})` : `${title} (${shown} of ${total})`}</summary>
      {children}
    </details>
  );
}

function RowShell({
  id,
  name,
  badge,
  badgeCls,
  checked,
  indeterminate,
  skipped,
  onCheck,
  children,
}: {
  id: string;
  name: string;
  badge: string;
  badgeCls: string;
  checked: boolean;
  indeterminate: boolean;
  skipped: boolean;
  onCheck(checked: boolean): void;
  children: ReactNode;
}) {
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (box.current) box.current.indeterminate = indeterminate;
  }, [indeterminate]);
  return (
    <div className={`instructor-import-row${skipped ? " instructor-import-row-skipped" : ""}`}>
      <div className="instructor-import-row-body">
        <label className="instructor-import-row-header">
          <input ref={box} type="checkbox" checked={checked} onChange={(e) => onCheck(e.target.checked)} />
          <span className="instructor-editor-name">{name}</span>
          <span className={`instructor-status-badge ${badgeCls}`}>{badge}</span>
          <span className="instructor-import-row-id">{`ID: ${id}`}</span>
        </label>
        {children}
      </div>
    </div>
  );
}
