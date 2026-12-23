import { useQuery } from "@tanstack/react-query";
import { Fragment, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useStore } from "zustand";
import { downloadReport, previewReport, type ReportPreview, type Workspace } from "../api/generated";
import { WorkflowError } from "../api/transport";
import { explain, useAction } from "../import/context";
import { useNavigation } from "../navigation";
import { plural } from "../import/issues";
import type { Names } from "../review/compare";
import { useProposals } from "../review/proposals";
import { isRunning } from "../slots/slots";
import { SlotPicker } from "../slots/SlotPicker";
import { readKey } from "../state/workflow";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { announce } from "../ui/LiveRegion";
import { Card, EmptyState, Notice } from "../ui/Page";
import { Help } from "../ui/Tooltip";
import styles from "./finish.module.css";

type Kind = "assignment" | "analysis" | "unassigned";
const KINDS: Readonly<Record<Kind, string>> = { assignment: "Assignments", analysis: "Matching analysis", unassigned: "Unassigned and held" };
const OUTCOME: Readonly<Record<ReportPreview["outcome"], string>> = { draft: "Draft", incomplete: "Finalized, incomplete", finalized: "Finalized" };
const PAGE = 20;

interface Choices {
  /** A position in the instructor list, or empty for management. An ID never enters a request address. */
  person: string;
  kind: Kind;
  layout: "time" | "instructor";
  scope: "all" | "slots" | "selection";
  slots: readonly number[];
  /** Null follows the review: only finalized slots as soon as there are any. */
  finalized: boolean | null;
  format: "pdf" | "csv";
}

/** Hand the checked file to the desktop save dialog. Nothing is written until a place is chosen there. */
function save(file: Blob, name: string) {
  const address = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(address), 60_000);
}

export function useReports(report: Workspace, names: Names, active: boolean) {
  const workflow = useWorkflow();
  const matching = useStore(workflow.choices, (state) => state.scope);
  const delivery = useStore(workflow.choices, (state) => state.delivery);
  const { busy, error, run, clear } = useAction();
  const [choices, setChoices] = useState<Choices>({
    person: "", kind: "assignment", layout: "time", scope: "all", slots: [], finalized: null, format: "pdf",
  });
  const [used, setUsed] = useState<string>();
  // A selection confirmed in Review is what the operator came here for.
  if (delivery && delivery.token !== used) {
    setUsed(delivery.token);
    setChoices({ ...choices, scope: "selection", finalized: false });
  }

  const { person, scope } = choices;
  const own = person !== "";
  const kind = own ? "assignment" : choices.kind;
  const anyFinal = report.slots.some((slot) => slot.exported && slot.finalized);
  const finalized = anyFinal && (choices.finalized ?? true);
  const isFinal = (index: number) => {
    const slot = report.slots[index];
    return !!slot?.exported && slot.finalized;
  };
  const wanted = scope === "all" ? report.slots.map(({ index }) => index)
    : scope === "slots" ? [...choices.slots].sort((a, b) => a - b) : Object.keys(delivery?.bookings ?? {}).map(Number);
  const included = wanted.filter((index) => !finalized || isFinal(index));
  const query = {
    version: report.version, layout: kind === "assignment" && !own ? choices.layout : "time", finalized,
    audience: own ? "individual" : "management", ...(own ? { instructor: Number(person) } : {}),
    slots: scope === "slots" ? wanted.join(",") : "all", ...(scope === "selection" && delivery ? { selection: delivery.token } : {}),
  } as const;

  const missing = scope === "selection" && !delivery ? "The results changed, so the chosen bookings no longer apply. Choose them again in Review."
    : isRunning(report) ? "Wait for matching to finish."
      : !wanted.length ? "Select a slot." : !included.length ? "None of these slots is finalized." : undefined;
  const preview = useQuery({
    queryKey: [...readKey(matching, "report"), kind, query],
    queryFn: async ({ signal }) => {
      const value = await previewReport({ path: { batch_id: report.id, kind }, query }, signal);
      if (value.version !== report.version) throw new WorkflowError("outdated");
      return value;
    },
    enabled: active && !missing,
    // Names stay in memory only while they are on screen.
    gcTime: 0,
  });
  const shown = missing || !preview.data ? undefined : preview.data;

  const file = `${own ? "individual" : "management"}-${kind}${query.layout === "instructor" ? "-by-instructor" : ""}-${shown?.outcome === "draft" ? "draft" : "finalized"}.${choices.format}`;
  // Never open a save dialog for a previous audience, selection or review.
  const { view } = useNavigation();
  const pending = useRef<AbortController | null>(null);
  useLayoutEffect(() => () => pending.current?.abort(), [active, view, matching, delivery, choices]);
  const download = () => run(async () => {
    const controller = new AbortController();
    pending.current = controller;
    const blob = await downloadReport({
      path: { batch_id: report.id, kind, extension: choices.format }, query,
    }, controller.signal);
    if (controller.signal.aborted || workflow.choices.getState().scope !== matching) return;
    save(blob, file);
    announce("Choose where to save the file.");
  });
  const change = (next: Partial<Choices>) => {
    clear();
    setChoices((now) => ({ ...now, ...next }));
  };
  const owner = own ? names.instructor(report.pool[Number(person)] ?? "") : "management";
  // Counted from the review, because the individual file itself leaves these out.
  const omitted = own ? included.flatMap((index) => {
    const slot = report.slots[index];
    return slot?.exported ? Object.entries(slot.results).filter(([id, { instructor }]) => slot.invalid?.[id] && instructor === report.pool[Number(person)]
      && (scope !== "selection" || delivery?.bookings[index]?.includes(id))).map(([id]) => ({ index, id })) : [];
  }) : [];

  return {
    report, names, choices: { ...choices, kind, finalized }, change, own, owner, missing, preview, shown, omitted, delivery, anyFinal,
    failed: error ?? (preview.isError && !preview.isFetching ? explain(preview.error) : undefined),
    action: (
      <Button variant="primary" onClick={() => void download()}
        unavailable={busy ? "Wait for the file." : missing ?? (preview.isError ? "Load the report first." : !shown ? "Wait for the report." : shown.rows.length ? undefined : "This report has no bookings.")}>
        {busy ? "Preparing…" : `Download ${choices.format.toUpperCase()} for ${owner}`}
      </Button>
    ),
  };
}

type Values = Readonly<Record<string, string>>;
type Column = readonly [title: string, cell: (row: Values) => ReactNode];

const plain = (text: string) => text.replaceAll(" · ", ", ");

function Swimmers({ row }: { row: Values }) {
  return (
    <>
      {[1, 2].map((n) => {
        const [name, age, id] = [row[`swimmer_${n}_name`], row[`swimmer_${n}_age`], row[`swimmer_${n}_id`]];
        return (name || id) && (
          <div key={n}>{name || "Name not recorded"} <span className={styles.muted}>{(age ? `age ${age}` : "age unknown").replace(" ", "\u00a0")}</span>{id && <> <code>{id}</code></>}</div>
        );
      })}
      {row.additional_swimmer_ids && <span className={styles.note}>Also <code>{row.additional_swimmer_ids}</code></span>}
    </>
  );
}

/** The rows of the file itself, as the service projected them. */
function Rows({ preview, kind, own, grouped }: { preview: ReportPreview; kind: Kind; own: boolean; grouped: boolean }) {
  const [all, setAll] = useState(false);
  const rows = all ? preview.rows : preview.rows.slice(0, PAGE);
  const optional = (show: boolean, ...column: Column): Column[] => (show ? [column] : []);
  const columns: readonly Column[] = [
    ...optional(grouped, "Time", (row) => `${row.date} ${row.weekday} ${row.start}`),
    [own ? "Type" : "Booking", (row) => <>{row.booking_type === "Unknown" ? "Type unknown" : row.booking_type}{row.class_id && <span className={styles.note}><code>{row.class_id}</code></span>}</>],
    ["Swimmers", (row) => <Swimmers row={row} />],
    ...optional(kind !== "unassigned", "Instructor", (row) => row.instructor_name
      ? <>{row.instructor_name}{row.instructor_id && <span className={styles.note}><code>{row.instructor_id}</code></span>}{row.lock_origin && <span className={styles.note}>{row.lock_origin}</span>}</>
      : "None"),
    ...optional(kind === "analysis", "Compatibility", (row) => (
      <>
        {row.compatibility || "None"}
        {row.swimmer_2_score && <span className={styles.note}>{row.swimmer_1_score}, {row.swimmer_2_score}</span>}
      </>
    )),
    ["Status", (row) => <>{row.status}<span className={styles.note}>{plain(row.review_state ?? "")}</span></>],
    ...optional(kind !== "assignment", kind === "analysis" ? "Reason and warnings" : "Reason and next step", (row) => (
      <>
        {plain(row.reason ?? "")}
        {[kind === "unassigned" && row.next_step, row.decisions, row.continuity, row.warnings].filter(Boolean)
          .map((text) => <span key={text as string} className={styles.note}>{plain(text as string).replaceAll(" | ", ". ")}</span>)}
      </>
    )),
  ];
  return (
    <div className={styles.rows}>
      <table>
        <thead><tr>{columns.map(([title]) => <th key={title} scope="col">{title}</th>)}</tr></thead>
        <tbody>
          {rows.map(({ section, values }, index) => (
            <Fragment key={index}>
              {section !== rows[index - 1]?.section && <tr><th scope="colgroup" colSpan={columns.length}>{section}</th></tr>}
              <tr>{columns.map(([title, cell]) => <td key={title}>{cell(values)}</td>)}</tr>
            </Fragment>
          ))}
        </tbody>
      </table>
      {rows.length < preview.rows.length && <Button variant="link" onClick={() => setAll(true)}>Show {preview.rows.length - rows.length} more</Button>}
    </div>
  );
}

function countText({ bookings, assigned, unassigned, held, unmatched }: ReportPreview["counts"]) {
  return [
    plural(bookings, "booking"), assigned && `${assigned} assigned`, unassigned && `${unassigned} unassigned`, held && `${held} held`,
    unmatched && `${unmatched} without a result`,
  ].filter(Boolean).join(", ");
}

export function ReportOptions({ report, names, choices, change, own, owner, missing, preview, shown, omitted, delivery, anyFinal, failed, onOpen }:
  Omit<ReturnType<typeof useReports>, "action"> & { onOpen: (id: string) => void }) {
  const workflow = useWorkflow();
  const { reread } = useProposals();
  const { busy, run, error } = useAction();
  const chosen = Object.values(delivery?.bookings ?? {}).flat().length;
  const drafts = shown?.counts.draft ?? 0;
  const select = <Name extends keyof Choices>(label: string, name: Name, options: readonly (readonly [Choices[Name] & string, string])[]) => (
    <Field label={label}>
      {(control) => (
        <select {...control} value={choices[name] as string} onChange={(event) => change({ [name]: event.target.value } as Partial<Choices>)}>
          {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      )}
    </Field>
  );
  return (
    <div className={`${styles.columns} ${styles.reports}`}>
      <Card>
        <div className={styles.options}>
          {select("For", "person", [["", "Management"], ...report.pool.map((id, index) => [String(index), names.instructor(id)] as const)])}
          {!own && select("Report", "kind", Object.entries(KINDS) as [Kind, string][])}
          {!own && choices.kind === "assignment" && select("Group by", "layout", [["time", "Day and time"], ["instructor", "Instructor"]])}
          {select("Include", "scope", [["all", "Whole import"], ["slots", "Days or slots"],
            ...(delivery || choices.scope === "selection" ? [["selection", `Bookings chosen in Review (${chosen})`] as const] : [])])}
          {choices.scope === "slots" && <SlotPicker legend="Days and slots" slots={report.slots} chosen={choices.slots} onChange={(slots) => change({ slots })} />}
          {anyFinal && (
            <label className={styles.check}>
              <input type="checkbox" checked={choices.finalized} onChange={(event) => change({ finalized: event.target.checked })} />
              Finalized slots only
            </label>
          )}
          <div className={styles.format}>
            {select("Format", "format", [["pdf", "PDF"], ["csv", "CSV"]])}
            {choices.format === "csv" && !own && (
              <Help about="opening the CSV in Excel" text="Excel drops leading zeros when it opens a CSV directly. Use Data, From Text/CSV and set the ID columns to Text." />
            )}
          </div>
        </div>
      </Card>
      <section className={styles.preview} aria-label="Report preview" aria-busy={preview.isFetching}>
        {(failed || error) && (
          <Notice tone="danger" action={!busy && <Button onClick={() => void run(async () => {
            const { version } = report;
            await reread();
            // Without a new version the same request has to be read again.
            if (version === workflow.snapshot()?.version) await preview.refetch();
          })}>Load report again</Button>}>{error ?? failed}</Notice>
        )}
        {omitted.length > 0 && (
          <Notice tone="warning" action={<Button onClick={() => onOpen(omitted[0]!.id)}>Open booking</Button>}>
            {plural(omitted.length, "booking")} left out. {owner} is no longer eligible for {omitted.map(({ index, id }) => names.booking(index, id)).join(", ")}.
          </Notice>
        )}
        <Card>
          {missing ? <EmptyState title={missing} /> : !shown ? <p className={styles.muted}>{preview.isError ? "No report loaded." : "Loading report…"}</p>
            : !shown.rows.length ? (
              <EmptyState title={own ? `${owner} has no bookings here` : choices.kind === "unassigned" ? "No unassigned or held bookings" : "No bookings"} />
            ) : (
              <>
                <header className={styles.reportHeader}>
                  <h2>{own ? `Assignments for ${owner}` : KINDS[choices.kind]}</h2>
                  <strong className={shown.outcome === "draft" ? styles.warning : undefined}>{OUTCOME[shown.outcome]}</strong>
                  <p>{countText(shown.counts)}{shown.outcome === "draft" && drafts < shown.counts.bookings && `. ${drafts} not finalized`}</p>
                </header>
                <Rows key={`${choices.kind}/${choices.layout}/${choices.person}`} preview={shown} kind={choices.kind} own={own} grouped={choices.layout === "instructor" && choices.kind === "assignment" && !own} />
              </>
            )}
        </Card>
        <p className={styles.muted}>
          {own ? "This copy leaves out IDs, scores, open bookings and other instructors." : "For management only. It contains swimmer and booking IDs."}
          {" "}No report contains notes, medical details or teaching accommodations.
        </p>
      </section>
    </div>
  );
}
