import { useState, type ReactNode } from "react";
import type { Change, Proposal, ReviewEvidence, Workspace } from "../api/generated";
import { plural } from "../import/issues";
import { slotList, slotName } from "../slots/slots";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { Notice } from "../ui/Page";
import { day, FIELDS } from "./BookingDetails";
import styles from "./changes.module.css";
import { compare, exclusionText, needsText, type BookingRow, type Names, type Outcome, type Totals } from "./compare";
import { LOCK_ORIGIN } from "./models";
import { issueTitle, LOCKS, percent, type ReviewRecord } from "./reviewData";

const LIMIT = 20;

/** The first rows, then the rest on request. */
function Rows<T>({ items, head, children }: { items: readonly T[]; head: readonly string[]; children: (item: T) => ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <div className={styles.scroll}>
      <table className={styles.table}>
        <thead><tr>{head.map((text) => <th key={text} scope="col">{text}</th>)}</tr></thead>
        <tbody>{(all ? items : items.slice(0, LIMIT)).map(children)}</tbody>
      </table>
      {!all && items.length > LIMIT && <Button variant="link" onClick={() => setAll(true)}>Show {items.length - LIMIT} more</Button>}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className={styles.section} aria-label={title}><h3>{title}</h3>{children}</section>;
}

/** A recorded value in the words the form uses. */
export function valueText(field: string, value: string, report: Workspace) {
  if (!value) return field === "history" ? "None" : "Not recorded";
  if (field === "dob") return day(value);
  if (field === "age") return `${value} years`;
  if (field === "has_special_needs") return ["1", "1.0", "true", "yes", "y"].includes(value.toLowerCase()) ? "Required" : "Not required";
  if (field === "swimmer_type_id") return report.types.find(({ id }) => id === value)?.name ?? value;
  return value;
}

export const fieldName = (field: string) => {
  const name = FIELDS[field] ?? field;
  return name[0]?.toUpperCase() + name.slice(1);
};

/** The slot with the dates that decide each age. */
export function slotDates(report: Workspace, index: number) {
  const slot = report.slots[index];
  if (!slot) return null;
  const dates = [slot.date, slot.through].filter((value) => !!value).map((value) => day(value!));
  return <>{slotName(slot)}{dates.length > 0 && <span className={styles.note}>{[...new Set(dates)].join(" to ")}</span>}</>;
}

function Assignment({ record, invalid }: { record: ReviewRecord; invalid?: string | undefined }) {
  const { booking } = record;
  const lock = LOCKS[booking.lock];
  if (!booking.instructor) return <>{record.held ? "Held" : "Unassigned"}</>;
  return (
    <>
      <strong>{booking.name || booking.instructor}</strong>
      <span className={styles.note}>
        {booking.members.map(({ score }) => (score === null ? "Not assessed" : percent(score))).join(", ")}
      </span>
      {lock && <span className={styles.note}><Icon name="lock" /> {LOCK_ORIGIN[lock]}</span>}
      {invalid && <span className={styles.danger}>No longer eligible. {invalid}</span>}
    </>
  );
}

function Bookings({ rows, names, title }: { rows: readonly BookingRow[]; names: Names; title: string }) {
  if (!rows.length) return null;
  // Losses first. They are what an operator must not miss.
  const lost = ({ before, after, invalid }: BookingRow) => !!invalid || (!!before.booking.instructor && !after.booking.instructor);
  return (
    <Section title={title}>
      <Rows items={[...rows].sort((a, b) => Number(lost(b)) - Number(lost(a)))} head={["Booking", "Now", "After"]}>
        {(row) => (
          <tr key={`${row.slot}/${row.id}`}>
            <th scope="row">{names.booking(row.slot, row.id)}<span className={styles.note}>Slot {row.slot + 1}</span></th>
            <td><Assignment record={named(row.before, names)} invalid={row.before.invalid} /></td>
            <td className={lost(row) ? styles.danger : undefined}><Assignment record={named(row.after, names)} invalid={row.invalid} /></td>
          </tr>
        )}
      </Rows>
    </Section>
  );
}

const named = (record: ReviewRecord, names: Names): ReviewRecord =>
  ({ ...record, booking: { ...record.booking, name: record.booking.instructor && names.instructor(record.booking.instructor) } });

function Effect({ before, after }: { before: Totals; after: Totals }) {
  const compatibility = ({ compatibility: value, outdated, assessed }: Totals) =>
    outdated ? "Not known until matched again" : value === null ? "Insufficient information" : `${percent(value)}, ${assessed} assessed`;
  const rows: readonly (readonly [string, string, string])[] = [
    ["Bookings assigned", before.bookings, after.bookings],
    ["Swimmers assigned", before.swimmers, after.swimmers],
    ["Compatibility", compatibility(before), compatibility(after)],
    ["Swimmers with their current instructor", String(before.continuity), String(after.continuity)],
    ["Warnings that need an answer", String(before.needsAnswer), String(after.needsAnswer)],
  ];
  return (
    <Section title="Effect">
      <table className={styles.table}>
        <thead><tr><td /><th scope="col">Now</th><th scope="col">After</th></tr></thead>
        <tbody>
          {rows.map(([label, now, next]) => (
            <tr key={label}><th scope="row">{label}</th><td>{now}</td><td className={now === next ? styles.muted : styles.changed}>{next}</td></tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

const ORDER: readonly Outcome[] = ["Reopened", "New", "Acknowledged", "Resolved"];

function Warnings({ rows, names }: { rows: ReturnType<typeof compare>["warnings"]; names: Names }) {
  const kept = rows.filter(({ outcome }) => outcome === "Still acknowledged").length;
  const shown = ORDER.flatMap((outcome) => rows.filter((row) => row.outcome === outcome));
  if (!rows.length) return null;
  return (
    <Section title="Warnings">
      {shown.length > 0 && (
        <Rows items={shown} head={["Booking", "Result", "Warning"]}>
          {({ key, slot, booking, outcome, title, text, required }) => (
            <tr key={key}>
              <th scope="row">{names.booking(slot, booking)}<span className={styles.note}>Slot {slot + 1}</span></th>
              <td className={required && (outcome === "New" || outcome === "Reopened") ? styles.warning : undefined}>{outcome}</td>
              <td>{title}{outcome !== "Resolved" && <span className={styles.note}>{text}</span>}</td>
            </tr>
          )}
        </Rows>
      )}
      {kept > 0 && <p>{plural(kept, "warning")} {kept === 1 ? "stays" : "stay"} acknowledged because the facts are the same.</p>}
    </Section>
  );
}

function Fields({ fields, report, names }: { fields: readonly Change[]; report: Workspace; names: Names }) {
  if (!fields.length) return null;
  return (
    <Section title="Details">
      <Rows items={fields} head={["Slot", "Detail", "Now", "After"]}>
        {({ slot, swimmer, field, before, after, conflict }) => (
          <tr key={`${slot}/${swimmer}/${field}`}>
            <th scope="row">{slotDates(report, slot)}</th>
            <td>{names.swimmer(swimmer)}<span className={styles.note}>{fieldName(field)}</span></td>
            <td>{valueText(field, before, report)}</td>
            <td className={styles.changed}>{valueText(field, after, report)}{conflict && <span className={styles.note}>Replaces a recorded value</span>}</td>
          </tr>
        )}
      </Rows>
    </Section>
  );
}

/** Both swimmers of every affected booking, on that booking's own dates. */
function Requirements({ plan, report, names }: { plan: Proposal; report: Workspace; names: Names }) {
  const members = plan.slots.flatMap(({ index, requirements }) =>
    requirements.flatMap((item) => item.members.map((member) => ({ index, booking: item.booking, ...member }))));
  const warnings = plan.slots.flatMap(({ index, requirements }) =>
    requirements.flatMap((item) => item.warnings.map((warning) => ({ index, booking: item.booking, ...warning }))));
  if (!members.length) return null;
  const title = (code: string, text: string) => issueTitle({ code, text, level: "suggested", acknowledged: false }, { members: [] } as never);
  const plain = (text: string, sid: string | undefined) => (sid && text.startsWith(`${sid} · `) ? `${names.swimmer(sid)}: ${text.slice(sid.length + 3)}` : text);
  return (
    <>
      <Section title="Ages and qualifications">
        <Rows items={members} head={["Slot", "Swimmer", "Now", "After"]}>
          {({ index, booking, swimmer_id, before, after }) => {
            const [now, next] = [needsText(before), needsText(after)];
            return (
              <tr key={`${index}/${booking}/${swimmer_id}`}>
                <th scope="row">{slotDates(report, index)}</th>
                <td>{names.swimmer(swimmer_id)}</td>
                <td>{now}</td>
                <td className={now === next ? styles.muted : styles.changed}>{now === next ? "No change" : next}</td>
              </tr>
            );
          }}
        </Rows>
      </Section>
      {warnings.length > 0 && (
        <Section title="Warnings when matched again">
          <Rows items={warnings} head={["Slot", "Result", "Warning"]}>
            {({ index, booking, code, before, after }) => {
              const text = after ?? before ?? "";
              return (
                <tr key={`${index}/${booking}/${code}`}>
                  <th scope="row">Slot {index + 1}</th>
                  <td className={after && !before ? styles.warning : undefined}>{!before ? "New" : !after ? "Resolved" : "Changed"}</td>
                  <td>{title(code, text)}{after && <span className={styles.note}>{plain(text, code.split("/")[1])}</span>}</td>
                </tr>
              );
            }}
          </Rows>
        </Section>
      )}
    </>
  );
}

function Excluded({ plan, report, names }: { plan: Proposal; report: Workspace; names: Names }) {
  const rows = plan.excluded.flatMap(({ slot, bookings, reason }) => {
    // One line for a whole slot. Its bookings share the reason.
    const whole = bookings.length > 1 && bookings.length === Object.keys(report.slots[slot]?.membership ?? {}).length;
    return whole ? [{ slot, booking: "", reason }] : bookings.map((booking) => ({ slot, booking, reason }));
  });
  if (!rows.length) return null;
  return (
    <Section title={`${plural(plan.excluded.reduce((sum, { bookings }) => sum + bookings.length, 0), "booking")} will not change`}>
      <Rows items={rows} head={["Booking", "Reason"]}>
        {({ slot, booking, reason }) => (
          <tr key={`${slot}/${booking}/${reason}`}>
            <th scope="row">{booking ? names.booking(slot, booking) : "Every booking"}<span className={styles.note}>Slot {slot + 1}</span></th>
            <td>{exclusionText(reason)}</td>
          </tr>
        )}
      </Rows>
    </Section>
  );
}

/** Whole slots to finalize, and the reason for each slot that stays under review. */
function Finalizing({ plan, report, names }: { plan: Proposal; report: Workspace; names: Names }) {
  const slots = plan.slots.flatMap(({ index, proposed }) => (proposed.exported ? [{ index, results: Object.values(proposed.results) }] : []));
  const left = [...Map.groupBy(plan.excluded, ({ slot }) => slot)];
  return (
    <>
      {slots.length > 0 && (
        <Section title={slots.length > 1 ? `${slots.length} slots to finalize` : "1 slot to finalize"}>
          <Rows items={slots} head={["Slot", "Bookings", "Warnings"]}>
            {({ index, results }) => {
              const open = results.filter(({ instructor }) => !instructor).length;
              const told = results.flatMap(({ issues }) => issues).filter(({ acknowledged }) => acknowledged).length;
              return (
                <tr key={index}>
                  <th scope="row">{slotDates(report, index)}</th>
                  <td>{results.length - open} assigned{open > 0 && <span className={styles.warning}>, {open} unassigned</span>}</td>
                  <td>{told ? `${told} acknowledged` : "None to acknowledge"}</td>
                </tr>
              );
            }}
          </Rows>
        </Section>
      )}
      {left.length > 0 && (
        <Section title={`${plural(left.length, "slot")} not finalized`}>
          <Rows items={left} head={["Slot", "Reason"]}>
            {([index, reasons]) => (
              <tr key={index}>
                <th scope="row">{slotDates(report, index)}</th>
                <td>
                  {reasons.map(({ reason, bookings }) => (
                    <div key={reason}>
                      {exclusionText(reason)}
                      {["Acknowledge required concerns", "Correct invalid bookings"].includes(reason)
                        && <span className={styles.note}>{listed.format(bookings.map((id) => names.booking(index, id)))}</span>}
                    </div>
                  ))}
                </td>
              </tr>
            )}
          </Rows>
        </Section>
      )}
    </>
  );
}

const listed = new Intl.ListFormat("en", { type: "conjunction" });
const total = (plan: Proposal, reason: string) =>
  plan.excluded.reduce((sum, item) => sum + (item.reason === reason ? item.bookings.length : 0), 0);

/** What confirming locks, what stays under review and what has no instructor. */
function acceptText(plan: Proposal) {
  const review = total(plan, "Review first");
  const open = total(plan, "Unassigned");
  return [
    `${plan.eligible} of ${plural(plan.selected, "booking")} will be locked as confirmed.`,
    review > 0 && `${review} ${review === 1 ? "stays" : "stay"} under review.`, open > 0 && `${open} ${open === 1 ? "is" : "are"} unassigned.`,
    "No warning is acknowledged.",
  ].filter(Boolean).join(" ");
}

export interface ChangePreviewProps {
  plan: Proposal;
  /** The review that the plan was made for. */
  report: Workspace;
  evidence: ReviewEvidence | undefined;
  names: Names;
  /** Shown after a failure, with its next step. */
  problem: ReactNode;
  busy: boolean;
  onApply: () => void;
  onCancel: () => void;
  onBack?: (() => void) | undefined;
}

/** Everything one change would do, before it does anything. */
export function ChangePreview({ plan, report, evidence, names, problem, busy, onApply, onCancel, onBack }: ChangePreviewProps) {
  const { action } = plan;
  const indices = plan.slots.map(({ index }) => index);
  const matched = plan.slots.filter(({ proposed }) => proposed.exported).map(({ index }) => index);
  const direct = compare(report, plan.slots.map(({ proposed }) => proposed), evidence);
  // Unlocking changes no instructor. Its alternative is what matching again would then give.
  const later = plan.slots.some(({ alternative }) => alternative)
    ? compare(report, plan.slots.map(({ proposed, alternative }) => alternative ?? proposed), evidence) : undefined;
  const moved = direct.bookings.filter(({ before, after }) => before.booking.instructor !== after.booking.instructor).length;
  const outdated = matched.filter((index) => plan.slots.some(({ index: at, proposed }) => at === index && proposed.exported && proposed.stale));
  const kept = new Set(indices);
  const fields = plan.fields.filter(({ slot }) => kept.has(slot));
  const bookings = plural(plan.eligible, "booking");
  const acknowledged = direct.warnings.filter(({ outcome }) => outcome === "Acknowledged").length;
  const [title, confirm] = {
    correct: ["Preview correction", "Apply correction"],
    manual: ["Preview instructor change", moved > 1 ? `Change ${moved} bookings` : "Change instructor"],
    regenerate: ["Preview new results", `Replace ${slotList(indices)}`],
    unlock: ["Preview unlock", `Unlock ${bookings}`],
    lock: ["Preview lock", `Lock ${bookings}`],
    accept: ["Preview confirmation", `Confirm ${bookings}`],
    acknowledge: ["Preview acknowledgement", `Acknowledge ${plural(acknowledged, "warning")}`],
    undo: ["Undo last change", "Undo last change"],
    finalize: ["Preview finalizing", `Finalize ${slotList(indices)}`],
    export: ["Preview report selection", `Use ${bookings}`],
  }[action] as [string, string];
  const cancel = { regenerate: "Keep current results", unlock: "Keep locked" }[action as string] ?? "Cancel";
  const wait = busy ? "Wait for the current change." : undefined;
  const changed = <Bookings rows={direct.bookings} names={names} title="Bookings" />;
  return (
    <Dialog
      title={title}
      wide
      onClose={() => { if (!busy) onCancel(); }}
      footer={
        <>
          {onBack && <Button unavailable={wait} onClick={onBack}>Back</Button>}
          <Button unavailable={wait} onClick={onCancel}>{cancel}</Button>
          <Button variant="primary" unavailable={wait ?? (plan.eligible ? undefined : "Nothing here can change.")} onClick={onApply}>
            {busy ? "Applying…" : confirm}
          </Button>
        </>
      }
    >
      {problem}
      {plan.eligible === 0 && <p>{action === "finalize" ? "None of these slots can be finalized yet." : action === "export" ? "No booking can be used." : "Nothing would change."}</p>}
      {action === "accept" && plan.eligible > 0 && <p>{acceptText(plan)}</p>}
      {action === "finalize" && plan.eligible > 0 && <p>A finalized slot cannot be corrected, matched again or undone. Other slots stay open.</p>}
      {action === "export" && plan.eligible > 0 && <p>The report will contain only these bookings from {slotList(indices)}. This changes no result and finalizes nothing.</p>}
      {action === "finalize" && <Finalizing plan={plan} report={report} names={names} />}
      {action === "undo" && plan.eligible > 0 && <p>This restores {slotList(indices)} to the state before the last change. Finalized slots stay as they are.</p>}
      {action === "correct" && plan.eligible > 0 && (
        <p>
          {outdated.length > 0 && `${slotList(outdated).replace(/^s/, "S")} ${outdated.length > 1 ? "become" : "becomes"} outdated until matched again. `}
          {indices.length > matched.length && `${slotList(indices.filter((index) => !matched.includes(index))).replace(/^s/, "S")} will use the correction when matched. `}
          No other slot changes.
        </p>
      )}
      {later && (
        <>
          <p>Unlocking changes no instructor now. If you then match {slotList(indices)} again:</p>
          <Effect before={later.before} after={later.after} />
          <Bookings rows={later.bookings} names={names} title="Bookings" />
          <Warnings rows={later.warnings} names={names} />
        </>
      )}
      {/* A correction can leave a booking without a qualified instructor. Say so before the details. */}
      {action === "correct" && changed}
      <Fields fields={fields} report={report} names={names} />
      <Requirements plan={plan} report={report} names={names} />
      {!later && matched.length > 0 && action !== "finalize" && action !== "export" && (
        <>
          {action !== "acknowledge" && action !== "lock" && action !== "accept" && <Effect before={direct.before} after={direct.after} />}
          {action !== "correct" && changed}
          {direct.bookings.length === 0 && (action === "regenerate" || action === "manual") && <p>No assignment would change.</p>}
          <Warnings rows={direct.warnings} names={names} />
        </>
      )}
      {action !== "finalize" && <Excluded plan={plan} report={report} names={names} />}
    </Dialog>
  );
}
