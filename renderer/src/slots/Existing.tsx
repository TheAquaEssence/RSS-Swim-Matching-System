import { useId, useState } from "react";
import type { Existing } from "../api/generated";
import { plural } from "../import/issues";
import type { Answers, Choice } from "../state/workflow";
import { Button } from "../ui/Button";
import { rivals } from "./slots";
import styles from "./slots.module.css";

const PAGE = 6;
const OPTIONS = [["keep", "Keep"], ["reassign", "Reassign"]] as const;

/** Ask Keep or Reassign for one slot, with an answer for each booking when they differ. Nothing is chosen in advance. */
export function ExistingAssignments({ title, existing, answers, conflicts = {}, linked = {}, names = {}, staff, pairs = [], locked, onAnswer }: {
  title: string;
  existing: readonly Existing[];
  answers: Answers;
  /** The service's reason a booking cannot keep its instructor, from the last check. */
  conflicts?: Readonly<Record<string, string>>;
  linked?: Readonly<Record<string, readonly string[]>>;
  names?: Readonly<Record<string, string>>;
  /** Names for source records that hold only an instructor ID. */
  staff?: (id: string) => string;
  pairs?: readonly string[];
  locked: boolean;
  onAnswer: (answers: Answers) => void;
}) {
  const [all, setAll] = useState(false);
  const group = useId();
  const answerAll = (choice: Choice, rows = existing) => onAnswer(Object.fromEntries(rows.map(({ class_id }) => [class_id, choice])));
  const urgent = ({ class_id }: Existing) => Number(answers[class_id] === "keep" && !!(conflicts[class_id] || rivals(existing, answers, class_id).length));
  const rows = [...existing].sort((a, b) => urgent(b) - urgent(a));
  // Two bookings that want the same instructor need a decision, so only the other conflicts have one action.
  const unable = existing.filter(({ class_id }) => answers[class_id] === "keep" && conflicts[class_id] && !rivals(existing, answers, class_id).length);
  return (
    <section className={styles.existing} aria-label={`Existing assignments, ${title}`}>
      <fieldset disabled={locked}>
        <legend>{title}</legend>
        {OPTIONS.map(([value, label]) => (
          <label key={value}>
            <input type="radio" name={group} checked={existing.every(({ class_id }) => answers[class_id] === value)} onChange={() => answerAll(value)} />
            {label} {existing.length > 1 ? `all ${existing.length}` : "this assignment"}
          </label>
        ))}
        {unable.length > 0 && (
          <Button onClick={() => answerAll("reassign", unable)}>Reassign {plural(unable.length, "booking")} that cannot be kept</Button>
        )}
      </fieldset>
      <ul>
        {(all ? rows : rows.filter((row, index) => index < PAGE || urgent(row))).map(({ class_id: id, instructors }) => {
          const same = rivals(existing, answers, id);
          const reason = same.length ? `Also kept for booking ${same.join(" and ")}. Reassign one of them.` : conflicts[id];
          return (
            <li key={id} data-booking={id}>
              <span>{names[id] || "Booking"} <code>{id}</code>{pairs.includes(id) && <span className={styles.note}>Fixed pair</span>}</span>
              <span>
                {instructors.map(([iid, name]) => <span key={iid} className={styles.line}>{name || staff?.(iid) || "Instructor"} <code>{iid}</code></span>)}
                {reason && <span className={answers[id] === "keep" ? styles.warning : styles.note}>{reason}</span>}
                {linked[id] && <span className={styles.note}>An enrollment link names {linked[id].join(" and ")}. The class list is used.</span>}
              </span>
              <select aria-label={`Booking ${id}`} value={answers[id] ?? ""} disabled={locked}
                onChange={(event) => onAnswer({ [id]: event.target.value as Choice })}>
                <option value="" disabled>Choose…</option>
                {OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </li>
          );
        })}
      </ul>
      {!all && rows.length > PAGE && <Button variant="link" onClick={() => setAll(true)}>Show all {rows.length} bookings</Button>}
    </section>
  );
}
