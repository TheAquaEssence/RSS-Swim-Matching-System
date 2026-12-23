import { useId, useState } from "react";
import type { Workspace } from "../api/generated";
import { plural, type Slot } from "../import/issues";
import { Button } from "../ui/Button";
import { Help } from "../ui/Tooltip";
import { byDay, clashes, failed, isRunning, number, runnable, slotList, slotName, time } from "./slots";
import styles from "./slots.module.css";

const PAGE = 20;
type Status = { text: string; tone?: "warning" | "danger"; detail?: string | undefined };

function status(slot: Slot, report: Workspace, selected: readonly number[]): Status {
  if (slot.exported) {
    if (slot.stale) return { text: "Outdated", tone: "warning" };
    const text = [
      `${slot.assigned_groups} of ${slot.bookings} assigned`,
      slot.shortage && `${slot.shortage} short of staff`, slot.held && `${slot.held} held`, slot.finalized && "finalized",
    ].filter(Boolean).join(", ");
    return { text };
  }
  if (isRunning(report) && slot.status === "ready") {
    return { text: report.active === slot.index ? "Matching…" : report.phase === "running" ? "Waiting" : "Not started" };
  }
  const overlap = clashes(slot, report.slots, selected);
  if (overlap.length) {
    return { text: `Overlaps ${slotList(overlap)}`, tone: "warning", detail: failed(slot) ? "Matching failed" : undefined };
  }
  if (failed(slot)) return { text: "Matching failed", tone: "danger", detail: slot.messages.at(-1) };
  if (report.phase === "paused" && slot.status === "ready") return { text: "Not started" };
  const held = Object.keys(slot.held_rosters ?? {}).length;
  return { text: held ? `${plural(held, "booking")} held` : "" };
}

function SlotRow({ slot, report, selected, locked, onToggle }: {
  slot: Slot; report: Workspace; selected: readonly number[]; locked: boolean; onToggle: (on: boolean) => void;
}) {
  const id = useId();
  const { text, tone, detail } = status(slot, report, selected);
  const checked = selected.includes(slot.index);
  const open = runnable(slot) && !report.readonly;
  // A completed slot regenerates only from Review, where its choices can be compared.
  const off = locked || !open || (!checked && clashes(slot, report.slots, selected).length > 0);
  return (
    <li data-slot={slot.index}>
      <label className={off ? styles.off : undefined}>
        <span className={styles.box}>
          {open && (
            <input type="checkbox" checked={checked} disabled={off} aria-label={slotName(slot)} aria-describedby={id}
              onChange={(event) => onToggle(event.target.checked)} />
          )}
        </span>
        <strong className={styles.number}>{number(slot)}</strong>
        <span className={styles.time}>{time(slot)}</span>
        <span>{plural(slot.bookings, "booking")}</span>
        <span id={id} className={tone && styles[tone]}>{text}{detail && <span className={styles.note}>{detail}</span>}</span>
      </label>
    </li>
  );
}

/** Every slot of this import by term and day, with the reason when one cannot run. */
export function SlotList({ report, selected, locked, onSelect }: {
  report: Workspace; selected: readonly number[]; locked: boolean; onSelect: (indices: readonly number[]) => void;
}) {
  const [all, setAll] = useState(false);
  const slots = report.slots.filter(({ status: state }) => state !== "blocked" && state !== "unsupported");
  const ordered = byDay(slots).flatMap(group => group.slots);
  // A selected or failed slot is never hidden.
  const shown = all ? ordered : ordered.filter((slot, index) => index < PAGE || selected.includes(slot.index) || failed(slot));
  const groups = byDay(shown);
  const terms = new Set(slots.map(({ term }) => term)).size > 1;
  return (
    <>
      {groups.map(({ key, term, days, dates, slots: rows }, index) => (
        <section key={key} className={styles.day}>
          {(terms || index === 0) && term !== groups[index - 1]?.term && <h2>{term || "Term not recorded"}</h2>}
          <h3>
            {days} <span className={styles.dates}>{dates}</span>
            {(rows[0]?.weekdays?.length ?? 0) > 1 && (
              <Help about={days} text="These bookings repeat on every listed day. One instructor teaches a booking on all its days." />
            )}
          </h3>
          <ul className={styles.slots}>
            {rows.map(slot => (
              <SlotRow key={slot.index} {...{ slot, report, selected, locked }}
                onToggle={(on) => onSelect(on ? [...selected, slot.index] : selected.filter(item => item !== slot.index))} />
            ))}
          </ul>
        </section>
      ))}
      {shown.length < ordered.length && (
        <Button variant="link" onClick={() => setAll(true)}>Show {plural(ordered.length - shown.length, "more slot", "more slots")}</Button>
      )}
      {!slots.length && <p>No slot can be matched yet.</p>}
    </>
  );
}

/** Slots that need an answer in Import first. They never stop the others. */
export function HeldSlots({ slots, onImport }: { slots: readonly Slot[]; onImport: () => void }) {
  if (!slots.length) return null;
  return (
    <details className={styles.held}>
      <summary>{plural(slots.length, "slot")} held until Import is complete</summary>
      <ul>
        {slots.map(slot => <li key={slot.index}><strong>{slotName(slot)}</strong><span>{slot.messages.join(" ")}</span></li>)}
      </ul>
      <Button onClick={onImport}>Answer in Import</Button>
    </details>
  );
}
