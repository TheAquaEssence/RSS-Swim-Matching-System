import { useState } from "react";
import type { Edit, Relationship } from "../api/generated";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { ChangeDialog } from "./ChangeDialog";
import { useDraft } from "./context";
import styles from "./import.module.css";
import { plural } from "./issues";

const PAGE = 20;
type Draft = { action: Relationship["action"]; count: string };

const keyOf = (row: Pick<Relationship, "swimmer_id" | "instructor_id" | "session">) =>
  JSON.stringify([row.swimmer_id, row.instructor_id, row.session]);
const whole = (count: string) => /^\d{1,6}$/.test(count.trim()) && Number(count) > 0;

function status(row: Relationship) {
  if (row.action === "exclude") return "Left out of this run";
  if (row.action === "count") return `${row.count} lessons reported by staff`;
  if (row.state === "counted") return "Counted";
  return row.state === "link" ? "Enrollment link only, not counted" : "Not verified, not counted";
}

function AddLessons({ onApply, onClose, changesImport }: {
  onApply: (edits: Edit[]) => Promise<unknown>; onClose: () => void; changesImport: boolean;
}) {
  const [values, setValues] = useState({ swimmer_id: "", instructor_id: "", session: "", count: "" });
  const ids = /^\d+$/.test(values.swimmer_id.trim()) && /^\d+$/.test(values.instructor_id.trim());
  const problem = !ids ? "Enter the swimmer and instructor IDs as numbers."
    : !values.session.trim() ? "Enter the term." : !whole(values.count) ? "Enter a whole number of lessons." : undefined;
  return (
    <ChangeDialog title="Add past lessons" confirm="Add for this run" unavailable={problem} changesImport={changesImport}
      onConfirm={() => onApply([{ ...values, action: "count" }])} onClose={onClose}>
      <p>Enter lessons already taught. Never enter a proposed assignment.</p>
      {([["swimmer_id", "Swimmer ID"], ["instructor_id", "Instructor ID"], ["session", "Term"], ["count", "Lessons"]] as const).map(([key, label]) => (
        <Field key={key} label={label}>
          {(control) => (
            <input {...control} value={values[key]} inputMode={key === "session" ? "text" : "numeric"}
              onChange={(event) => setValues({ ...values, [key]: event.target.value })} />
          )}
        </Field>
      ))}
    </ChangeDialog>
  );
}

/** Correct what one run uses. Saved history changes only through its own update. */
export function RelationshipEditor({ rows, readOnly, changesImport, onApply }: {
  rows: readonly Relationship[];
  readOnly: boolean;
  changesImport: boolean;
  onApply: (edits: Edit[]) => Promise<unknown>;
}) {
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [open, setOpen] = useState<"apply" | "add" | null>(null);
  const [all, setAll] = useState(false);
  const draftOf = (row: Relationship): Draft => drafts[keyOf(row)] ?? { action: row.action, count: row.count };
  const changed = rows.filter((row) => {
    const { action, count } = draftOf(row);
    return action !== row.action || (action === "count" && count.trim() !== row.count);
  });
  const invalid = changed.some((row) => draftOf(row).action === "count" && !whole(draftOf(row).count));
  useDraft("relationships", changed.length > 0);

  const edits = changed.map((row): Edit => {
    const { action, count } = draftOf(row);
    return { swimmer_id: row.swimmer_id, instructor_id: row.instructor_id, session: row.session,
      action: action || "reset", ...(action === "count" ? { count: count.trim() } : {}) };
  });
  return (
    <>
      {!readOnly && (
        <div className={styles.actions}>
          <Button onClick={() => setOpen("add")}>Add past lessons…</Button>
          {!!changed.length && (
            <>
              <Button onClick={() => setDrafts({})}>Discard {plural(changed.length, "change")}</Button>
              <Button variant="primary" unavailable={invalid ? "Enter whole numbers of lessons." : undefined} onClick={() => setOpen("apply")}>
                Apply {plural(changed.length, "change")}…
              </Button>
            </>
          )}
        </div>
      )}
      {rows.length ? (
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead><tr>{["Swimmer", "Instructor", "Term", "Evidence", "Use in this run", ...(readOnly ? [] : ["Change"])].map(text => <th key={text} scope="col">{text}</th>)}</tr></thead>
            <tbody>
              {(all ? rows : rows.slice(0, PAGE)).map((row) => {
                const draft = draftOf(row);
                const label = `swimmer ${row.swimmer_id}, instructor ${row.instructor_id}, ${row.session}`;
                const set = (next: Partial<Draft>) => setDrafts({ ...drafts, [keyOf(row)]: { ...draft, ...next } });
                return (
                  <tr key={keyOf(row)}>
                    <th scope="row">{row.swimmer_id}</th>
                    <td>{row.instructor_id}</td>
                    <td>{row.session}</td>
                    <td>{row.evidence}{row.linked && row.state === "counted" && <span className={styles.note}>Also has an enrollment link</span>}</td>
                    <td>{status(row)}</td>
                    {!readOnly && (
                      <td>
                        <span className={styles.inline}>
                          <select aria-label={`Use for ${label}`} value={draft.action}
                            onChange={(event) => set({ action: event.target.value as Draft["action"] })}>
                            <option value="">As recorded</option>
                            <option value="count">Use a lesson count</option>
                            <option value="exclude">Leave out</option>
                          </select>
                          {draft.action === "count" && (
                            <input className={styles.count} inputMode="numeric" aria-label={`Lessons for ${label}`} value={draft.count}
                              aria-invalid={!whole(draft.count) || undefined} onChange={(event) => set({ count: event.target.value })} />
                          )}
                        </span>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <p>No past lessons or enrollment links were found for these swimmers.</p>}
      {!all && rows.length > PAGE && <Button variant="link" onClick={() => setAll(true)}>Show {rows.length - PAGE} more</Button>}
      {open === "apply" && (
        <ChangeDialog title="Apply history changes" confirm={`Apply ${plural(edits.length, "change")}`} changesImport={changesImport}
          onConfirm={async () => { await onApply(edits); setDrafts({}); }} onClose={() => setOpen(null)}>
          <p>The changes apply to this run. Saved history does not change.</p>
        </ChangeDialog>
      )}
      {open === "add" && <AddLessons onApply={onApply} changesImport={changesImport} onClose={() => setOpen(null)} />}
    </>
  );
}
