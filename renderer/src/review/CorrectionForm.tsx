import { useRef, useState, type ReactNode } from "react";
import type { Action, Workspace } from "../api/generated";
import { plural } from "../import/issues";
import { slotList } from "../slots/slots";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import type { ReviewContext } from "./BookingDetails";
import styles from "./changes.module.css";
import { swimmerName } from "./reviewData";

type FieldName = NonNullable<Action["field"]>;
type Reach = "here" | "selected" | "matched" | "import";

export interface CorrectionDraft {
  field: FieldName;
  value: string;
  /** Teaching history is one earlier instructor, or nothing. */
  history: "one" | "none";
  instructor: string;
  term: string;
  lessons: string;
  reach: Reach;
  missing: boolean;
}

/** One booking of this swimmer in one slot. A slot stores one set of details for each swimmer. */
interface Occurrence { slot: number; booking: string; matched: boolean; finalized: boolean }

export function occurrences(report: Workspace, swimmer: string): Occurrence[] {
  return report.slots.flatMap((slot) => {
    const booking = Object.entries(slot.membership ?? {}).find(([, ids]) => ids.includes(swimmer))?.[0];
    return booking ? [{ slot: slot.index, booking, matched: slot.exported, finalized: slot.exported && slot.finalized }] : [];
  });
}

function reaches({ report, record, selected }: ReviewContext, swimmer: string) {
  const all = occurrences(report, swimmer);
  const matched = all.filter((item) => item.matched);
  const chosen = matched.filter(({ booking }) => selected.has(booking));
  const here = all.filter(({ slot }) => slot === record.slot.index);
  return ([
    ["import", all, `Every slot in this import (${all.length})`],
    ["matched", matched, `Every matched slot (${matched.length})`],
    ["selected", chosen, `Selected bookings (${chosen.length})`],
    ["here", here, "This slot only"],
  ] as const).filter(([reach, items]) => items.length > 0 && !(reach === "matched" && matched.length === all.length) && !(reach !== "here" && all.length === 1));
}

export function newCorrection(context: ReviewContext, swimmer: string): CorrectionDraft {
  const known = context.record.swimmers.get(swimmer);
  return {
    // Only a recorded date is filled in. An unknown one stays empty.
    field: "dob", value: known?.dob ?? "", history: "one", instructor: "", term: "", lessons: "",
    // The details describe one person, so a correction starts with every date.
    reach: reaches(context, swimmer)[0]?.[0] ?? "here", missing: false,
  };
}

const today = () => {
  const now = new Date();
  return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
};

function problem(draft: CorrectionDraft): string | undefined {
  const { field, value } = draft;
  if (field === "dob") return !/^\d{4}-\d{2}-\d{2}$/.test(value) || value < "1900-01-01" || value > today() ? "Enter a full date from 1900 to today." : undefined;
  if (field === "age") return !value.trim() || !(Number(value) >= 0 && Number(value) <= 100) ? "Enter years from 0 to 100." : undefined;
  if (field !== "history") return value ? undefined : "Choose a value.";
  if (draft.history === "none") return undefined;
  if (!draft.instructor) return "Choose the earlier instructor.";
  if (!draft.term.trim() || draft.term.includes(",")) return "Enter the term without a comma.";
  return /^[1-9]\d{0,3}$/.test(draft.lessons.trim()) ? undefined : "Enter a whole number of lessons.";
}

export function correction(context: ReviewContext, swimmer: string, draft: CorrectionDraft): Omit<Action, "version"> {
  const items = reaches(context, swimmer).find(([reach]) => reach === draft.reach)?.[1] ?? [];
  return {
    action: "correct", swimmer, field: draft.field, missing: draft.missing && items.length > 1,
    scope: Object.fromEntries(items.map(({ slot, booking }) => [String(slot), [booking]])),
    value: draft.field !== "history" ? draft.value.trim()
      : draft.history === "none" ? "" : [draft.instructor, draft.term.trim(), draft.lessons.trim()].join(","),
  };
}

const NAMES: readonly (readonly [FieldName, string])[] = [
  ["dob", "Birth date"], ["age", "Age, when no birth date is known"], ["has_special_needs", "Adapted needs"],
  ["swimmer_type_id", "Personality"], ["history", "Teaching history"],
];

/** Change one detail of one swimmer. Nothing is sent until the preview is asked for. */
export function CorrectionForm({ context, swimmer, draft, onDraft, onPreview, onClose, busy, failure }: {
  context: ReviewContext;
  swimmer: string;
  draft: CorrectionDraft;
  onDraft: (draft: CorrectionDraft) => void;
  onPreview: () => void;
  onClose: () => void;
  busy: boolean;
  failure: ReactNode;
}) {
  const { report, record, instructor } = context;
  const [checked, setChecked] = useState(false);
  const date = useRef<HTMLInputElement>(null);
  const known = record.swimmers.get(swimmer);
  const options = reaches(context, swimmer);
  const items = options.find(([reach]) => reach === draft.reach)?.[1] ?? [];
  const finalized = items.filter((item) => item.finalized).map(({ slot }) => slot);
  const error = checked ? problem(draft) : undefined;
  const set = (change: Partial<CorrectionDraft>) => onDraft({ ...draft, ...change });

  function choose(field: FieldName) {
    setChecked(false);
    const saved: Partial<Record<FieldName, string>> = {
      dob: known?.dob ?? "",
      has_special_needs: known?.adapted === "required" ? "1" : known?.adapted === "none" ? "0" : "",
      swimmer_type_id: report.types.find(({ name }) => name === known?.personality)?.id ?? "",
    };
    onDraft({ ...draft, field, value: saved[field] ?? "" });
  }

  function preview() {
    setChecked(true);
    // An unfinished date reads as empty, which must not pass for a cleared one.
    if (problem(draft) || date.current?.validity?.badInput) return;
    onPreview();
  }

  const wait = busy ? "Wait for the preview." : undefined;
  return (
    <Dialog
      title={`Correct details for ${swimmerName(record, swimmer)}`}
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <Button unavailable={wait} onClick={onClose}>Cancel</Button>
          <Button variant="primary" unavailable={wait} onClick={preview}>{busy ? "Checking…" : "Preview correction"}</Button>
        </>
      }
    >
      <Field label="Detail">
        {(control) => (
          <select {...control} data-autofocus="" value={draft.field} onChange={(event) => choose(event.target.value as FieldName)}>
            {NAMES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        )}
      </Field>
      {draft.field === "dob" && (
        <Field label="Birth date" error={error}>
          {(control) => (
            <input {...control} ref={date} type="date" min="1900-01-01" max={today()} value={draft.value} onChange={(event) => set({ value: event.target.value })} />
          )}
        </Field>
      )}
      {draft.field === "age" && (
        <>
          <Field label="Age in years" error={error}>
            {(control) => <input {...control} type="number" min="0" max="100" step="any" value={draft.value} onChange={(event) => set({ value: event.target.value })} />}
          </Field>
          <p>This replaces the birth date. The same age is used on every lesson date, and no birth date is worked out from it.</p>
        </>
      )}
      {draft.field === "has_special_needs" && (
        <Field label="Adapted-qualified instructor" error={error}>
          {(control) => (
            <select {...control} value={draft.value} onChange={(event) => set({ value: event.target.value })}>
              <option value="" disabled>Unknown</option>
              <option value="1">Required</option>
              <option value="0">Not required</option>
            </select>
          )}
        </Field>
      )}
      {draft.field === "swimmer_type_id" && (
        <Field label="Personality" error={error}>
          {(control) => (
            <select {...control} value={draft.value} onChange={(event) => set({ value: event.target.value })}>
              <option value="" disabled>Not assessed</option>
              {report.types.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          )}
        </Field>
      )}
      {draft.field === "history" && (
        <>
          <Field label="New history">
            {(control) => (
              <select {...control} value={draft.history} onChange={(event) => set({ history: event.target.value as CorrectionDraft["history"] })}>
                <option value="one">One earlier instructor</option>
                <option value="none">No history</option>
              </select>
            )}
          </Field>
          {draft.history === "one" && (
            <>
              <Field label="Earlier instructor">
                {(control) => (
                  <select {...control} value={draft.instructor} onChange={(event) => set({ instructor: event.target.value })}>
                    <option value="" disabled>Choose an instructor</option>
                    {[...new Set([...report.pool, ...(known?.history.records.map(({ instructor_id }) => instructor_id) ?? [])])]
                      .map((id) => <option key={id} value={id}>{instructor(id)}</option>)}
                  </select>
                )}
              </Field>
              <Field label="Term">
                {(control) => <input {...control} type="text" value={draft.term} onChange={(event) => set({ term: event.target.value })} />}
              </Field>
              <Field label="Lessons taught" error={error}>
                {(control) => <input {...control} type="number" min="1" step="1" value={draft.lessons} onChange={(event) => set({ lessons: event.target.value })} />}
              </Field>
            </>
          )}
          <p>This replaces all history used for this swimmer in these results. Saved history does not change.</p>
        </>
      )}
      {options.length > 1 && (
        <Field label="Apply to">
          {(control) => (
            <select {...control} value={draft.reach} onChange={(event) => set({ reach: event.target.value as Reach })}>
              {options.map(([reach, , label]) => <option key={reach} value={reach}>{label}</option>)}
            </select>
          )}
        </Field>
      )}
      {items.length > 1 && (
        <label className={styles.check}>
          <input type="checkbox" checked={draft.missing} onChange={(event) => set({ missing: event.target.checked })} />
          Only where this detail is missing
        </label>
      )}
      {finalized.length > 0 && (
        <p>{slotList(finalized).replace(/^s/, "S")} {finalized.length > 1 ? "are finalized and keep their" : "is finalized and keeps its"} details. {plural(items.length - finalized.length, "slot")} can change.</p>
      )}
      {failure}
    </Dialog>
  );
}
