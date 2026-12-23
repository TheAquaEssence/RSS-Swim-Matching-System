import { useState } from "react";
import type { Adjustment, ReconciledSummary, Workspace } from "../api/generated";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { announce } from "../ui/LiveRegion";
import { Card, Notice } from "../ui/Page";
import { ChangeDialog, Facts } from "./ChangeDialog";
import styles from "./import.module.css";
import { importIssues, plural, recurringStarts, slotTime, timeRange, type Issue } from "./issues";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const PAGE = 12;

type Apply = (changes: Omit<Adjustment, "version">, done: string) => Promise<void>;

export function Choices({ legend, options, chosen, onChange }: {
  legend: string;
  options: readonly { value: string; label: string }[];
  chosen: readonly string[];
  onChange: (chosen: string[]) => void;
}) {
  return (
    <fieldset className={styles.choices}>
      <legend>{legend}</legend>
      {options.map(({ value, label }) => (
        <label key={value}>
          <input
            type="checkbox"
            checked={chosen.includes(value)}
            onChange={(event) => onChange(event.target.checked ? [...chosen, value] : chosen.filter(item => item !== value))}
          />
          {label}
        </label>
      ))}
    </fieldset>
  );
}

function TimeDialog({ issue, apply, onClose }: { issue: Required<Issue>; apply: Apply; onClose: () => void }) {
  const { id, slot } = issue.ask;
  const entry = slot.schedules?.[id];
  const [days, setDays] = useState<string[]>(() => [entry?.applied.days ?? []].flat());
  const [start, setStart] = useState(entry?.applied.start ?? "");
  if (!entry) return null;
  const [hour = NaN, minute = NaN] = start.split(":").map(Number);
  const total = hour * 60 + minute;
  const valid = total <= 23 * 60 + 30;
  const end = [Math.floor((total + 30) / 60), (total + 30) % 60].map(part => String(part).padStart(2, "0")).join(":");
  const local = entry.confirmed_uniform || entry.reason.startsWith("Staff");
  return (
    <ChangeDialog
      title={`${entry.problem ? "Confirm" : "Review"} time for booking ${id}`}
      confirm={valid ? `Use ${start}–${end}` : "Use this time"}
      unavailable={!days.length ? "Choose at least one weekday." : !valid ? "Enter a start time no later than 23:30." : undefined}
      extra={local && <ReturnTime id={id} apply={apply} onClose={onClose} />}
      onConfirm={() => apply({ times: { [id]: { days: WEEKDAYS.filter(day => days.includes(day)), start } } }, `Booking ${id} now uses ${start}–${end}.`)}
      onClose={onClose}
    >
      <Facts items={[["Class", issue.name], ["Recorded time", timeRange(entry.source)],
        ["Reason", entry.problem || entry.reason || "Staff confirmed one start for every listed weekday."]]} />
      <Choices legend="Weekdays" options={WEEKDAYS.map(day => ({ value: day, label: day }))} chosen={days} onChange={setDays} />
      <Field label="Start of the 30-minute lesson">
        {(control) => <input {...control} type="time" value={start} onChange={(event) => setStart(event.target.value)} />}
      </Field>
      <p>Jackrabbit does not change.</p>
    </ChangeDialog>
  );
}

function ReturnTime({ id, apply, onClose }: { id: string; apply: Apply; onClose: () => void }) {
  const [failed, setFailed] = useState(false);
  return (
    <Button
      unavailable={failed ? "Could not return to the source time. Close this dialog and reload the import." : undefined}
      onClick={() => void apply({ times: { [id]: null } }, `Booking ${id} returned to its source time.`).then(onClose, () => setFailed(true))}
    >
      Return to source time
    </Button>
  );
}

function StartsDialog({ report, apply, onClose }: { report: Workspace; apply: Apply; onClose: () => void }) {
  const [chosen, setChosen] = useState<string[]>([]);
  const options = recurringStarts(report).map(({ id, entry }) => ({ value: id, label: `Booking ${id}, ${timeRange(entry.applied)}` }));
  return (
    <ChangeDialog
      title="Confirm shared starts"
      confirm={chosen.length ? `Confirm ${plural(chosen.length, "start")}` : "Confirm starts"}
      unavailable={chosen.length ? undefined : "Choose at least one booking."}
      onConfirm={() => apply({ uniform: chosen }, `${plural(chosen.length, "shared start")} confirmed.`)}
      onClose={onClose}
    >
      <p>Choose each booking whose start applies on every listed weekday. Its duration is checked separately.</p>
      <Choices legend="Bookings" options={options} chosen={chosen} onChange={setChosen} />
    </ChangeDialog>
  );
}

function SwimmersDialog({ issue, apply, onClose }: { issue: Required<Issue>; apply: Apply; onClose: () => void }) {
  const { id, slot } = issue.ask;
  const linked = slot.held_rosters?.[id]?.ids ?? [];
  const [chosen, setChosen] = useState<string[]>([...linked]);
  const options = [...new Set([...linked, ...(slot.suggestions?.[id] ?? [])])];
  const complete = chosen.length >= 1 && chosen.length <= 2 && linked.every(sid => chosen.includes(sid));
  return (
    <ChangeDialog
      title={`Confirm swimmers for booking ${id}`}
      confirm="Confirm swimmers"
      unavailable={complete ? undefined : linked.length ? "Keep every linked swimmer and choose no more than two." : "Choose one or two swimmers."}
      onConfirm={() => apply({ placements: { [id]: chosen } }, `Swimmers confirmed for booking ${id}.`)}
      onClose={onClose}
    >
      <Facts items={[["Class", issue.name], ["Lesson", slotTime(slot)], ["Linked swimmers", linked.join(", ") || "None"]]} />
      <Choices legend="Swimmers whose Current Classes lists this booking"
        options={options.map(sid => ({ value: sid, label: `Swimmer ${sid}${linked.includes(sid) ? ", linked" : ""}` }))}
        chosen={chosen} onChange={setChosen} />
    </ChangeDialog>
  );
}

function QuestionDialog({ issue, report, apply, onClose }: {
  issue: Required<Issue>; report: Workspace; apply: Apply; onClose: () => void;
}) {
  const { kind, id, slot } = issue.ask;
  switch (kind) {
    case "time": return <TimeDialog issue={issue} apply={apply} onClose={onClose} />;
    case "starts": return <StartsDialog report={report} apply={apply} onClose={onClose} />;
    case "swimmers": return <SwimmersDialog issue={issue} apply={apply} onClose={onClose} />;
    case "undo-swimmers":
      return (
        <ChangeDialog title={`Undo swimmers for booking ${id}`} confirm="Undo confirmation" onClose={onClose}
          onConfirm={() => apply({ placements: { [id]: [] } }, `Booking ${id} is held again.`)}>
          <p>The booking returns to its source enrollment and is held.</p>
        </ChangeDialog>
      );
    case "program":
      return (
        <ChangeDialog title={`Confirm program for booking ${id}`} confirm="Include as Ready Set Swim" onClose={onClose}
          onConfirm={() => apply({ lessons: [id] }, `Booking ${id} is included for this import.`)}>
          <Facts items={[["Class", issue.name], ["CAT 1", slot.category || "Blank"], ["Lesson", slotTime(slot)]]} />
          <p>{slot.messages.join(" ")} Cancel to keep it held. Including it applies to this import only and does not change Jackrabbit.</p>
        </ChangeDialog>
      );
  }
}

export function useApply(report: Workspace | undefined): Apply {
  const workflow = useWorkflow();
  return async (changes, done) => {
    if (!report) return;
    await workflow.adjust({ version: report.version, ...changes });
    announce(done);
  };
}

const OUTCOMES = {
  complete: "",
  not_needed: "Every read succeeded.",
  auth_lost: "The sign-in ended before every failed read was tried again.",
  no_source: "The failed reads could not be tried again.",
};

function RetryCard({ retry }: { retry: ReconciledSummary["retry"] }) {
  if (!retry) {
    return <Card><h2>Failed reads</h2><p>This export does not record failed reads, so its blank fields are not confirmed as empty.</p></Card>;
  }
  const files = retry.files.filter(({ eligible }) => eligible);
  return (
    <Card>
      <h2>Failed reads tried again</h2>
      {OUTCOMES[retry.outcome] && <p>{OUTCOMES[retry.outcome]}</p>}
      {!!files.length && (
        <table className={styles.table}>
          <thead><tr>{["File", "Records", "Failed reads", "Recovered", "Still missing"].map(text => <th key={text} scope="col">{text}</th>)}</tr></thead>
          <tbody>
            {files.map(({ file, records, eligible, recovered, unresolved }) => (
              <tr key={file}><th scope="row">{file}</th><td>{records}</td><td>{eligible}</td><td>{recovered}</td><td>{unresolved}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {!!retry.records_without_id && <p>{plural(retry.records_without_id, "record")} had no ID.</p>}
    </Card>
  );
}

function ExcludedCard({ summary }: { summary: ReconciledSummary }) {
  const items = summary.groups.find(({ code }) => code === "excluded")?.items ?? [];
  if (!items.length) return null;
  return (
    <Card>
      <h2>Not matched here</h2>
      <table className={styles.table}>
        <thead><tr><th scope="col">Reason</th><th scope="col">Count</th></tr></thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.code}>
              <th scope="row">
                {item.title}
                {!!item.bookings.length && <span className={styles.note}>{item.bookings.map(([, id]) => id).join(", ")}</span>}
              </th>
              <td>{item.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export function ImportChecks({ report, summary, failed, onRetry }: {
  report: Workspace;
  summary: ReconciledSummary | undefined;
  failed: boolean;
  onRetry: () => void;
}) {
  const [open, setOpen] = useState<Required<Issue> | null>(null);
  const [all, setAll] = useState(false);
  const apply = useApply(report);
  const issues = importIssues(report, summary?.groups ?? []);
  const shown = all ? issues : issues.slice(0, PAGE);
  const notes = report.warnings.filter(text => !text.startsWith("Exporter retry"));
  return (
    <>
      {failed && (
        <Notice tone="danger" action={<Button onClick={onRetry}>Load import summary again</Button>}>
          Could not load the import summary. Some assumptions are not listed.
        </Notice>
      )}
      {!!issues.length && (
        <Card>
          <h2>Check before matching</h2>
          <ul className={styles.issues}>
            {shown.map((issue) => (
              <li key={issue.key}>
                <span><strong>{issue.name}</strong>{issue.where && <span className={styles.note}>{issue.where}</span>}</span>
                <span><strong className={issue.ask ? styles.attention : undefined}>{issue.title}</strong><span className={styles.line}>{issue.detail}</span></span>
                {issue.ask && (
                  <Button aria-label={`${issue.ask.label} ${issue.where || issue.name}`} onClick={() => setOpen(issue as Required<Issue>)}>
                    {issue.ask.label}
                  </Button>
                )}
              </li>
            ))}
          </ul>
          {issues.length > shown.length && <Button variant="link" onClick={() => setAll(true)}>Show {issues.length - shown.length} more</Button>}
        </Card>
      )}
      {summary && (
        <div className={styles.pair}>
          <ExcludedCard summary={summary} />
          <RetryCard retry={summary.retry} />
        </div>
      )}
      {!!notes.length && (
        <Card>
          <details>
            <summary>{plural(notes.length, "note")} from the files</summary>
            <ul className={styles.notes}>{notes.map((text, index) => <li key={index}>{text}</li>)}</ul>
          </details>
        </Card>
      )}
      {open && <QuestionDialog issue={open} report={report} apply={apply} onClose={() => setOpen(null)} />}
    </>
  );
}
