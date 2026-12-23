import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "../api/generated";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page } from "../ui/Page";
import { ChangeDialog } from "./ChangeDialog";
import { explain, operator, useAction, useDraft, useRefreshSources } from "./context";
import styles from "./import.module.css";
import { plural } from "./issues";

const PAGE = 20;
type Decision = "stored" | "incoming" | "confirm_verified";
const ORIGINS: Record<string, string> = {
  history_csv: "history file", jackrabbit_import: "Jackrabbit", staff: "staff", solver: "proposal",
};

/**
 * Compare one file with saved history, then save only the reviewed values.
 * Without a file the server reads the history file selected for this run.
 */
export function HistoryUpdate({ file: given, onClose }: { file: File | undefined; onClose: () => void }) {
  const [preview, setPreview] = useState<api.HistoryUpdate>();
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [saved, setSaved] = useState<string>();
  const [confirming, setConfirming] = useState(false);
  const [all, setAll] = useState(false);
  const file = useRef(given);
  const latest = useRef<AbortController>(undefined);
  const { busy, error, run } = useAction();
  const [failed, setFailed] = useState<string>();
  const refresh = useRefreshSources();
  const workflow = useWorkflow();
  useDraft("history-update", !!preview && !saved);

  const load = useCallback(async (choices: Record<string, Decision>) => {
    latest.current?.abort();
    const controller = new AbortController();
    latest.current = controller;
    setFailed(undefined);
    try {
      const result = await api.previewHistory({
        body: { ...(file.current ? { file: file.current } : {}), decisions: JSON.stringify(choices) },
      }, controller.signal);
      if (controller.signal.aborted) return;
      // Save exactly the rows that were compared, even if the selected file changes later.
      file.current ??= new File([result.csv], "history.csv", { type: "text/csv" });
      setPreview(result);
      setDecisions(choices);
    } catch (caught) {
      if (!controller.signal.aborted) setFailed(explain(caught));
    }
  }, []);
  useEffect(() => {
    void load({});
    return () => latest.current?.abort();
  }, [load]);

  const outcomes = preview?.outcomes ?? [];
  const conflicts = outcomes.filter(({ id }) => id);
  const open = conflicts.filter(({ status }) => status === "conflict");
  const bulk = open.filter(({ verified }) => !verified);
  const count = (...states: api.HistoryOutcome["status"][]) => outcomes.filter(({ status }) => states.includes(status)).length;
  const saving = count("new", "added", "use_incoming");
  const decide = (rows: readonly api.HistoryOutcome[], choice: "stored" | "incoming") => void load({
    ...decisions,
    ...Object.fromEntries(rows.map(({ id, verified }) => [id, choice === "incoming" && verified ? "confirm_verified" : choice])),
  });

  const save = () => run(async () => {
    const body = file.current;
    if (!body) return;
    // A lost reply can follow a save, so the open confirmation ends first.
    workflow.invalidate(true);
    const result = await api.importHistory({ body: { file: body, decisions: JSON.stringify(decisions), ...operator() } });
    const text = `${plural(result.imported, "relationship")} saved.${result.unresolved ? ` ${plural(result.unresolved, "undecided value")} kept.` : ""}`;
    setSaved(text);
    announce(text);
    await refresh();
  });

  return (
    <Page
      title="Update saved history"
      actions={saved ? <Button variant="primary" onClick={onClose}>Return to files</Button> : (
        <>
          <Button onClick={onClose}>Close without saving</Button>
          <Button variant="primary" onClick={() => setConfirming(true)}
            unavailable={!preview ? "Wait for the comparison." : busy ? "Wait for the save to finish." : saving ? undefined : "Nothing in this file needs saving."}>
            {saving ? `Save ${plural(saving, "relationship")}…` : "Save…"}
          </Button>
        </>
      )}
    >
      {saved && <Notice>{saved} The current import keeps the history it was checked with.</Notice>}
      {(failed || error) && <Notice tone="danger" action={failed && <Button onClick={() => void load(decisions)}>Compare again</Button>}>{failed ?? error}</Notice>}
      {!preview && !failed && <p role="status">Comparing with saved history…</p>}
      {preview && !saved && (
        <Card>
          <div className={styles.cardHeader}>
            <h2>{conflicts.length ? plural(conflicts.length, "different value") : "No different values"}</h2>
            {open.length > 1 && (
              <div className={styles.actions}>
                <Button onClick={() => decide(open, "stored")}>Keep saved for {open.length}</Button>
                {!!bulk.length && <Button onClick={() => decide(bulk, "incoming")}>Use file for {bulk.length}</Button>}
              </div>
            )}
          </div>
          <p>
            {plural(count("new", "added"), "new relationship")} will be added and {plural(count("duplicate"), "saved relationship")} skipped.
            {!!open.length && " Undecided values keep the saved count."}
            {open.some(({ verified }) => verified) && " Decide staff-verified values one at a time."}
          </p>
          {preview.notices.map(text => <p key={text}>{text}</p>)}
          {!!conflicts.length && (
            <div className={styles.scroll}>
              <table className={styles.table}>
                <thead><tr>{["Swimmer", "Instructor", "Term", "Saved", "File", "Value to save"].map(text => <th key={text} scope="col">{text}</th>)}</tr></thead>
                <tbody>
                  {(all ? conflicts : conflicts.slice(0, PAGE)).map((row) => (
                    <tr key={row.id}>
                      <th scope="row">{row.swimmer_id}</th>
                      <td>{row.instructor_id}</td>
                      <td>{row.session}</td>
                      <td>{row.stored}<span className={styles.note}>
                        {row.verified ? `Verified by staff ${row.verified.slice(0, 10)}` : row.origin && `From ${ORIGINS[row.origin] ?? row.origin}`}
                      </span></td>
                      <td>{row.incoming}</td>
                      <td>
                        <select
                          aria-label={`Value for swimmer ${row.swimmer_id}, instructor ${row.instructor_id}, ${row.session}`}
                          value={{ kept: "stored", use_incoming: "incoming" }[row.status as string] ?? ""}
                          onChange={(event) => decide([row], event.target.value as "stored" | "incoming")}
                        >
                          <option value="" disabled>Not decided</option>
                          <option value="stored">Keep saved</option>
                          <option value="incoming">{row.verified ? "Replace verified value" : "Use file"}</option>
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {!all && conflicts.length > PAGE && <Button variant="link" onClick={() => setAll(true)}>Show {conflicts.length - PAGE} more</Button>}
        </Card>
      )}
      {confirming && (
        <ChangeDialog title="Save to saved history" confirm={`Save ${plural(saving, "relationship")}`} changesImport={false}
          onConfirm={async () => { void save(); }} onClose={() => setConfirming(false)}>
          <p>
            Later runs use these relationships. {count("use_incoming") ? `${plural(count("use_incoming"), "saved value")} will be replaced.` : "No saved value will be replaced."}
          </p>
        </ChangeDialog>
      )}
    </Page>
  );
}
