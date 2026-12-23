import type { Existing, Selection, Workspace } from "../api/generated";
import { WorkflowError } from "../api/transport";
import type { Slot } from "../import/issues";
import type { Answers, Choice } from "../state/workflow";

// Selection and display only. The service decides eligibility and checks every overlap again.

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export const isRunning = (report: Workspace | undefined) => report?.phase === "running" || report?.phase === "stopping";
/** Matching ended without a result. A shortage has a result and unassigned bookings instead. */
export const failed = (slot: Slot) => !slot.exported && slot.status === "review";
export const runnable = (slot: Slot) => !slot.exported && slot.status !== "blocked" && slot.status !== "unsupported";

export const number = (slot: Slot) => slot.index + 1;
export const time = ({ start, end }: Slot) => (end ? `${start}–${end}` : start);
export const slotName = (slot: Slot) => `Slot ${number(slot)}, ${slot.weekday} ${time(slot)}`;

const joined = (items: readonly (string | number)[]) =>
  items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
export const slotList = (indices: readonly number[]) =>
  `${indices.length === 1 ? "slot" : "slots"} ${joined([...indices].sort((a, b) => a - b).map(index => index + 1))}`;

/** The service adds the ID to each staff name, but the ID is shown apart here. */
export const staffName = ({ staff }: Workspace, id: string) => {
  const name = staff[id] ?? "";
  return name.endsWith(id) ? name.slice(0, -id.length).trim() : name;
};

/** Selected or completed slots that share lesson time on a common date. */
export const clashes = (slot: Slot, slots: readonly Slot[], selected: readonly number[]) =>
  (slot.overlaps ?? []).filter(index => index !== slot.index && (slots[index]?.exported || selected.includes(index)));

/** The most slots that can run together, earliest finish first. Failed slots need their own retry. */
export function independent(slots: readonly Slot[]) {
  const chosen: number[] = [];
  const open = slots.filter(slot => runnable(slot) && !failed(slot))
    .sort((a, b) => (a.end ?? a.start).localeCompare(b.end ?? b.start) || a.index - b.index);
  for (const slot of open) if (!clashes(slot, slots, chosen).length) chosen.push(slot.index);
  return chosen.sort((a, b) => a - b);
}

export const retryable = (slots: readonly Slot[]) =>
  slots.filter(slot => failed(slot) && !clashes(slot, slots, []).length).map(({ index }) => index);

function day(date: string | undefined) {
  const value = new Date(`${date}T12:00:00`);
  return Number.isNaN(value.getTime()) ? "" : value.toLocaleDateString("en-CA", { year: "numeric", month: "short", day: "numeric" });
}

export interface DayGroup { key: string; term: string; days: string; dates: string; slots: Slot[] }

/** One group for each term, set of weekdays and date range. */
export function byDay(slots: readonly Slot[]) {
  const groups = new Map<string, DayGroup & { first: number }>();
  for (const slot of slots) {
    const days = slot.weekdays?.length ? slot.weekdays : [slot.weekday];
    const key = JSON.stringify([slot.term, days, slot.date, slot.through]);
    const group = groups.get(key) ?? {
      key, term: slot.term, days: joined(days), first: DAYS.indexOf(days[0] ?? ""), slots: [],
      dates: [day(slot.date), day(slot.through)].filter(Boolean).join(" to "),
    };
    group.slots.push(slot);
    groups.set(key, group);
  }
  const terms = [...new Set(slots.map(({ term }) => term))];
  return [...groups.values()]
    .sort((a, b) => terms.indexOf(a.term) - terms.indexOf(b.term) || a.first - b.first || a.days.localeCompare(b.days))
    .map(({ first: _, ...group }) => ({ ...group, slots: group.slots.sort((a, b) => a.start.localeCompare(b.start) || a.index - b.index) }));
}

/** Answers given now, over those an earlier check stored for this import. The import's own placeholder never counts. */
export function answersFor(slot: Slot, given: Answers | undefined): Answers {
  return { ...slot.choices, ...given };
}

export const unanswered = (existing: readonly Existing[], answers: Answers) =>
  existing.filter(({ class_id }) => !answers[class_id]).length;

/** Bookings in one slot that would keep the same instructor. */
export function rivals(existing: readonly Existing[], answers: Answers, id: string) {
  const own = existing.find(({ class_id }) => class_id === id)?.instructors.map(([iid]) => iid) ?? [];
  if (answers[id] !== "keep") return [];
  return existing.filter(({ class_id, instructors }) => class_id !== id && answers[class_id] === "keep" &&
    instructors.some(([iid]) => own.includes(iid))).map(({ class_id }) => class_id);
}

/** Send every answer by booking. The slot default then applies to nothing. */
export function selectionOf(slots: readonly Slot[], selected: readonly number[], given: Readonly<Record<number, Answers>>): Selection["slots"] {
  return Object.fromEntries(selected.map(index => {
    const slot = slots[index];
    const answers = slot ? answersFor(slot, given[index]) : {};
    const bookings: Record<string, Choice> = {};
    for (const { class_id } of slot?.existing ?? []) {
      const answer = answers[class_id];
      if (!answer) throw new WorkflowError("blocked");
      bookings[class_id] = answer;
    }
    return [index, { default: "reassign", bookings }];
  }));
}
