import type { Booking, Issue, ReviewedSlot, ReviewEvidence, SwimmerEvidence, Workspace } from "../api/generated";
import type { Slot } from "../import/issues";
import { byDay, failed, isRunning, number, staffName, time } from "../slots/slots";
import type { AttentionItem, BookingItem, SlotItem, SwimmerItem } from "./models";

// Display only. Eligibility, scores, reasons and history states all come from the service.

export interface ReviewRecord {
  slot: ReviewedSlot;
  id: string;
  booking: Booking;
  members: readonly string[];
  /** Empty until the evidence loads, or when it cannot be read. */
  swimmers: ReadonlyMap<string, SwimmerEvidence>;
  /** Why the assigned instructor no longer fits, after a correction. */
  invalid: string | undefined;
  held: boolean;
}

/** Scores have at most one decimal, as in the reports. */
export const percent = (value: number) => `${Number(value.toFixed(1))}%`;

export function ageText(months: number) {
  const years = Math.floor(months / 12);
  const rest = months % 12;
  if (years >= 4) return `${years} y`;
  return [years && `${years} y`, (rest || !years) && `${rest} m`].filter(Boolean).join(" ");
}

export function records(report: Workspace, evidence: ReviewEvidence | undefined): ReviewRecord[] {
  const found = new Map(evidence?.slots.map(({ index, bookings }) => [index, bookings]));
  return report.slots.flatMap(slot => (slot.exported ? Object.entries(slot.results).map(([id, booking]): ReviewRecord => ({
    slot, id, booking,
    members: slot.held_rosters?.[id]?.ids ?? slot.membership[id] ?? [],
    swimmers: new Map(found.get(slot.index)?.[id]?.map(item => [item.swimmer_id, item])),
    invalid: slot.invalid?.[id],
    held: !booking.instructor && booking.issues.some(({ level }) => level === "block"),
  })) : []));
}

export const swimmerName = (record: ReviewRecord, id: string) => record.swimmers.get(id)?.name || `Swimmer ${id}`;

/** Two people can share a name. Their IDs then tell them apart. */
export function instructorNames(report: Workspace, evidence: ReviewEvidence | undefined) {
  const names = new Map<string, string>();
  for (const id of new Set([...report.pool, ...Object.keys(report.staff), ...Object.keys(evidence?.instructors ?? {})])) {
    names.set(id, staffName(report, id) || evidence?.instructors[id]?.name || "");
  }
  const shared = Map.groupBy(names.values(), name => name);
  return (id: string) => {
    const name = names.get(id);
    return !name ? `Instructor ${id}` : (shared.get(name)?.length ?? 0) > 1 ? `${name} (${id})` : name;
  };
}

/** Eligible instructors without another booking in this slot, as the service counted them. */
export const free = ({ eligible, competing }: Booking) => (eligible === null ? null : Math.max(0, eligible - competing.length));

const AGE: Readonly<Record<string, string>> = {
  invalid_dob: "Check date of birth", age_conflict: "Ages disagree", age_failed: "Age missing", age_unknown: "Age missing",
  age_fallback: "Birth date missing",
};
const TITLES: Readonly<Record<string, string>> = {
  shortage_draw: "Place was drawn", continuity: "Continuity dispute", time_adjusted: "Time adjusted", booking_type_unknown: "Type unknown",
  assignment_disagreement: "Instructor sources differ", recurring_days: "Several weekdays", placement_confirmed: "Placement confirmed",
};

export function shortage(booking: Booking) {
  const { reason_code, eligible } = booking;
  if (reason_code === "missing_required_information") return "Information missing";
  if (reason_code === "pair_limits") return "Pair not verified";
  if (eligible === 0) return reason_code === "capacity_shortage" ? "No usable instructor" : "Nobody qualified";
  if (eligible === null) return "Unassigned";
  return free(booking) ? "Qualified instructor free" : "Nobody free";
}

/** A short name for a warning. An unfamiliar code keeps the first sentence the service wrote. */
export function issueTitle(issue: Issue, booking: Booking) {
  const [code = "", sid, flag = ""] = issue.code.split("/");
  if (code === "unassigned") return shortage(booking);
  if (code === "fit") return booking.members.find(({ swimmer_id }) => swimmer_id === sid)?.label ?? "Check compatibility";
  if (code === "age") return AGE[flag] ?? "Check age";
  if (code === "support") return issue.text.includes("requirement unknown") ? "Adapted needs unknown" : "Adapted needs";
  if (code === "pair_age") return sid === "over" ? "Over 2 years apart" : "Age gap unknown";
  return TITLES[code] ?? (issue.text.split(". ")[0] || "Check this booking");
}

/** The service starts some texts with a swimmer ID. The name is shown instead. */
export function issueText(issue: Issue, record: ReviewRecord) {
  const id = record.members.find(member => issue.text.startsWith(`${member} · `));
  return { swimmer: id ? swimmerName(record, id) : undefined, text: id ? issue.text.slice(id.length + 3) : issue.text };
}

const needsAnswer = ({ level }: Issue) => level === "block" || level === "required";
export const openIssues = ({ booking }: ReviewRecord) => booking.issues.filter(({ level, acknowledged }) => level !== "info" && !acknowledged)
  .sort((a, b) => Number(needsAnswer(b)) - Number(needsAnswer(a)));
export { needsAnswer };

function attention(record: ReviewRecord): AttentionItem[] {
  const labels = new Map<string, boolean>();
  if (record.invalid) labels.set("Not eligible", true);
  for (const issue of openIssues(record)) {
    const label = issueTitle(issue, record.booking);
    labels.set(label, labels.get(label) || needsAnswer(issue));
  }
  return [...labels].map(([label, required]) => ({ label, required }));
}

export const LOCKS = { "": null, Keep: "kept", "Manual choice": "manual", "Staff lock": "staff", Confirmed: "confirmed" } as const;
const TYPES = { private: "private", "semi-private": "semi-private" } as const;

export function toBooking(record: ReviewRecord, instructor: (id: string) => string): BookingItem {
  const { slot, id, booking, members } = record;
  const type = slot.types?.[id] ?? "";
  return {
    id, slotId: String(slot.index), held: record.held, lock: LOCKS[booking.lock],
    type: TYPES[type as keyof typeof TYPES] ?? "unknown",
    instructor: booking.instructor ? { id: booking.instructor, name: instructor(booking.instructor) } : null,
    attention: attention(record),
    swimmers: members.map((sid): SwimmerItem => {
      const known = record.swimmers.get(sid);
      const score = booking.members.find(({ swimmer_id }) => swimmer_id === sid)?.score ?? null;
      const previous = known ? known.history.instructor_id : booking.history[sid]?.instructor_id ?? null;
      return {
        id: sid, name: swimmerName(record, sid), compatibility: score === null ? null : Number(score.toFixed(1)),
        age: known?.age_months == null ? null : ageText(known.age_months),
        previousInstructor: previous ? instructor(previous)
          : known?.history.state === "disputed" ? "Disputed" : known?.history.state === "unverified" ? "Not verified" : null,
      };
    }),
  };
}

const plain = (text: string, tone?: "warning" | "danger") => ({ state: { text, ...(tone ? { tone } : {}) } });

function slotState(slot: Slot, report: Workspace): Pick<SlotItem, "state"> {
  if (slot.exported) {
    const invalid = Object.keys(slot.invalid ?? {}).length;
    const open = Object.values(slot.results).filter(({ instructor }) => !instructor).length - slot.held;
    if (slot.stale) return plain("Outdated", "danger");
    if (invalid) return plain(`${invalid} not eligible`, "danger");
    if (slot.finalized) return plain("Finalized");
    const parts = [slot.held > 0 && `${slot.held} held`, open > 0 && `${open} unassigned`].filter(Boolean);
    return parts.length ? plain(parts.join(", "), "warning") : {};
  }
  if (isRunning(report) && report.active === slot.index) return plain("Matching…");
  if (failed(slot)) return plain("Failed", "danger");
  if (slot.status === "blocked") return plain("Blocked", "warning");
  return plain(slot.status === "ready" ? "Waiting" : "Not matched");
}

/** Rail order: term, weekday, time. A heading names the term or dates only when the weekday is not enough. */
export function toSlots(report: Workspace): SlotItem[] {
  const groups = byDay(report.slots.filter(({ status }) => status !== "unsupported"));
  const same = (test: (group: (typeof groups)[number]) => string) => Map.groupBy(groups, test);
  const days = same(({ days: text }) => text);
  const terms = same(({ days: text, term }) => `${text}, ${term}`);
  return groups.flatMap(({ days: text, term, dates, slots }) => {
    const withTerm = `${text}, ${term}`;
    const day = days.get(text)?.length === 1 ? text : terms.get(withTerm)?.length === 1 ? withTerm : `${withTerm}, ${dates}`;
    return slots.map((slot): SlotItem => ({
      id: String(slot.index), name: String(number(slot)), day, time: time(slot), ...slotState(slot, report),
    }));
  });
}

export interface Coverage {
  bookings: number;
  assignedBookings: number;
  swimmers: number;
  assignedSwimmers: number;
  assessed: number;
  /** Assigned swimmers in slots whose scores still apply. */
  scored: number;
  /** Weighted by assessed swimmers. Null means nobody was assessed. */
  compatibility: number | null;
}

/** Counts come from the listed bookings. Scores come from the service's own slot averages. */
export function coverage(list: readonly ReviewRecord[]): Coverage {
  const assigned = list.filter(({ booking, invalid }) => booking.instructor && !invalid);
  const swimmers = (items: readonly ReviewRecord[]) => items.reduce((sum, { members }) => sum + members.length, 0);
  const slots = [...new Set(list.map(({ slot }) => slot))].filter(({ stale }) => !stale).map(({ score_summary }) => score_summary);
  const assessed = slots.reduce((sum, { assessed_swimmers }) => sum + assessed_swimmers, 0);
  const total = slots.reduce((sum, { assessed_swimmers, average_compatibility }) => sum + assessed_swimmers * (average_compatibility ?? 0), 0);
  return {
    bookings: list.length, assignedBookings: assigned.length, swimmers: swimmers(list), assignedSwimmers: swimmers(assigned),
    assessed, scored: slots.reduce((sum, slot) => sum + slot.assessed_swimmers + slot.unassessed_swimmers, 0),
    compatibility: assessed ? total / assessed : null,
  };
}

/** Why bookings cannot change now, or nothing when they can. */
export function changesBlocked(report: Workspace, slot?: ReviewedSlot) {
  if (report.readonly) return "These are results from the last session. Import the files again to change them.";
  if (isRunning(report)) return "Wait for matching to finish.";
  if (report.phase !== "finished") return "Finish or leave the remaining slots first.";
  if (slot?.finalized) return "This slot is finalized.";
  return undefined;
}
