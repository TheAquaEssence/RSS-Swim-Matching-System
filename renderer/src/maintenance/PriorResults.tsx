import { useState } from "react";
import * as api from "../api/generated";
import { useNavigation } from "../navigation";
import { Button } from "../ui/Button";
import { Notice, Page, Summary } from "../ui/Page";
import { facts, members, names, origin, score, slot } from "./results";
import { count, Download, Panel, ReadStatus, RecordList, Split, styles, Table, useCapped, useSnapshot } from "./shared";

const VIEW = "results";
type Week = api.Workspace | api.DatedWeek;
type WeekSlot = api.DatedSlot | api.PendingSlot | api.ReviewedSlot;

const STATES: Record<WeekSlot["status"], string> = {
  ready: "Not matched", unprocessed: "Not matched", unsupported: "Not supported", blocked: "Blocked", review: "To check", complete: "Matched",
};
const PHASES: Record<Week["phase"], string> = {
  preview: "Not matched yet.", running: "Matching is running.", stopping: "Matching is stopping.", paused: "Matching is paused.",
  finished: "Matching finished.",
};
const slotName = (item: WeekSlot) => [item.date || ("weekday" in item && item.weekday), item.start].filter(Boolean).join(" ") || "Unscheduled";

function SlotPanel({ item, onClose }: { item: WeekSlot; onClose: () => void }) {
  const bookings = "results" in item ? Object.entries(item.results) : [];
  const [shown, more] = useCapped(bookings, "booking");
  return (
    <Panel title={slotName(item)} subtitle={STATES[item.status]} onClose={onClose}>
      {item.messages.length > 0 && <ul className={styles.bullets}>{item.messages.map((text) => <li key={text}>{text}</li>)}</ul>}
      {bookings.length > 0 ? (
        <Table label="Bookings in this slot" columns={["Booking", "Swimmers", "Instructor", "Compatibility", "Reason"]}>
          {shown.map(([id, booking]) => (
            <tr key={id}>
              <td><code>{id}</code></td>
              <td>{booking.members.map(({ swimmer_id }) => <div key={swimmer_id}><code>{swimmer_id}</code></div>)}</td>
              <td>{booking.instructor ? <>{booking.name} <code>{booking.instructor}</code></> : "Unassigned"}</td>
              <td>{score(booking.score)}</td>
              <td>{booking.reason}</td>
            </tr>
          ))}
        </Table>
      ) : <p>{item.assigned_groups} of {count(item.bookings, "booking")} assigned. The booking details are in the downloaded assignments.</p>}
      {more}
    </Panel>
  );
}

function SingleRun({ result }: { result: api.PriorResult }) {
  const { goTo } = useNavigation();
  const [shown, more] = useCapped(result.matches, "booking");
  const { filled_classes_export: filled, pdf } = result.result_files;
  return (
    <section className={styles.section}>
      <div className={styles.toolbar}>
        <h2>Latest single slot</h2>
        <Button onClick={() => goTo("explanations")}>Open explanations</Button>
        {filled && <Download href={filled} name="classes_filled.csv">Download assignments CSV</Download>}
        {pdf && <Download href={pdf} name="matching_report.pdf">Download report PDF</Download>}
      </div>
      {result.summary && <Summary items={facts(result.summary)} />}
      {result.summary?.shortage && <Notice tone="warning"><p>{result.summary.shortage.message}</p></Notice>}
      {result.warnings && result.warnings.length > 0 && (
        <Notice tone="warning"><ul className={styles.bullets}>{result.warnings.map((text) => <li key={text}>{text}</li>)}</ul></Notice>
      )}
      <Table label="Assignments in the latest single slot" columns={["Swimmers", "Instructor", "Lesson", "Matched by", "Compatibility", "Review"]}>
        {shown.map((match, index) => (
          <tr key={`${match.class_id} ${index}`}>
            <td>{names(match)}<br /><code>{members(match).map(({ id }) => id).join(", ")}</code></td>
            <td>{match.instructor_name}<br /><code>{match.instructor_id}</code></td>
            <td>{slot(match)}</td>
            <td>{origin(match.match_type)}</td>
            <td>{score(match.compatibility_score)}</td>
            <td>{match.review_label ?? "Not recorded"}</td>
          </tr>
        ))}
        {result.unassigned.map((item, index) => (
          <tr key={`unassigned ${index}`}>
            <td>{item.swimmer_name}<br /><code>{item.swimmer_id}</code></td>
            <td>Unassigned</td>
            <td colSpan={4}>{item.reason ?? "Not recorded"}</td>
          </tr>
        ))}
      </Table>
      {more}
    </section>
  );
}

function WeekResult({ week, openSlot, onOpen }: { week: Week; openSlot: number | undefined; onOpen: (index: number) => void }) {
  const { goTo } = useNavigation();
  const base = `/api/weekly/${week.id}`;
  const report = (kind: string, extension: string) => week.shared
    && `${base}/reports/${kind}.${extension}?${new URLSearchParams({ version: week.version })}`;
  const matched = week.slots.some((item) => item.exported);
  const editable = week.shared && !week.readonly;
  return (
    <section className={styles.section}>
      <div className={styles.toolbar}>
        <h2>Latest week</h2>
        {editable && <Button onClick={() => goTo("review")}>Open Review</Button>}
      </div>
      <p>{week.monday && `Week of ${week.monday}. `}{PHASES[week.phase]}
        {week.shared && week.readonly && " Recovered after a restart. It can be read and downloaded, not changed."}</p>
      {week.error && <Notice tone="danger"><p>{week.error}</p></Notice>}
      {week.warnings.length > 0 && (
        <Notice tone="warning"><ul className={styles.bullets}>{week.warnings.map((text) => <li key={text}>{text}</li>)}</ul></Notice>
      )}
      <div className={styles.toolbar}>
        {matched && <Download href={`${base}/assignments.csv`} name="weekly_assignments.csv">Download assignments CSV</Download>}
        <Download href={`${base}/summary.csv`} name="weekly_summary.csv">Download summary CSV</Download>
        {matched && week.shared && ([["assignment", "assignments"], ["analysis", "analysis"], ["unassigned", "unassigned"]] as const).map(([kind, text]) => (
          <Download key={kind} href={report(kind, "pdf") || ""} name={`weekly_${text}.pdf`}>Download {text} PDF</Download>
        ))}
      </div>
      <RecordList
        label="Slots in the latest week"
        what="slot"
        rows={week.slots.map((item, index) => ({
          key: String(index), title: slotName(item),
          detail: `${STATES[item.status]}. ${item.assigned_groups} of ${count(item.bookings, "booking")} assigned`,
          flag: item.status === "blocked" && "Blocked",
        }))}
        openKey={openSlot === undefined ? undefined : String(openSlot)}
        onOpen={(key) => onOpen(Number(key))}
        empty="This week has no slots."
      />
    </section>
  );
}

/** Saved results only. Nothing here starts a run or changes an assignment. */
export function PriorResultsView() {
  const [open, setOpen] = useState<{ week: string; index: number }>();
  const single = useSnapshot(VIEW, "latest result", (signal) => api.latestResult({}, signal));
  const weekly = useSnapshot(VIEW, "latest week", (signal) => api.weekStatus({}, signal));
  const week = weekly.data && "id" in weekly.data ? weekly.data as Week : undefined;
  const item = open && week?.id === open.week ? week.slots[open.index] : undefined;
  const none = single.data?.has_result === false && weekly.data && !week;
  return (
    <Page
      fill
      title="Prior results"
      actions={<Button onClick={() => void Promise.all([single.reload(), weekly.reload()])}>Refresh results</Button>}
    >
      <Split panel={open && item && <SlotPanel key={`${open.week} ${open.index}`} item={item} onClose={() => setOpen(undefined)} />}>
        <ReadStatus of={weekly} subject="the latest week" />
        <ReadStatus of={single} subject="the latest single slot" />
        {none && <p className={styles.none}>No saved results. They appear here after matching and stay available after a restart.</p>}
        {week && <WeekResult week={week} openSlot={item && open?.index} onOpen={(index) => setOpen({ week: week.id, index })} />}
        {single.data?.has_result && <SingleRun result={single.data} />}
      </Split>
    </Page>
  );
}
