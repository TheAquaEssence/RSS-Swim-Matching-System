import type { ReactNode } from "react";
import { useStore } from "zustand";
import type { Action, Workspace } from "../api/generated";
import { plural } from "../import/issues";
import { SlotPicker } from "../slots/SlotPicker";
import { slotList, slotName } from "../slots/slots";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Notice } from "../ui/Page";
import { Help } from "../ui/Tooltip";
import styles from "./changes.module.css";
import { fieldName, valueText } from "./ChangePreview";
import type { Names } from "./compare";
import { issueTitle, records as recordsOf, type ReviewRecord } from "./reviewData";

export interface BulkDraft {
  action: "lock" | "accept" | "unlock" | "acknowledge" | "export";
  /** A warning kind, or all of them. */
  issue: string;
  /** For chosen days or slots. */
  slots: readonly number[];
}

/** Bookings by how they were chosen in the list. */
export type BulkScopes = Readonly<Record<"selected" | "visible" | "filtered", readonly ReviewRecord[]>>;

const ACTIONS: readonly (readonly [BulkDraft["action"], string])[] = [
  ["lock", "Lock"], ["accept", "Confirm"], ["unlock", "Unlock"], ["acknowledge", "Acknowledge warnings"],
  ["export", "Use in a report"],
];
const KINDS: Readonly<Record<string, string>> = {
  fit: "Compatibility", unassigned: "Unassigned bookings", shortage_draw: "Drawn places", continuity: "Continuity disputes",
  support: "Adapted needs", age: "Ages", pair_age: "Age gaps", time_adjusted: "Adjusted times", booking_type_unknown: "Unknown types",
  assignment_disagreement: "Instructor sources",
};

const kind = (code: string) => code.split("/")[0] ?? code;

/** Warning kinds that an acknowledgement could answer, with their counts. */
function kinds(records: readonly ReviewRecord[]) {
  const found = new Map<string, { label: string; total: number }>();
  for (const { slot, booking } of records) {
    if (slot.finalized || slot.stale) continue;
    for (const issue of booking.issues) {
      if (issue.acknowledged || (issue.level !== "required" && issue.level !== "suggested")) continue;
      const name = kind(issue.code);
      const item = found.get(name) ?? { label: KINDS[name] ?? issueTitle(issue, booking), total: 0 };
      found.set(name, { ...item, total: item.total + 1 });
    }
  }
  return [...found];
}

export const scopeOf = (records: readonly ReviewRecord[]): Action["scope"] => Object.fromEntries(
  [...Map.groupBy(records, ({ slot }) => String(slot.index))].map(([index, items]) => [index, items.map(({ id }) => id)]));

interface FormProps {
  onClose: () => void;
  busy: boolean;
  failure: ReactNode;
}

/** One action on one stated set of bookings. The preview says which of them can change. */
export function BulkForm({ report, scopes, draft, onDraft, onPreview, onClose, busy, failure }: FormProps & {
  report: Workspace;
  scopes: BulkScopes;
  draft: BulkDraft;
  onDraft: (draft: BulkDraft) => void;
  onPreview: (records: readonly ReviewRecord[]) => void;
}) {
  const workflow = useWorkflow();
  const scope = useStore(workflow.choices, (state) => state.bulk);
  const everything = recordsOf(report, undefined);
  const matched = report.slots.filter(({ exported }) => exported);
  const records = scope === "all" ? everything
    : scope === "slots" ? everything.filter(({ slot }) => draft.slots.includes(slot.index)) : scopes[scope];
  const choices = [
    scopes.selected.length > 0 && ["selected", `Selected (${scopes.selected.length})`],
    scopes.visible.length < scopes.filtered.length && ["visible", `Listed now (${scopes.visible.length})`],
    ["filtered", `All that match the filters (${scopes.filtered.length})`],
    ["slots", "Days or slots"],
    ["all", `All matched bookings (${everything.length})`],
  ].filter((item): item is [typeof scope, string] => !!item);
  const open = kinds(records);
  const total = open.reduce((sum, [, item]) => sum + item.total, 0);
  const wait = busy ? "Wait for the preview." : undefined;
  const nothing = !records.length ? (scope === "slots" ? "Select a slot." : "No bookings match these choices.")
    : draft.action === "acknowledge" && !total ? "These bookings have no warnings to acknowledge." : undefined;
  return (
    <Dialog
      title={`Act on ${plural(records.length, "booking")}`}
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <Button unavailable={wait} onClick={onClose}>Cancel</Button>
          <Button variant="primary" unavailable={wait ?? nothing} onClick={() => onPreview(records)}>{busy ? "Checking…" : "Preview change"}</Button>
        </>
      }
    >
      <Field label="Action">
        {(control) => (
          <select {...control} data-autofocus="" value={draft.action} onChange={(event) => onDraft({ ...draft, action: event.target.value as BulkDraft["action"], issue: "all" })}>
            {ACTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        )}
      </Field>
      <Field label="Bookings">
        {(control) => (
          <select {...control} value={scope} onChange={(event) => {
            workflow.setBulk(event.target.value as typeof scope);
            onDraft({ ...draft, issue: "all" });
          }}>
            {choices.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        )}
      </Field>
      {scope === "slots" && (
        <SlotPicker legend="Days and slots" slots={matched} chosen={draft.slots} disabled={busy} onChange={(slots) => onDraft({ ...draft, slots, issue: "all" })} />
      )}
      {draft.action === "acknowledge" && total > 0 && (
        <Field label="Warnings">
          {(control) => (
            <select {...control} value={draft.issue} onChange={(event) => onDraft({ ...draft, issue: event.target.value })}>
              <option value="all">All warnings ({total})</option>
              {open.map(([name, item]) => <option key={name} value={name}>{item.label} ({item.total})</option>)}
            </select>
          )}
        </Field>
      )}
      {nothing && <p>{nothing}</p>}
      <p>
        {{
          lock: "Matching again keeps the instructor of a locked booking.",
          accept: "Confirming locks only bookings without open warnings.",
          unlock: "Matching again can then change the instructor.",
          acknowledge: "Acknowledging records that you checked a warning. It locks and finalizes nothing.",
          export: "Only these bookings go into the report. Choose the report and format next.",
        }[draft.action]}
        {" "}
        {draft.action === "accept" && <Help about="confirming" text="Lock keeps an instructor even when warnings are open." />}
      </p>
      {failure}
    </Dialog>
  );
}

/** Choose whole slots to match again. Each one is matched once, for the preview. */
export function AgainForm({ report, chosen, names, onChosen, onPreview, onClose, busy, failure }: FormProps & {
  onPreview: () => void;
  report: Workspace;
  chosen: readonly number[];
  names: Names;
  onChosen: (chosen: readonly number[]) => void;
}) {
  const slots = report.slots.flatMap((slot) => (slot.exported ? [slot] : []));
  const open = slots.filter(({ finalized }) => !finalized);
  const finalized = slots.filter((slot) => slot.finalized).map(({ index }) => index);
  const picked = open.filter(({ index }) => chosen.includes(index));
  const released = picked.flatMap(({ index, results, invalid }) =>
    Object.entries(results).filter(([id, { lock }]) => lock && invalid?.[id]).map(([id]) => names.booking(index, id)));
  const changes = picked.flatMap((slot) => slot.changes);
  const wait = busy ? "Wait for the preview." : undefined;
  return (
    <Dialog
      title="Match again"
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <Button unavailable={wait} onClick={onClose}>Cancel</Button>
          <Button variant="primary" unavailable={wait ?? (picked.length ? undefined : "Select a slot.")} onClick={onPreview}>
            {busy ? "Matching…" : "Preview new results"}
          </Button>
        </>
      }
    >
      <p>Locked instructors, booked groups and other slots stay as they are.</p>
      <fieldset className={styles.options}>
        <legend>Whole slots</legend>
        {open.map((slot) => {
          const locks = Object.values(slot.results).filter(({ lock }) => lock).length;
          return (
            <label key={slot.index} className={styles.option}>
              <input
                type="checkbox" checked={chosen.includes(slot.index)} disabled={busy}
                onChange={(event) => onChosen(event.target.checked ? [...chosen, slot.index] : chosen.filter((index) => index !== slot.index))}
              />
              <span>{slotName(slot)}{slot.stale && <span className={styles.warning}> Outdated</span>}</span>
              <span className={styles.muted}>{locks > 0 && `${locks} of ${Object.keys(slot.results).length} locked`}</span>
            </label>
          );
        })}
      </fieldset>
      {finalized.length > 0 && <p>{slotList(finalized).replace(/^s/, "S")} {finalized.length > 1 ? "are" : "is"} finalized.</p>}
      {released.length > 0 && (
        <Notice tone="warning">
          The locked instructor no longer qualifies for {new Intl.ListFormat("en").format(released)}. Matching again removes {released.length > 1 ? "those locks" : "that lock"}.
        </Notice>
      )}
      {changes.length > 0 && (
        <section className={styles.section} aria-label="Corrections to use">
          <h3>{plural(changes.length, "correction")} to use</h3>
          <ul className={`${styles.list} ${styles.capped}`}>
            {changes.map(({ slot, swimmer, field, before, after }, index) => (
              <li key={index}>
                {names.swimmer(swimmer)}, slot {slot + 1}
                <span className={styles.note}>{fieldName(field)}: {valueText(field, before, report)} to {valueText(field, after, report)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {failure}
    </Dialog>
  );
}
