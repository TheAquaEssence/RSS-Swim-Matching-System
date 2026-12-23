import type { Booking, Issue, MemberNeeds, Proposal, ReviewedSlot, ReviewEvidence, Workspace } from "../api/generated";
import { ageText, coverage, issueText, issueTitle, needsAnswer, records, type ReviewRecord } from "./reviewData";

// Describes a preview. The service already decided what may change and what every result is.

export interface Names {
  swimmer: (id: string) => string;
  booking: (slot: number, id: string) => string;
  instructor: (id: string) => string;
}

export function namesFor(report: Workspace, evidence: ReviewEvidence | undefined, instructor: Names["instructor"]): Names {
  const known = new Map(evidence?.slots.flatMap(({ bookings }) => Object.values(bookings).flat())
    .map(({ swimmer_id, name }) => [swimmer_id, name]));
  const swimmer = (id: string) => known.get(id) || `Swimmer ${id}`;
  return {
    swimmer, instructor,
    booking: (index, id) => {
      const slot = report.slots[index];
      const ids = slot?.held_rosters?.[id]?.ids ?? slot?.membership?.[id] ?? [];
      return ids.map(swimmer).join(" and ") || `Booking ${id}`;
    },
  };
}

export type Outcome = "New" | "Reopened" | "Acknowledged" | "Resolved" | "Still acknowledged";
export interface WarningRow { key: string; slot: number; booking: string; outcome: Outcome; title: string; text: string; required: boolean }
export interface BookingRow {
  slot: number;
  id: string;
  before: ReviewRecord;
  after: ReviewRecord;
  /** The instructor stays, but no longer meets every requirement. */
  invalid: string | undefined;
}

const scores = ({ members }: Booking) => members.map(({ swimmer_id, score }) => `${swimmer_id}/${score}`).join();

function outcome(before: Issue | undefined, after: Issue): Outcome | undefined {
  if (!before) return "New";
  if (before.acknowledged) return after.acknowledged ? "Still acknowledged" : "Reopened";
  return after.acknowledged ? "Acknowledged" : undefined;
}

function warnings(before: ReviewRecord, after: ReviewRecord): WarningRow[] {
  const prior = new Map(before.booking.issues.map((issue) => [issue.code, issue]));
  const row = (issue: Issue, record: ReviewRecord, result: Outcome): WarningRow => {
    const { swimmer, text } = issueText(issue, record);
    return {
      key: `${record.slot.index}/${record.id}/${issue.code}`, slot: record.slot.index, booking: record.id, outcome: result,
      title: issueTitle(issue, record.booking), text: swimmer ? `${swimmer}: ${text}` : text, required: needsAnswer(issue),
    };
  };
  const found = after.booking.issues.flatMap((issue) => {
    const result = outcome(prior.get(issue.code), issue);
    prior.delete(issue.code);
    return result && issue.level !== "info" ? [row(issue, after, result)] : [];
  });
  return [...found, ...[...prior.values()].filter(({ level }) => level !== "info").map((issue) => row(issue, before, "Resolved"))];
}

export interface Totals {
  bookings: string;
  swimmers: string;
  assessed: string;
  /** Null when nobody is assessed or the slots are outdated. */
  compatibility: number | null;
  outdated: boolean;
  /** Swimmers who keep the instructor that their history confirms. */
  continuity: number;
  needsAnswer: number;
}

function totals(list: readonly ReviewRecord[]): Totals {
  const counts = coverage(list);
  return {
    bookings: `${counts.assignedBookings} of ${counts.bookings}`, swimmers: `${counts.assignedSwimmers} of ${counts.swimmers}`,
    assessed: `${counts.assessed} of ${counts.scored}`, compatibility: counts.compatibility, outdated: list.some(({ slot }) => slot.stale),
    continuity: list.filter(({ invalid }) => !invalid).reduce((sum, { booking }) => sum +
      Object.values(booking.history).filter(({ instructor_id }) => instructor_id === booking.instructor).length, 0),
    needsAnswer: list.reduce((sum, { booking }) => sum + booking.issues.filter((issue) => needsAnswer(issue) && !issue.acknowledged).length, 0),
  };
}

const list = (report: Workspace, slots: readonly ReviewedSlot[], evidence: ReviewEvidence | undefined) =>
  records({ ...report, slots: [...slots] }, evidence);

/** Compare matched slots by booking. Slots without a result have nothing to compare. */
export function compare(report: Workspace, next: readonly (ReviewedSlot | Proposal["slots"][number]["proposed"])[], evidence: ReviewEvidence | undefined) {
  const pairs = next.flatMap((after) => {
    const before = report.slots[after.index];
    return after.exported && before?.exported ? [{ before, after }] : [];
  });
  const before = list(report, pairs.map((pair) => pair.before), evidence);
  const after = list(report, pairs.map((pair) => pair.after), evidence);
  const prior = new Map(before.map((record) => [`${record.slot.index}/${record.id}`, record]));
  const joined = after.flatMap((record) => {
    const old = prior.get(`${record.slot.index}/${record.id}`);
    return old ? [{ before: old, after: record }] : [];
  });
  return {
    before: totals(before), after: totals(after),
    bookings: joined.flatMap((pair): BookingRow[] => {
      const { booking, invalid } = pair.after;
      const old = pair.before.booking;
      const changed = old.instructor !== booking.instructor || old.lock !== booking.lock || scores(old) !== scores(booking) || pair.before.invalid !== invalid;
      return changed ? [{ slot: pair.after.slot.index, id: pair.after.id, ...pair, invalid }] : [];
    }),
    warnings: joined.flatMap((pair) => warnings(pair.before, pair.after)),
  };
}

const NEEDS = { baby: "baby", adult: "adult", adapted: "adapted" } as const;
const joined = new Intl.ListFormat("en", { type: "conjunction" });

/** One swimmer on the dates of one booking. */
export function needsText({ age_months, age_source, needs, adapted }: MemberNeeds) {
  const age = age_months === null ? "Age unknown" : ageText(age_months) + (age_source === "age" ? ", from supplied age" : "");
  const qualifications = needs.length
    ? `${joined.format(needs.map((need) => NEEDS[need]))} qualification${needs.length > 1 ? "s" : ""}${adapted === "unknown" ? " (adapted needs unknown)" : ""}`
    : "no special qualification";
  return `${age}, ${qualifications}`;
}

const REASONS: Readonly<Record<string, string>> = {
  "Outdated. Regenerate first.": "Outdated. Match the slot again first",
  "Choose the whole slot": "The whole slot is needed",
  "Review first": "Has warnings to check first",
  "Existing value retained": "Already has a value, which stays",
  "No matching concern to acknowledge": "Nothing to acknowledge",
  "Acknowledge required concerns": "Has a warning to acknowledge first",
  "Correct invalid bookings": "Not eligible. Correct it or match the slot again first",
};
export const exclusionText = (reason: string) => REASONS[reason] ?? reason;
