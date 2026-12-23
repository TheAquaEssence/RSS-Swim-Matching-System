import type { SlotItem } from "./models";
import styles from "./review.module.css";

interface SlotNavigationProps {
  slots: readonly SlotItem[];
  /** "all" or a slot id. */
  value: string;
  onChange: (value: string) => void;
}

const byDay = (slots: readonly SlotItem[]) => [...Map.groupBy(slots, ({ day }) => day)];

/** Wide layouts. SlotSelect replaces it when space is short. */
export function SlotRail({ slots, value, onChange }: SlotNavigationProps) {
  return (
    <nav className={styles.rail} aria-label="Slots">
      <button type="button" aria-current={value === "all" ? "true" : undefined} onClick={() => onChange("all")}>
        All slots
      </button>
      {byDay(slots).map(([day, items]) => (
        <section key={day} aria-label={day}>
          <h2>{day}</h2>
          {items.map(({ id, name, time, state }) => (
            <button
              key={id}
              type="button"
              aria-current={value === id ? "true" : undefined}
              onClick={() => onChange(id)}
            >
              <span className={styles.slotName}>{name}</span>{" "}{time}
              {state && <small className={state.tone && styles[state.tone]}>{state.text}</small>}
            </button>
          ))}
        </section>
      ))}
    </nav>
  );
}

export function SlotSelect({ slots, value, onChange }: SlotNavigationProps) {
  return (
    <select
      className={`${styles.control} ${styles.slotSelect}`}
      aria-label="Slot"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="all">All slots</option>
      {byDay(slots).map(([day, items]) => (
        <optgroup key={day} label={day}>
          {items.map(({ id, name, time, state }) => (
            <option key={id} value={id}>{`${name}, ${time}${state ? `, ${state.text}` : ""}`}</option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}
