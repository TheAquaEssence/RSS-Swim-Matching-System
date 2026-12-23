import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "../api/generated";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page } from "../ui/Page";
import { ChangeDialog, hasResults } from "./ChangeDialog";
import { explain, useAction, useDraft, useRefreshSources } from "./context";
import styles from "./import.module.css";
import { editable, plural } from "./issues";

const PAGE = 20;
type Outcome = api.AssessmentOutcome;
type Decisions = Record<string, { link?: string; use?: "file" | "saved" }>;

const LABELS: Record<Outcome["status"], string> = {
  new: "New", newer: "Newer", dated: "Date added", duplicate: "Already saved", older: "Older, saved one kept",
  conflict: "Needs a choice", removed: "Removed earlier", suggested: "Swimmer not confirmed", unmatched: "Not linked",
  invalid: "Check row", empty: "No result", use_file: "File chosen", kept: "Saved kept",
};
const CHOICE: readonly Outcome["status"][] = ["conflict", "removed", "kept", "use_file"];
const QUIET: readonly Outcome["status"][] = ["duplicate", "older", "empty"];
const described = (type: string | null | undefined, date: string | undefined) => type ? `${type}, ${date || "no date"}` : "None";

/** Preview an external assessment file, answer its questions, then save. IDs are never replaced by a name match. */
export function AssessmentImport({ file, onClose }: { file: File; onClose: () => void }) {
  const [review, setReview] = useState<api.AssessmentImport>();
  const [decisions, setDecisions] = useState<Decisions>({});
  const [failed, setFailed] = useState<string>();
  const [saved, setSaved] = useState<string>();
  const [stale, setStale] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [all, setAll] = useState(false);
  const latest = useRef<AbortController>(undefined);
  const current = useRef(decisions);
  const workflow = useWorkflow();
  const report = useWorkspace();
  const refresh = useRefreshSources();
  const { busy, error, run } = useAction();
  useDraft("assessments", !!review && !saved);

  const load = useCallback(async (choices: Decisions) => {
    latest.current?.abort();
    const controller = new AbortController();
    latest.current = controller;
    setFailed(undefined);
    try {
      const result = await api.importAssessments({ body: { file, decisions: JSON.stringify(choices) } }, controller.signal);
      if (controller.signal.aborted) return;
      setReview(result);
      current.current = choices;
      setDecisions(choices);
    } catch (caught) {
      if (!controller.signal.aborted) setFailed(explain(caught));
    }
  }, [file]);
  // Rows are compared with the swimmers of the current import, so another import needs another comparison.
  const run_id = report?.id;
  const settled = !!saved;
  useEffect(() => {
    if (!settled) void load(current.current);
    return () => latest.current?.abort();
  }, [load, run_id, settled]);

  async function restage() {
    const latestReport = workflow.snapshot();
    if (!latestReport || !editable(latestReport)) return;
    try {
      await workflow.adjust({ version: latestReport.version });
      setStale(false);
    } catch {
      // The assessments are saved. Only this import still uses the earlier ones.
      setStale(true);
    }
  }
  const save = () => run(async () => {
    if (!review) return;
    workflow.invalidate(true);
    const result = await api.importAssessments({
      body: { file, decisions: JSON.stringify(decisions), apply: "1", version: review.version },
    });
    const waiting = result.outcomes.filter(({ status }) => ["conflict", "removed", "suggested", "unmatched", "invalid"].includes(status)).length;
    const text = `${plural(result.saving, "assessment")} saved.${waiting ? ` ${plural(waiting, "row")} left unchanged.` : ""}`;
    setSaved(text);
    announce(text);
    await restage();
    await refresh();
  });

  const outcomes = review?.outcomes ?? [];
  const rows = outcomes.filter(({ status }) => !QUIET.includes(status));
  const undecided = outcomes.filter(({ status }) => status === "conflict" || status === "removed");
  const quiet = QUIET.map(status => [status, outcomes.filter(row => row.status === status).length] as const).filter(([, count]) => count);
  const decide = (lines: readonly Outcome[], change: Decisions[string]) => void load({
    ...decisions, ...Object.fromEntries(lines.map(({ line }) => [line, { ...decisions[line], ...change }])),
  });
  const saving = review?.saving ?? 0;

  return (
    <Page
      title="Import assessments"
      actions={saved ? <Button variant="primary" onClick={onClose}>Return to files</Button> : (
        <>
          <Button onClick={onClose}>Close without saving</Button>
          <Button variant="primary" onClick={() => setConfirming(true)}
            unavailable={!review ? "Wait for the comparison." : busy ? "Wait for the save to finish." : saving ? undefined : "No assessment in this file is ready to save."}>
            {saving ? `Save ${plural(saving, "assessment")}…` : "Save…"}
          </Button>
        </>
      )}
    >
      {saved && <Notice>{saved}</Notice>}
      {stale && (
        <Notice tone="warning" action={<Button onClick={() => void run(restage)}>Check import again</Button>}>
          The current import still uses the earlier assessments.
        </Notice>
      )}
      {(failed || error) && <Notice tone="danger" action={failed && <Button onClick={() => void load(decisions)}>Compare again</Button>}>{failed ?? error}</Notice>}
      {!review && !failed && <p role="status">Comparing with saved assessments…</p>}
      {review && !saved && (
        <Card>
          <div className={styles.cardHeader}>
            <h2>{plural(rows.length, "row")} to review</h2>
            {undecided.length > 1 && (
              <div className={styles.actions}>
                <Button onClick={() => decide(undecided, { use: "saved" })}>Keep saved for {undecided.length}</Button>
                <Button onClick={() => decide(undecided, { use: "file" })}>Use file for {undecided.length}</Button>
              </div>
            )}
          </div>
          {!!quiet.length && <p>Not changed: {quiet.map(([status, count]) => `${count} ${LABELS[status].toLowerCase()}`).join(", ")}.</p>}
          {!!rows.length && (
            <div className={styles.scroll}>
              <table className={styles.table}>
                <thead><tr>{["Line", "Swimmer", "Saved", "File", "Result", "Choice"].map(text => <th key={text} scope="col">{text}</th>)}</tr></thead>
                <tbody>
                  {(all ? rows : rows.slice(0, PAGE)).map((row) => (
                    <tr key={row.line}>
                      <th scope="row">{row.line}</th>
                      <td>{row.swimmer_id || "Not linked"}</td>
                      <td>{row.saved !== undefined && described(row.saved, row.saved_date)}</td>
                      <td>{row.incoming !== undefined && described(row.incoming, row.incoming_date)}</td>
                      <td>{LABELS[row.status]}<span className={styles.note}>{row.message}</span></td>
                      <td>
                        {!!row.candidates?.length && (
                          <select aria-label={`Swimmer for line ${row.line}`} value="" onChange={(event) => decide([row], { link: event.target.value })}>
                            <option value="" disabled>Not linked</option>
                            {row.candidates.map(sid => <option key={sid} value={sid}>Swimmer {sid}</option>)}
                          </select>
                        )}
                        {row.linked && <Button aria-label={`Undo link for line ${row.line}`} onClick={() => decide([row], { link: "" })}>Undo link</Button>}
                        {CHOICE.includes(row.status) && (
                          <select aria-label={`Assessment for line ${row.line}`}
                            value={row.status === "kept" ? "saved" : row.status === "use_file" ? "file" : ""}
                            onChange={(event) => decide([row], { use: event.target.value as "file" | "saved" })}>
                            <option value="" disabled>Not decided</option>
                            <option value="saved">Keep saved</option>
                            <option value="file">Use file</option>
                          </select>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {!all && rows.length > PAGE && <Button variant="link" onClick={() => setAll(true)}>Show {rows.length - PAGE} more</Button>}
        </Card>
      )}
      {confirming && (
        <ChangeDialog title="Save assessments" confirm={`Save ${plural(saving, "assessment")}`} changesImport={editable(report) && hasResults(report)}
          onConfirm={async () => { void save(); }} onClose={() => setConfirming(false)}>
          <p>The assessments are kept on this computer and used for later runs. Undecided rows keep the saved assessment.</p>
        </ChangeDialog>
      )}
    </Page>
  );
}
