import { useState, type ReactNode } from "react";
import { useStore } from "zustand";
import * as api from "../api/generated";
import { openInputFile } from "../api/native";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Card, Notice } from "../ui/Page";
import { Help } from "../ui/Tooltip";
import { ChangeDialog } from "./ChangeDialog";
import { explain, operator, useAction, usePool, useRefreshSources, useSettings, useSource, useSourceState } from "./context";
import { FileButton } from "./FileButton";
import { FileRow, SourceNotes } from "./FileRow";
import { HistoryRow } from "./HistoryRow";
import styles from "./import.module.css";
import { plural } from "./issues";
import { fileHistory, type HistorySource } from "./source";

type RunFile = "classes" | "swimmers" | "instructors" | "historical_pairings";
const TITLES: Record<RunFile, string> = {
  classes: "Class list", swimmers: "Swimmers", instructors: "Available instructors", historical_pairings: "Teaching history",
};
const fileName = (path: string) => path.split(/[\\/]/).at(-1) || path;

const POOL: Partial<Record<api.PoolReadiness["status"], string>> = {
  invalid_pool: "The instructor file could not be read. Check its header, rows and IDs.",
  database_unavailable: "Saved profiles are unavailable. Restore database access and check again.",
  references_unavailable: "Check the personality colour and instructor style tables, then check again.",
  empty_database: "There are no saved profiles yet. Choose a file with full profiles or import profiles first.",
  csv_needs_profiles: "This file has IDs only. Use saved profiles, or choose a file with names, colours, styles and qualifications.",
};

function PoolState({ pool }: { pool: api.PoolReadiness }) {
  const message = pool.status === "duplicate_ids" ? `Remove the repeated instructor ID ${pool.duplicate_ids.join(", ")}.` : POOL[pool.status];
  if (message) return <span className={styles.attention}>{message}</span>;
  const facts = [
    plural(pool.selected_ids.length, "instructor"),
    pool.missing_ids.length && `${pool.missing_ids.length} without a saved profile (${pool.missing_ids.join(", ")})`,
    pool.incomplete_ids.length && `${plural(pool.incomplete_ids.length, "incomplete profile")} (${pool.incomplete_ids.join(", ")})`,
    Object.keys(pool.conflict_fields).length && `${Object.keys(pool.conflict_fields).length} differing from saved profiles (${Object.keys(pool.conflict_fields).join(", ")})`,
  ].filter(Boolean);
  return pool.selected_ids.length ? <span>{facts.join(", ")}</span> : null;
}

/** The existing single-slot selection, chosen through the desktop dialog and kept by the local service. */
export function StandaloneFiles({ assessments, onReviewHistory, onUpdateHistory }: {
  assessments: ReactNode;
  onReviewHistory: () => void;
  /** Without a file, compare the history file selected for this run. */
  onUpdateHistory: (file: File | undefined) => void;
}) {
  const source = useSource();
  const state = useSourceState();
  const settings = useSettings(true);
  const files = settings.data?.last_selected_files;
  const pool = usePool(!!files?.instructors);
  const refresh = useRefreshSources();
  const workflow = useWorkflow();
  const matching = useStore(workflow.choices, ({ generating }) => generating);
  const { busy, error, run: act } = useAction();
  // A lost or unreadable reply can follow a change, so always show what the service now holds.
  const run = (work: () => Promise<void>) => act(async () => {
    try {
      await work();
    } finally {
      workflow.invalidate();
      await refresh();
    }
  });
  const [evidence, setEvidence] = useState(false);
  const [notes, setNotes] = useState<{ title: string; summary: string | null | undefined; warnings: string[]; reviewOnly: boolean } | null>(null);
  const [replacing, setReplacing] = useState<{ text: string; go: () => void } | null>(null);
  const wait = busy ? "Wait for the file check." : matching ? "Wait for matching to finish." : undefined;
  const lost = state.edits.length || state.drafts.includes("relationships");

  /** Classes and history files start the run's history again, so warn before edits go. */
  const guarded = (go: () => void) => () => lost
    ? setReplacing({ text: "Your teaching history changes for this run will be discarded.", go }) : go();

  const pick = (purpose: RunFile) => run(async () => {
    const chosen = await openInputFile(purpose);
    if (chosen.cancelled) return;
    const result = await api.pickFile({ body: { purpose, selected_path: chosen.path, require_evidence: evidence } });
    if ("cancelled" in result) return;
    setNotes({ title: TITLES[purpose], summary: result.retry_summary, warnings: result.warnings ?? [], reviewOnly: !!result.review_only });
    if (result.review_only) return;
    if (purpose === "classes" || purpose === "historical_pairings") source.resetRunHistory();
    announce(`${TITLES[purpose]} file selected.`);
  });
  const clear = (purpose: RunFile) => run(async () => {
    await api.clearFile({ body: { purpose } });
    if (purpose === "classes") source.resetRunHistory();
    setNotes(null);
  });
  const importBundle = (file: File) => run(async () => {
    const result = await api.importBundle({ body: { file, ...operator() } });
    setNotes({ title: file.name, summary: result.retry_summary, warnings: result.warnings, reviewOnly: "review_only" in result });
    if ("review_only" in result) return;
    source.resetRunHistory();
    const { bookings = 0, held_classes = 0 } = result.roster_counts;
    announce(`${plural(bookings, "booking")} imported and ${held_classes} held.`);
  });
  const useSaved = (enabled: boolean) => run(async () => {
    await api.useSavedInstructors({ body: { enabled } });
  });
  const chooseHistory = (next: HistorySource) => guarded(() => void run(async () => {
    // A one-run file must not stay selected once another source is chosen.
    if (next !== "csv" && files?.historical_pairings) await api.clearFile({ body: { purpose: "historical_pairings" } });
    source.resetRunHistory(next === "csv" && files?.historical_pairings ? undefined : next);
  }))();

  const picker = (purpose: RunFile, unavailable?: string) => (
    <Button aria-label={`${files?.[purpose] ? "Change" : "Choose"} ${purpose === "historical_pairings" ? "history" : TITLES[purpose].toLowerCase()} file`}
      unavailable={wait ?? unavailable}
      onClick={["classes", "historical_pairings"].includes(purpose) ? guarded(() => void pick(purpose)) : () => void pick(purpose)}>
      {files?.[purpose] ? "Change file…" : "Choose file…"}
    </Button>
  );
  const chosen = (purpose: RunFile) => files?.[purpose] ? (
    <>
      <span>{fileName(files[purpose])}{settings.data?.source_readiness.sources?.[purpose]?.synthetic ? " (example data)" : ""}</span>
      <Button variant="link" aria-label={`Clear ${TITLES[purpose].toLowerCase()} file`} unavailable={wait}
        onClick={purpose === "classes" ? guarded(() => void clear(purpose)) : () => void clear(purpose)}>Clear</Button>
    </>
  ) : null;
  const first = files && !files.classes ? "Choose the class list first." : undefined;
  const found = settings.data?.source_readiness;

  return (
    <>
      <Card>
        <ol className={styles.files}>
          <FileRow title={TITLES.classes} control={picker("classes")}>
            {chosen("classes")}
            <FileButton label="Fill from a Jackrabbit bundle…" accept=".json" variant="link" unavailable={wait}
              onFile={(file) => files?.classes || lost
                ? setReplacing({ text: "The selected class, swimmer, instructor and history files will be replaced.", go: () => void importBundle(file) })
                : void importBundle(file)} />
          </FileRow>
          <FileRow title={TITLES.swimmers} control={picker("swimmers", first)}>{chosen("swimmers")}</FileRow>
          <FileRow title={TITLES.instructors} control={picker("instructors", first)}>
            {chosen("instructors")}
            {pool.data && files?.instructors && <PoolState pool={pool.data} />}
            {pool.isError && <span className={styles.attention}>Could not check the instructor profiles.</span>}
            <label>
              <input type="checkbox" checked={settings.data?.use_db_instructors ?? false} disabled={!settings.data || !!wait}
                onChange={(event) => void useSaved(event.target.checked)} />
              Fill blanks from saved profiles
            </label>
          </FileRow>
          <HistoryRow
            source={settings.data ? fileHistory(state, settings.data) : "database"}
            terms={state.terms}
            file={files?.historical_pairings && fileName(files.historical_pairings)}
            unavailable={wait ?? (settings.data ? first : "Wait for the file check.")}
            onSource={chooseHistory}
            onTerms={(terms) => source.store.setState({ terms })}
            picker={picker("historical_pairings", first)}
          >
            {files?.swimmers && files.classes && <Button variant="link" onClick={onReviewHistory}>Review history{state.edits.length ? `, ${plural(state.edits.length, "change")}` : ""}…</Button>}
            {files?.historical_pairings
              ? <Button variant="link" onClick={() => onUpdateHistory(undefined)}>Update saved history…</Button>
              : <FileButton label="Update saved history…" accept=".csv" variant="link" onFile={onUpdateHistory} />}
          </HistoryRow>
          {assessments}
        </ol>
        <label className={styles.option}>
          <input type="checkbox" checked={evidence} onChange={(event) => setEvidence(event.target.checked)} />
          Require the exporter's evidence file
          <Help about="evidence files" text="Keep each .evidence.json file beside its original CSV. A file without one is then refused." />
        </label>
      </Card>
      {busy && <p role="status">Checking files…</p>}
      {error && <Notice tone="danger"><p className={styles.message}>{error}</p><p>The files above are the current selection.</p></Notice>}
      {settings.isError && (
        <Notice tone="danger" action={<Button onClick={() => void refresh()}>Check files again</Button>}>{explain(settings.error)}</Notice>
      )}
      {settings.isPending && <p role="status">Checking the selected files…</p>}
      {found && !found.can_generate && !!files?.classes && (
        <Notice tone="warning" action={<Button onClick={() => void refresh()}>Check files again</Button>}>{found.error || "Check the selected files before matching."}</Notice>
      )}
      {notes && <SourceNotes summary={notes.summary} warnings={notes.warnings} reviewOnly={notes.reviewOnly} />}
      {found?.can_generate && !!(found.incomplete_groups.length || found.unregistered_swimmer_ids.length) && (
        <Card>
          <h2>Check before matching</h2>
          <ul className={styles.issues}>
            {found.incomplete_groups.map(({ class_id, ids, reason }) => (
              <li key={class_id}>
                <span><strong>Booking {class_id}</strong><span className={styles.note}>{ids.length ? `Swimmers ${ids.join(", ")}` : "No swimmers listed"}</span></span>
                <span>{reason}</span>
              </li>
            ))}
            {!!found.unregistered_swimmer_ids.length && (
              <li>
                <span><strong>{plural(found.unregistered_swimmer_ids.length, "swimmer")} without a booking</strong></span>
                <span>{found.unregistered_swimmer_ids.join(", ")}</span>
              </li>
            )}
          </ul>
        </Card>
      )}
      {replacing && (
        <ChangeDialog title="Replace the current selection" confirm="Replace selection" changesImport={false}
          onConfirm={async () => replacing.go()} onClose={() => setReplacing(null)}>
          <p>{replacing.text}</p>
        </ChangeDialog>
      )}
    </>
  );
}
