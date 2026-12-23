import { useEffect, useRef } from "react";
import type { Slot } from "../import/issues";
import { byDay, failed, number, slotName, time } from "./slots";
import styles from "./SlotPicker.module.css";

/** What a slot is now, in a few words. A matched slot that is not finalized is a draft. */
export function slotStatus(slot: Slot) {
  if (slot.exported) return slot.finalized ? "Finalized" : slot.stale ? "Outdated" : "Draft";
  if (failed(slot)) return "Failed";
  return slot.status === "blocked" ? "Blocked" : slot.status === "unsupported" ? "Not supported" : "Not matched";
}

function DayBox({ label, some, all, disabled, onChange }: {
  label: string; some: boolean; all: boolean; disabled: boolean; onChange: (on: boolean) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = some && !all; }, [some, all]);
  return <input ref={ref} type="checkbox" aria-label={label} checked={all} disabled={disabled} onChange={(event) => onChange(event.target.checked)} />;
}

/** Whole days or single slots. A weekday can repeat in several terms, so each group names its dates. */
export function SlotPicker({ legend, slots, chosen, disabled = false, onChange }: {
  legend: string; slots: readonly Slot[]; chosen: readonly number[]; disabled?: boolean; onChange: (chosen: readonly number[]) => void;
}) {
  const toggle = (indices: readonly number[], on: boolean) =>
    onChange(on ? [...new Set([...chosen, ...indices])] : chosen.filter((index) => !indices.includes(index)));
  return (
    <fieldset className={styles.picker}>
      <legend>{legend}</legend>
      <div className={styles.scroll}>
        {byDay(slots).map(({ key, days, dates, term, slots: rows }) => {
          const indices = rows.map(({ index }) => index);
          const count = indices.filter((index) => chosen.includes(index)).length;
          return (
            <div key={key}>
              <label className={styles.day}>
                <DayBox label={`${days}, ${dates || term}`} some={count > 0} all={count === indices.length} disabled={disabled} onChange={(on) => toggle(indices, on)} />
                <span><strong>{days || "Unknown day"}</strong> <span className={styles.note}>{dates || term}</span></span>
              </label>
              {rows.map((slot) => (
                <label key={slot.index} className={styles.slot}>
                  <input type="checkbox" aria-label={slotName(slot)} checked={chosen.includes(slot.index)} disabled={disabled}
                    onChange={(event) => toggle([slot.index], event.target.checked)} />
                  <span>{number(slot)}</span>
                  <span>{time(slot)}</span>
                  <span className={styles.note}>{slotStatus(slot)}</span>
                </label>
              ))}
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}
