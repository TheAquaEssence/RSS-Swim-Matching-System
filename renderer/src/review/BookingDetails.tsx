import type { ReactNode } from "react";
import type { Decision, Issue, PastTeaching, ReviewEvidence, SwimmerEvidence, Workspace } from "../api/generated";
import { slotName } from "../slots/slots";
import { Icon } from "../ui/Icon";
import { Notice } from "../ui/Page";
import { Help } from "../ui/Tooltip";
import { bookingName, LOCK_ORIGIN, type BookingItem } from "./models";
import styles from "./review.module.css";
import { ageText, free, issueText, issueTitle, needsAnswer, percent, swimmerName, type ReviewRecord } from "./reviewData";

export interface ReviewContext {
  report: Workspace;
  record: ReviewRecord;
  instructor: (id: string) => string;
  /** Selected in the list, also when the filters hide them. */
  selected: ReadonlySet<string>;
  /** Why this booking cannot change now. */
  unavailable: string | undefined;
}

/** Controls that later work adds to the evidence. Without them, Review only explains. */
export interface ReviewActions {
  /** Below the instructor and the reason. */
  booking?: (context: ReviewContext) => ReactNode;
  /** Under one warning, open or acknowledged. */
  issue?: (context: ReviewContext, issue: Issue) => ReactNode;
  /** Under one swimmer's details and teaching history. */
  swimmer?: (context: ReviewContext, swimmer: string) => ReactNode;
}

const listed = new Intl.ListFormat("en", { type: "conjunction" });
const NONE = "Insufficient information";
const score = (value: number | null) => (value === null ? NONE : percent(value));
const UNITS = { actual: "taught", scheduled: "scheduled", reported: "reported" } as const;
const lessons = (counts: Readonly<Record<string, number>>) => listed.format(Object.entries(UNITS)
  .flatMap(([kind, label]) => (counts[kind] ? [`${counts[kind]} ${counts[kind] === 1 ? "lesson" : "lessons"} ${label}`] : [])));
export const SOURCES = { database: "Saved history", csv: "History file", none: "No history" } as const;

export function day(value: string) {
  const date = new Date(value.length === 10 ? `${value}T12:00` : value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("en-CA", { year: "numeric", month: "short", day: "numeric" });
}

function Facts({ items }: { items: readonly (readonly [string, ReactNode] | false | "" | undefined | null)[] }) {
  return (
    <dl className={styles.facts}>
      {items.filter(item => !!item).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  );
}

function decisionText(fact: Decision, instructor: (id: string) => string) {
  const other = ` The alternative was ${instructor(fact.alternative_instructor_id)}, ${score(fact.alternative_score)}.`;
  const known = (value: number | undefined) => score(value ?? null);
  if (fact.code === "fairness") {
    return `Raised the lowest score in this slot from ${known(fact.original_minimum)} to ${known(fact.minimum)}. ` +
      `The slot average went from ${known(fact.maximum_average)} to ${known(fact.average)}.${other}`;
  }
  if (fact.code === "familiarity") {
    return `Chosen for familiarity, within ${fact.threshold} points of the best possible score. The gap is ${Number(fact.gap?.toFixed(1))} points.${other}`;
  }
  return `Changed so another swimmer in this slot could keep a familiar instructor.${other}`;
}

const HISTORY = {
  confirmed: "Confirmed", disputed: "Disputed", unverified: "Not verified", inactive: "No current instructor", absent: "No history",
} as const;
const USE = {
  counted: "", link: "Not counted", missed: "Not taught", unknown: "Not counted", excluded: "Left out by staff",
} as const;

function Past({ item, instructor }: { item: PastTeaching; instructor: (id: string) => string }) {
  const { first, last, covers } = item;
  const dates = first && last ? (first.slice(0, 10) === last.slice(0, 10) ? day(first) : `${day(first)} to ${day(last)}`) : "No lesson dates";
  return (
    <li>
      <strong>{instructor(item.instructor_id)}</strong>, {item.term}
      <span className={styles.muted}>{item.evidence.replace(/\.$/, "")}. {dates}.</span>
      {(covers > 0 || USE[item.state] || (item.corrected && item.state !== "excluded")) && (
        <span className={styles.muted}>
          {[covers > 0 && `${covers} as cover, which does not change the current instructor`, USE[item.state],
            item.corrected && item.state !== "excluded" && "Corrected by staff"].filter(Boolean).join(". ")}.
        </span>
      )}
    </li>
  );
}

function Swimmer({ record, id, known, instructor, children }: {
  record: ReviewRecord; id: string; known: SwimmerEvidence | undefined; instructor: (id: string) => string; children: ReactNode;
}) {
  const { booking } = record;
  const used = booking.history[id];
  const familiar = booking.instructor && used?.instructor_id !== booking.instructor && used?.familiar.includes(booking.instructor);
  return (
    <section className={styles.block} aria-label={swimmerName(record, id)}>
      <h3>{swimmerName(record, id)}</h3>
      <Facts items={[
        ["Swimmer ID", <span className={styles.mono}>{id}</span>],
        known && ["Birth date", known.dob ? day(known.dob) : "Not recorded"],
        known && ["Age at lesson", known.age_months === null ? "Unknown" : ageText(known.age_months) + (known.age_source === "age" ? ", from supplied age" : "")],
        known && ["Instructor needs", known.needs.length
          ? `${listed.format(known.needs.map((need, index) => (index ? need : need[0]?.toUpperCase() + need.slice(1))))} qualification${known.needs.length > 1 ? "s" : ""}${
            known.adapted === "unknown" ? ". Adapted needs are unknown, so it is required as a precaution" : ""}`
          : "No special qualification"],
        known && ["Personality", known.personality ?? "Not assessed"],
        !!known?.corrected.length && ["Corrected here", listed.format(known.corrected.map(field => FIELDS[field] ?? field))],
      ]} />
      <h4>Teaching history</h4>
      {known ? (
        <>
          <p>
            <strong>{HISTORY[known.history.state]}</strong>
            {known.history.instructor_id && `: ${instructor(known.history.instructor_id)}, ${lessons(known.history.counts)}`}
          </p>
          <p className={styles.muted}>{known.history.explanation}</p>
          {used && booking.instructor && (
            <p>{used.instructor_id === booking.instructor ? "This booking keeps the current instructor."
              : `This booking changes the instructor${familiar ? " to someone who has taught this swimmer before" : ""}.`}</p>
          )}
          {known.history.records.length > 0 && (
            <>
              <ul className={styles.records} aria-label={`Past teaching for ${swimmerName(record, id)}`}>
                {known.history.records.map((item) => (
                  <Past key={`${item.instructor_id}/${item.term}/${item.state}`} item={item} instructor={instructor} />
                ))}
              </ul>
              {!known.history.ordered && known.history.records.length > 1 && (
                <p className={styles.muted}>Some records have no lesson dates, so their order is unknown.</p>
              )}
            </>
          )}
        </>
      ) : used ? <p>{instructor(used.instructor_id)}, {lessons(used.counts)}</p> : <p className={styles.muted}>Not loaded.</p>}
      {children}
    </section>
  );
}

export const FIELDS: Readonly<Record<string, string>> = {
  age: "age", dob: "birth date", swimmer_type_id: "personality", has_special_needs: "adapted needs", history: "teaching history",
};

function Eligibility({ record, bookings, instructor, follow }: {
  record: ReviewRecord; bookings: readonly BookingItem[]; instructor: (id: string) => string; follow: (id: string) => void;
}) {
  const { eligible, competing } = record.booking;
  const open = free(record.booking);
  if (eligible === null || open === null) return null;
  return (
    <section className={styles.block} aria-label="Eligible instructors">
      <h3>
        {eligible} qualified, {open} free{" "}
        <Help about="qualified and free" text="Qualified instructors meet every requirement of this booking. Free instructors have no other booking in this slot." />
      </h3>
      {eligible > 0 && !!competing.length && (
        <ul className={styles.records}>
          {competing.map((id) => {
            const other = bookings.find((booking) => booking.id === id);
            const holder = record.slot.results[id]?.instructor;
            return (
              <li key={id}>
                {holder && <strong>{instructor(holder)}</strong>}
                <span>
                  Teaches{" "}
                  {other ? <button type="button" className={styles.link} data-follow={id} onClick={() => follow(id)}>{bookingName(other)}</button> : `booking ${id}`}
                </span>
                {other?.lock && <span className={styles.lock}><Icon name="lock" />{LOCK_ORIGIN[other.lock]}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

const LEVELS = { block: "Must be fixed", required: "Needs an answer", suggested: "Worth a check", info: "For information" } as const;

/** Everything the service recorded about one booking. No rule or ranking is repeated here. */
export function BookingDetails({ context, item, bookings, evidence, follow, actions }: {
  context: ReviewContext;
  item: BookingItem;
  bookings: readonly BookingItem[];
  evidence: ReviewEvidence | undefined;
  follow: (id: string) => void;
  actions: ReviewActions;
}) {
  const { record, instructor } = context;
  const { booking, slot, members, id } = record;
  const pair = members.length === 2;
  const assessed = booking.members.filter(({ score: value }) => value !== null).length;
  const issues = [...booking.issues].sort((a, b) =>
    Number(a.acknowledged) - Number(b.acknowledged) || Number(needsAnswer(b)) - Number(needsAnswer(a)) || Number(a.level === "info") - Number(b.level === "info"));
  const draw = slot.score_summary.shortage;
  const drawn = draw && draw.affected.includes(id) ? draw : undefined;
  const profile = evidence?.instructors[booking.instructor];
  return (
    <>
      <section className={styles.block} aria-label="Assignment">
        {slot.finalized && <Notice>Finalized. This booking cannot change.</Notice>}
        {slot.stale && !record.invalid && <Notice tone="danger">Outdated. A correction changed what this slot was matched with.</Notice>}
        {record.invalid && <Notice tone="danger">The assigned instructor is not eligible. {record.invalid}</Notice>}
        <h3 className={styles.instructor}>{item.instructor?.name ?? (record.held ? "Held" : "Unassigned")}</h3>
        {item.lock && <p className={styles.lock}><Icon name="lock" />{LOCK_ORIGIN[item.lock]}</p>}
        {booking.instructor && (
          <Facts items={[
            ...booking.members.map(({ swimmer_id, score: value }) =>
              [pair ? swimmerName(record, swimmer_id) : "Compatibility", score(value)] as const),
            pair && booking.score !== null && [assessed === 1 ? "Pair, one of two assessed" : "Pair", percent(booking.score)],
          ]} />
        )}
        {/* An open booking already has this text in its first warning, with the next step. */}
        {!issues.some(({ text }) => text.startsWith(booking.reason)) && <p className={styles.reason}>{booking.reason}</p>}
        {actions.booking?.(context)}
      </section>
      {issues.length > 0 && (
        <section className={styles.block} aria-label="Warnings">
          {issues.map((issue) => {
            const { swimmer, text } = issueText(issue, record);
            return (
              <div key={issue.code} className={styles.issue} data-level={issue.acknowledged ? "done" : needsAnswer(issue) ? "required" : issue.level}>
                <h3>{issueTitle(issue, booking)}</h3>
                <p className={styles.muted}>{issue.acknowledged ? "Acknowledged" : LEVELS[issue.level]}</p>
                <p>{swimmer && <strong>{swimmer}: </strong>}{text}</p>
                {actions.issue?.(context, issue)}
              </div>
            );
          })}
        </section>
      )}
      <Eligibility record={record} bookings={bookings} instructor={instructor} follow={follow} />
      {(booking.decisions.length > 0 || booking.tied || drawn) && (
        <section className={styles.block} aria-label="Matching decisions">
          <h3>Matching decisions</h3>
          {booking.decisions.map((fact) => <p key={fact.code}>{decisionText(fact, instructor)}</p>)}
          {drawn ? <p>{drawn.term && `Term used: ${drawn.term}. `}{drawn.message}</p>
            : booking.tied && <p>This booking had the same priority as others for limited staff.</p>}
        </section>
      )}
      {members.map((sid) => (
        <Swimmer key={sid} record={record} id={sid} known={record.swimmers.get(sid)} instructor={instructor}>
          {actions.swimmer?.(context, sid)}
        </Swimmer>
      ))}
      {profile && (
        <section className={styles.block} aria-label="Instructor profile">
          <h3>{instructor(booking.instructor)}</h3>
          <Facts items={[
            ["Instructor ID", <span className={styles.mono}>{booking.instructor}</span>],
            ["Qualifications", profile.qualifications.length ? listed.format(profile.qualifications) : "None recorded"],
            !!profile.unrecorded.length && ["Not recorded", listed.format(profile.unrecorded)],
            ["Colors", listed.format(profile.colors) || "Not recorded"],
            ["Styles", listed.format(profile.styles) || "Not recorded"],
            profile.captain && ["Role", "Team captain"],
          ]} />
        </section>
      )}
      <section className={styles.block} aria-label="Booking record">
        <h3>Booking</h3>
        <Facts items={[
          ["Booking ID", <span className={styles.mono}>{id}</span>],
          ["Type", { private: "Private", "semi-private": "Semi-private", unknown: "Unknown" }[item.type]],
          ["Slot", `${slotName(slot)}, ${slot.term}`],
          ["Imported with", booking.original.length ? listed.format(booking.original.map(([iid]) => instructor(iid))) : "No instructor"],
          evidence && ["History used", [SOURCES[evidence.source], ...evidence.terms].join(", ")],
        ]} />
      </section>
    </>
  );
}
