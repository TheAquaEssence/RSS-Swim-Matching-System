import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from "react";
import { Icon } from "../ui/Icon";
import { bookingName, count, LOCK_ORIGIN, type BookingItem, type SlotItem, type SwimmerItem } from "./models";
import styles from "./review.module.css";

/** A row lists this many warnings. Details always list all of them. */
const SHOWN = 3;

function SelectionBox({ label, ids, selected, onChange, tabIndex }: {
  label: string;
  ids: readonly string[];
  selected: ReadonlySet<string>;
  onChange: (ids: readonly string[], checked: boolean) => void;
  tabIndex?: number;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const chosen = ids.filter((id) => selected.has(id)).length;
  const all = ids.length > 0 && chosen === ids.length;
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = chosen > 0 && !all;
  }, [chosen, all]);
  return (
    <label className={styles.selection}>
      <input
        ref={ref}
        type="checkbox"
        aria-label={label}
        tabIndex={tabIndex}
        checked={all}
        onChange={(event) => onChange(ids, event.target.checked)}
      />
    </label>
  );
}

function Compatibility({ swimmer: { compatibility } }: { swimmer: SwimmerItem }) {
  if (compatibility !== null) return <span>{compatibility}%</span>;
  return (
    <span className={styles.muted} title="Insufficient information">
      <span className={styles.wideText}>Insufficient information</span>
      <span className={styles.narrowText} aria-hidden="true">–</span>
    </span>
  );
}

interface BookingTableProps {
  caption: string;
  bookings: readonly BookingItem[];
  slots: readonly SlotItem[];
  openId: string | null;
  detailsId: string;
  selected: ReadonlySet<string>;
  onOpen: (id: string) => void;
  /** Without it no row can be selected. */
  onSelect?: ((ids: readonly string[], checked: boolean) => void) | undefined;
  /** Lets the owner return focus to a row. */
  rows: RefObject<Map<string, HTMLButtonElement>>;
}

/** Rows open details. The checkbox cell only selects. Arrow keys move between rows. */
export function BookingTable(props: BookingTableProps) {
  const { bookings, slots, openId, selected, rows, onOpen, onSelect } = props;
  const [lastFocused, setLastFocused] = useState<string | null>(null);
  const tabStop = bookings.some(({ id }) => id === lastFocused) ? lastFocused : bookings[0]?.id;

  function move(event: KeyboardEvent, index: number) {
    const target = {
      ArrowDown: Math.min(index + 1, bookings.length - 1),
      ArrowUp: Math.max(index - 1, 0),
      Home: 0,
      End: bookings.length - 1,
    }[event.key];
    const id = target === undefined ? undefined : bookings[target]?.id;
    if (id === undefined || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    rows.current.get(id)?.focus();
  }

  return (
    <table className={styles.table} data-plain={onSelect ? undefined : ""}>
      <caption className={styles.visuallyHidden}>{props.caption}</caption>
      <colgroup>
        <col className={styles.selectColumn} />
        <col />
        <col className={styles.instructorColumn} />
        <col className={styles.previousColumn} />
        <col className={styles.compatibilityColumn} />
        <col className={styles.attentionColumn} />
        <col className={styles.cueColumn} />
      </colgroup>
      <thead>
        <tr>
          <td>
            {onSelect && <SelectionBox
              label={`Select ${count(bookings.length, "listed booking")}`}
              ids={bookings.map(({ id }) => id)}
              selected={selected}
              onChange={onSelect}
            />}
          </td>
          <th scope="col">Swimmers</th>
          <th scope="col">Instructor</th>
          <th scope="col" className={styles.previous}>Previous instructor</th>
          <th scope="col">Compatibility</th>
          <th scope="col">Attention</th>
          <td />
        </tr>
      </thead>
      {[...Map.groupBy(bookings, ({ slotId }) => slotId)].map(([slotId, group]) => {
        const slot = slots.find(({ id }) => id === slotId);
        const name = slot ? `${slot.day} ${slot.time}` : "Unknown slot";
        return (
          <tbody key={slotId}>
            <tr className={styles.group}>
              <td>
                {onSelect && <SelectionBox
                  label={`Select listed bookings on ${name}`}
                  ids={group.map(({ id }) => id)}
                  selected={selected}
                  onChange={onSelect}
                />}
              </td>
              <th scope="rowgroup" colSpan={6}>
                <span className={styles.slotName}>{slot?.name}</span>{" "}{name}
                {slot?.state && (
                  <span className={`${styles.groupState} ${slot.state.tone ? styles[slot.state.tone] : ""}`}>
                    {slot.state.text}
                  </span>
                )}
              </th>
            </tr>
            {group.map((booking) => {
              const { id, swimmers, instructor, held, lock, attention } = booking;
              const tabIndex = id === tabStop ? 0 : -1;
              return (
                <tr
                  key={id}
                  className={styles.row}
                  data-open={id === openId || undefined}
                  onClick={() => onOpen(id)}
                >
                  <td onClick={(event) => { if (onSelect) event.stopPropagation(); }}>
                    {onSelect && <SelectionBox
                      label={`Select ${bookingName(booking)}`}
                      ids={[id]}
                      selected={selected}
                      onChange={onSelect}
                      tabIndex={tabIndex}
                    />}
                  </td>
                  <th scope="row">
                    {/* The row handles its click, so a pointer can use the full width. */}
                    <button
                      ref={(element) => {
                        if (!element) return;
                        rows.current.set(id, element);
                        return () => { rows.current.delete(id); };
                      }}
                      type="button"
                      className={styles.open}
                      tabIndex={tabIndex}
                      aria-expanded={id === openId}
                      aria-controls={id === openId ? props.detailsId : undefined}
                      onFocus={() => setLastFocused(id)}
                      onKeyDown={(event) => move(event, bookings.indexOf(booking))}
                    >
                      {swimmers.map(({ id: swimmerId, name: swimmer, age }) => (
                        <span key={swimmerId} className={styles.swimmer}>
                          <span className={styles.name} title={swimmer}>{swimmer}</span>{" "}
                          <span className={styles.age}>{age ?? "Age unknown"}</span>
                        </span>
                      ))}
                      {!swimmers.length && <span className={styles.name}>{bookingName(booking)}</span>}
                    </button>
                  </th>
                  <td>
                    {instructor?.name ?? <span className={styles.muted}>{held ? "Held" : "Unassigned"}</span>}
                    {lock && (
                      <span className={styles.lock}>
                        <Icon name="lock" /><span className={styles.visuallyHidden}>Lock: </span>{LOCK_ORIGIN[lock]}
                      </span>
                    )}
                  </td>
                  <td className={`${styles.previous} ${styles.lines}`}>
                    {swimmers.map(({ id: swimmerId, previousInstructor }) => (
                      <span key={swimmerId} className={previousInstructor ? undefined : styles.muted}>
                        {previousInstructor ?? "None"}
                      </span>
                    ))}
                  </td>
                  <td className={styles.lines}>
                    {instructor && swimmers.map((swimmer) => <Compatibility key={swimmer.id} swimmer={swimmer} />)}
                  </td>
                  <td>
                    <ul className={styles.attention}>
                      {attention.slice(0, attention.length > SHOWN ? SHOWN - 1 : SHOWN).map(({ label, required }) => (
                        <li key={label} className={required ? styles.tag : styles.muted}>{label}</li>
                      ))}
                      {attention.length > SHOWN && <li className={styles.muted}>{attention.length - SHOWN + 1} more</li>}
                    </ul>
                  </td>
                  <td className={styles.muted}><Icon name="right" /></td>
                </tr>
              );
            })}
          </tbody>
        );
      })}
    </table>
  );
}

/** One placeholder with the same header and row heights as the loaded table. */
export function BookingTableSkeleton() {
  return (
    <div className={styles.skeleton} role="status">
      <span className={styles.visuallyHidden}>Loading bookings</span>
      {Array.from({ length: 8 }, (_, index) => <div key={index} aria-hidden="true"><i /><i /><i /></div>)}
    </div>
  );
}
