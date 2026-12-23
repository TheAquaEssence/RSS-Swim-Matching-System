import { useState } from "react";
import type { StaffReview, Workspace } from "../api/generated";
import { Button } from "../ui/Button";
import { Card } from "../ui/Page";
import { ChangeDialog } from "./ChangeDialog";
import { useDraft, useRefreshSources } from "./context";
import styles from "./import.module.css";
import { useApply } from "./ImportChecks";
import { editable, plural } from "./issues";

const FIELDS: Record<string, string> = {
  first_name: "First name", last_name: "Last name", primary_color_id: "Primary colour",
  secondary_color_id: "Secondary colour", primary_style_id: "Primary style", secondary_style_id: "Secondary style",
  can_teach_babies: "Teaches babies", can_teach_adults: "Teaches adults", can_teach_adapted: "Teaches adapted",
};
const fieldName = (field: string) => FIELDS[field] ?? field;
const PAGE = 12;

type Choice = "stored" | "incoming";
type Conflict = StaffReview["conflicts"][number];

function shown(entry: Conflict, side: Choice) {
  if (entry.field.startsWith("can_teach")) return entry[side] === "1" ? "Yes" : "No";
  return entry.labels[side === "stored" ? 0 : 1] || entry[side];
}

/** Disagreements between the instructor file and saved profiles. Nothing is saved without its own confirmation. */
export function ProfileReview({ report }: { report: Workspace }) {
  const [chosen, setChosen] = useState<Record<string, Choice>>({});
  const [open, setOpen] = useState<"apply" | "save" | null>(null);
  const [all, setAll] = useState(false);
  const apply = useApply(report);
  const refresh = useRefreshSources();
  const review = report.staff_review ?? [];
  const conflicts = review.flatMap(item => item.conflicts.map(entry => ({
    key: `${item.instructor_id}/${entry.field}`, id: item.instructor_id, name: item.name || `Instructor ${item.instructor_id}`, entry,
  })));
  // A checked choice stops being a draft once the import uses it.
  const pending = conflicts.filter(({ key, entry }) => chosen[key] && chosen[key] !== entry.choice);
  const undecided = conflicts.filter(({ key, entry }) => !entry.choice && !chosen[key]);
  const filled = review.flatMap(item => Object.keys(item.filled).map(field => ({ item, field })));
  const incoming = conflicts.filter(({ entry }) => entry.choice === "incoming");
  const missing = review.filter(item => item.missing.length);
  const canChange = editable(report);
  useDraft("profiles", pending.length > 0);
  if (!conflicts.length && !filled.length && !missing.length) return null;

  const choose = (entries: typeof conflicts, choice: Choice) =>
    setChosen(now => ({ ...now, ...Object.fromEntries(entries.map(({ key }) => [key, choice])) }));
  const profiles: Record<string, Record<string, Choice>> = {};
  for (const { key, id, entry } of pending) (profiles[id] ??= {})[entry.field] = chosen[key]!;
  const saving = filled.length + incoming.length;

  return (
    <Card>
      <div className={styles.cardHeader}>
        <h2>Instructor profiles</h2>
        {canChange && (
          <div className={styles.actions}>
            {undecided.length > 1 && (
              <>
                <Button onClick={() => choose(undecided, "stored")}>Choose saved for {undecided.length}</Button>
                <Button onClick={() => choose(undecided, "incoming")}>Choose file for {undecided.length}</Button>
              </>
            )}
            {!!pending.length && <Button onClick={() => setOpen("apply")}>Apply {plural(pending.length, "choice")}…</Button>}
            {!!saving && report.saved && !pending.length && (
              <Button onClick={() => setOpen("save")}>Save {plural(saving, "file value")}…</Button>
            )}
          </div>
        )}
      </div>
      {!!conflicts.length && (
        <>
          {conflicts.some(({ entry }) => !entry.choice) && <p>The file and saved profiles disagree. Until you choose, a disputed teaching permission counts as No and other fields use the saved value.</p>}
          <div className={styles.scroll}>
            <table className={styles.table}>
              <thead><tr>{["Instructor", "Detail", "Used now", "Choice"].map(text => <th key={text} scope="col">{text}</th>)}</tr></thead>
              <tbody>
                {(all ? conflicts : conflicts.slice(0, PAGE)).map(({ key, id, name, entry }) => (
                  <tr key={key}>
                    <th scope="row">{name}<span className={styles.note}>{id}</span></th>
                    <td>{fieldName(entry.field)}</td>
                    <td>{entry.field.startsWith("can_teach") ? (entry.applied === "1" ? "Yes" : "No")
                      : shown(entry, entry.applied === entry.incoming ? "incoming" : "stored")}</td>
                    <td>
                      <select
                        aria-label={`${fieldName(entry.field)} for ${name}`}
                        value={chosen[key] ?? entry.choice}
                        disabled={!canChange}
                        onChange={(event) => choose([{ key, id, name, entry }], event.target.value as Choice)}
                      >
                        <option value="" disabled>Not decided</option>
                        <option value="stored">Saved: {shown(entry, "stored")}</option>
                        <option value="incoming">File: {shown(entry, "incoming")}</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!all && conflicts.length > PAGE && <Button variant="link" onClick={() => setAll(true)}>Show {conflicts.length - PAGE} more</Button>}
        </>
      )}
      {!!filled.length && (
        <details>
          <summary>{plural(filled.length, "blank profile value")} filled from the file for this import</summary>
          <ul className={styles.notes}>
            {review.filter(item => Object.keys(item.filled).length).map(item => (
              <li key={item.instructor_id}>{item.name} {item.instructor_id}: {Object.keys(item.filled).map(fieldName).join(", ")}</li>
            ))}
          </ul>
        </details>
      )}
      {!!missing.length && (
        <details>
          <summary>{plural(missing.length, "incomplete profile")}</summary>
          <p>These instructors stay available for bookings whose needed permissions are confirmed.</p>
          <ul className={styles.notes}>
            {missing.map(item => <li key={item.instructor_id}>{item.name} {item.instructor_id}: {item.missing.map(fieldName).join(", ")} unknown</li>)}
          </ul>
        </details>
      )}
      {open === "apply" && (
        <ChangeDialog title="Apply profile choices" confirm={`Apply ${plural(pending.length, "choice")}`} onClose={() => setOpen(null)}
          onConfirm={async () => { await apply({ profiles }, `${plural(pending.length, "profile choice")} applied to this import.`); setChosen({}); }}>
          <p>The choices apply to this import. Saved profiles do not change.</p>
        </ChangeDialog>
      )}
      {open === "save" && (
        <ChangeDialog title="Save file values to instructor profiles" confirm={`Save ${plural(saving, "value")}`} onClose={() => setOpen(null)}
          onConfirm={async () => { await apply({ save_profiles: true }, `${plural(saving, "file value")} saved.`); await refresh(); }}>
          <p>This updates the saved profiles with the filled blanks and the file values you chose. Undo it from Manage Instructors in the original app.</p>
        </ChangeDialog>
      )}
    </Card>
  );
}
