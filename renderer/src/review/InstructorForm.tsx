import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useStore } from "zustand";
import { reviewAlternatives, type InstructorOption } from "../api/generated";
import { WorkflowError } from "../api/transport";
import { explain } from "../import/context";
import { slotName } from "../slots/slots";
import { readKey } from "../state/workflow";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Notice } from "../ui/Page";
import type { ReviewContext } from "./BookingDetails";
import styles from "./changes.module.css";
import type { Names } from "./compare";

const listed = new Intl.ListFormat("en", { type: "conjunction" });

function reason({ eligible, missing, unknown, locked, booking }: InstructorOption, slot: number, names: Names) {
  if (missing.length) {
    const known = missing.filter((need) => !unknown.includes(need));
    return [
      known.length > 0 && `No ${listed.format(known)} qualification`,
      unknown.length > 0 && `${listed.format(unknown).replace(/^./, (letter) => letter.toUpperCase())} qualification not recorded`,
    ].filter(Boolean).join(". ");
  }
  if (!eligible) return "Required details are missing";
  return locked && booking ? `Locked to ${names.booking(slot, booking)}` : "";
}

/** Who else could teach this booking. The service checks both swimmers, then checks the whole slot in the preview. */
export function InstructorForm({ context, names, choice, onChoice, onPreview, onClose, busy, failure }: {
  context: ReviewContext;
  names: Names;
  choice: string;
  onChoice: (instructor: string) => void;
  onPreview: () => void;
  onClose: () => void;
  busy: boolean;
  failure: ReactNode;
}) {
  const { report, record } = context;
  const { slot, id, booking } = record;
  const scope = useStore(useWorkflow().choices, (state) => state.scope);
  const options = useQuery({
    queryKey: [...readKey(scope, "alternatives"), slot.index, id],
    queryFn: async ({ signal }) => {
      const value = await reviewAlternatives({ path: { batch_id: report.id }, query: { version: report.version, slot: slot.index, booking: id } }, signal);
      if (value.version !== report.version || value.slot !== slot.index || value.booking !== id) throw new WorkflowError("outdated");
      return value.instructors;
    },
  });
  const all = options.data?.map((item) => ({ ...item, off: reason(item, slot.index, names) })) ?? [];
  const available = all.filter(({ off }) => !off).sort((a, b) => Number(!!a.booking) - Number(!!b.booking));
  const others = all.filter(({ off }) => off);
  const wait = busy ? "Wait for the preview." : undefined;
  return (
    <Dialog
      title={`${booking.instructor ? "Change" : "Choose"} instructor for ${names.booking(slot.index, id)}`}
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <Button unavailable={wait} onClick={onClose}>Cancel</Button>
          <Button variant="primary" unavailable={wait ?? (choice ? undefined : "Choose an instructor.")} onClick={onPreview}>
            {busy ? "Matching…" : "Preview change"}
          </Button>
        </>
      }
    >
      <p>{slotName(slot)}. {booking.instructor ? `Now with ${names.instructor(booking.instructor)}.` : "Now unassigned."}</p>
      {options.isLoading && <p role="status">Checking instructors…</p>}
      {options.isError && (
        <Notice tone="danger" action={<Button onClick={() => void options.refetch()}>Check again</Button>}>{explain(options.error)}</Notice>
      )}
      {available.length > 0 && (
        <fieldset className={styles.options}>
          <legend>Available instructors</legend>
          {available.map(({ instructor_id, booking: other }) => (
            <label key={instructor_id} className={styles.option}>
              <input type="radio" name="instructor" value={instructor_id} checked={choice === instructor_id} onChange={() => onChoice(instructor_id)} />
              <strong>{names.instructor(instructor_id)}</strong>
              <span className={styles.muted}>{other ? `Teaches ${names.booking(slot.index, other)}` : "Free"}</span>
            </label>
          ))}
        </fieldset>
      )}
      {options.isSuccess && !available.length && <p>No other instructor can teach this booking.</p>}
      {available.some(({ booking: other }) => other) && <p>Choosing someone who teaches another booking matches the unlocked bookings in this slot again.</p>}
      {others.length > 0 && (
        <section className={styles.section} aria-label="Not available">
          <h3>Not available</h3>
          <ul className={styles.list}>
            {others.map(({ instructor_id, off }) => <li key={instructor_id}>{names.instructor(instructor_id)}<span className={styles.note}>{off}</span></li>)}
          </ul>
        </section>
      )}
      {failure}
    </Dialog>
  );
}
