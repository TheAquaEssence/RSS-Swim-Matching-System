import { useQuery } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import * as api from "../api/generated";
import { useNavigation } from "../navigation";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page, Summary } from "../ui/Page";
import { AssessmentImport } from "./Assessments";
import { BundleFiles } from "./BundleFiles";
import { ChangeDialog } from "./ChangeDialog";
import { explain, useAction, useAssessments, useImportSummary, useRefreshSources, useRunRelationships, useSettings, useSource, useSourceState } from "./context";
import { FileButton } from "./FileButton";
import { FileRow } from "./FileRow";
import { HistoryUpdate } from "./HistoryUpdate";
import styles from "./import.module.css";
import { ImportChecks, useApply } from "./ImportChecks";
import { editable, hasWork, plural } from "./issues";
import { ProfileReview } from "./Profiles";
import { RelationshipEditor } from "./Relationships";
import { bundleUpload, fileBlocked, missingForBundle, runHistory } from "./source";
import { StandaloneFiles } from "./StandaloneFiles";

export interface Opening {
  state: "loading" | "ready" | "failed";
  /** A dated plan from the original app is open. It has no slots to review here. */
  dated: boolean;
  retry: () => void;
}

type Panel = { view: "history" } | { view: "update"; file: File | undefined } | { view: "assessments"; file: File };

function CoverageText({ summary }: { summary: api.Coverage }) {
  return (
    <p>
      {{ database: "Saved history", csv: "A history file for this run only", none: "No history" }[summary.source]}
      {summary.terms.length ? ` for ${summary.terms.join(", ")}` : ""}. {summary.covered} of {plural(summary.swimmers, "swimmer")} with counted lessons.
      {summary.links ? ` ${plural(summary.links, "enrollment link")} without a lesson count.` : ""} {summary.message}
    </p>
  );
}

function BundleHistory({ onClose }: { onClose: () => void }) {
  const report = useWorkspace();
  const history = useRunRelationships();
  const apply = useApply(report);
  return (
    <Page title="Teaching history for this import" actions={<Button onClick={onClose}>Return to files</Button>}>
      <Card>
        {report?.history_summary && <CoverageText summary={report.history_summary} />}
        {history.isLoading && <p role="status">Loading teaching history…</p>}
        {history.isError && <Notice tone="danger" action={<Button onClick={() => void history.refetch()}>Load history again</Button>}>{explain(history.error)}</Notice>}
        {history.data && (
          <RelationshipEditor rows={history.data.rows} readOnly={!editable(report)} changesImport
            onApply={(edits) => apply({ history: edits }, `${plural(edits.length, "history change")} applied to this import.`)} />
        )}
      </Card>
    </Page>
  );
}

function FileHistory({ onClose }: { onClose: () => void }) {
  const source = useSource();
  const state = useSourceState();
  const settings = useSettings(true).data;
  const body = settings && runHistory(state, settings);
  const history = useQuery({
    queryKey: ["import", "relationships", body, settings?.last_selected_files],
    queryFn: ({ signal }) => api.runRelationships({ body: body! }, signal),
    enabled: !!body,
  });
  const keyOf = (edit: api.Edit) => JSON.stringify([edit.swimmer_id.trim(), edit.instructor_id.trim(), edit.session.trim()]);
  return (
    <Page title="Teaching history for this run" actions={<Button onClick={onClose}>Return to files</Button>}>
      <Card>
        {history.isLoading && <p role="status">Loading teaching history…</p>}
        {history.isError && <Notice tone="danger" action={<Button onClick={() => void history.refetch()}>Load history again</Button>}>{explain(history.error)}</Notice>}
        {history.data && (
          <>
            <CoverageText summary={history.data.summary} />
            <RelationshipEditor rows={history.data.rows} readOnly={false} changesImport={false}
              onApply={async (edits) => {
                const changed = new Set(edits.map(keyOf));
                source.setEdits([...state.edits.filter(edit => !changed.has(keyOf(edit))), ...edits.filter(({ action }) => action !== "reset")]);
                announce(`${plural(edits.length, "history change")} ready for the next run.`);
              }} />
          </>
        )}
      </Card>
    </Page>
  );
}

function AssessmentRow({ unavailable, onFile }: { unavailable: string | undefined; onFile: (file: File) => void }) {
  const { data, isError } = useAssessments();
  const swimmers = data?.swimmers ?? 0;
  return (
    <FileRow
      title="Assessments"
      control={<FileButton label="Choose file…" name="Choose assessment file" accept=".csv,.xlsx"
        unavailable={unavailable ?? (data && !swimmers ? "Choose swimmers first. Assessments are linked by swimmer ID." : undefined)} onFile={onFile} />}
    >
      {isError ? <span className={styles.attention}>Could not read saved assessments.</span>
        : !!swimmers && <span>{data?.assessed} of {plural(swimmers, "swimmer")} with a saved assessment</span>}
    </FileRow>
  );
}

/** Choose sources, check them, then answer what the files leave open. */
export function ImportStep({ opening }: { opening: Opening }) {
  const { goTo } = useNavigation();
  const workflow = useWorkflow();
  const report = useWorkspace();
  const source = useSource();
  const state = useSourceState();
  const settings = useSettings(state.mode === "files");
  const summary = useImportSummary();
  const refresh = useRefreshSources();
  const { busy, error, run, clear } = useAction();
  const [panel, setPanel] = useState<Panel | null>(null);
  const [replacing, setReplacing] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const bundleMode = state.mode === "bundle";
  const imported = report && !report.source_job ? report : undefined;
  const running = imported?.phase === "running" || imported?.phase === "stopping";
  const matching = useStore(workflow.choices, ({ generating }) => generating);
  const run_id = report?.id;

  // The current swimmers decide assessment coverage.
  useEffect(() => { if (run_id) void refresh(); }, [run_id, refresh]);

  const shown = useRef<Panel | null>(null);
  useLayoutEffect(() => {
    if (shown.current === panel) return;
    shown.current = panel;
    const back = panel ? null : opener.current;
    const target = back?.isConnected ? back : root.current?.querySelector<HTMLElement>("[data-view]:not([hidden]) h1");
    target?.focus({ preventScroll: true });
  }, [panel]);
  const open = (next: Panel) => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setPanel(next);
  };

  const check = () => run(async () => {
    const chosen = source.store.getState();
    try {
      const next = await workflow.preview(bundleUpload(chosen));
      source.checked(chosen);
      announce(`${plural(next.slots.length, "slot")} found.`);
    } finally {
      void refresh();
    }
  });
  const drafts = state.drafts.some(name => name === "profiles" || name === "relationships");
  const atRisk = opening.dated || drafts || hasWork(imported, summary.data?.groups ?? []) || (!!imported && !imported.readonly && !summary.data);

  const missing = bundleMode ? missingForBundle(state) : fileBlocked(state, settings.data);
  const current = bundleMode && !!imported && !state.changed;
  const next = current || (!bundleMode && !missing);
  const locked = busy ? "Wait for the file check." : running || matching ? "Wait for matching to finish." : opening.state === "loading" ? "Wait for the current import to load." : undefined;
  const counts = current ? summary.data?.counts : undefined;

  const assessments = <AssessmentRow unavailable={locked} onFile={(file) => open({ view: "assessments", file })} />;
  const historyPanel = () => open({ view: "history" });
  const updatePanel = (file: File | undefined) => open({ view: "update", file });

  return (
    <div ref={root} className={styles.views}>
      <div data-view hidden={!!panel}>
        <Page
          title="Import files"
          summary={counts && <Summary items={[
            { label: "Ready to match", value: plural(counts.usable, "booking") },
            { label: "Held", value: String(counts.held) },
            { label: "Other programs and sizes", value: String(counts.excluded) },
          ]} />}
          actions={busy && bundleMode
            ? <Button onClick={() => workflow.cancel()}>Cancel check</Button>
            : next
              ? <Button variant="primary" unavailable={locked} onClick={() => goTo("slots")}>Select slots</Button>
              : <Button variant="primary" unavailable={locked ?? missing} onClick={() => atRisk ? setReplacing(true) : void check()}>
                {bundleMode ? "Check files" : "Select slots"}
              </Button>}
        >
          {opening.state === "failed" && !imported && (
            <Notice tone="danger" action={<Button onClick={opening.retry}>Load import again</Button>}>Could not load the current import.</Notice>
          )}
          {opening.dated && <Notice>A dated weekly plan is open. Use the original app to review it.</Notice>}
          {report?.readonly && <Notice>These are the results from the last session. Choose the files again to change them.</Notice>}
          {bundleMode && error && (
            <Notice tone="danger" action={<Button onClick={clear}>Dismiss import error</Button>}>
              <p className={styles.message}>{error}</p>
              {imported && <p>The last checked import is still open.</p>}
            </Notice>
          )}
          <div className={styles.mode}>
            <label htmlFor="import-from">Import from</label>
            <select id="import-from" value={state.mode} disabled={busy || matching} onChange={(event) => source.setMode(event.target.value as typeof state.mode)}>
              <option value="bundle">Jackrabbit bundle</option>
              <option value="files">Separate files for one slot</option>
            </select>
          </div>
          {bundleMode ? (
            <Card>
              <ol className={styles.files}>
                <BundleFiles unavailable={locked} onReviewHistory={historyPanel} onUpdateHistory={updatePanel} assessments={assessments} />
              </ol>
            </Card>
          ) : <StandaloneFiles assessments={assessments} onReviewHistory={historyPanel} onUpdateHistory={updatePanel} />}
          {busy && bundleMode && <p role="status">Checking files…</p>}
          {bundleMode && imported && (
            <>
              {state.changed && (
                <Notice tone="warning" action={<Button unavailable={locked} onClick={() => { source.revert(); clear(); }}>Keep checked files</Button>}>
                  The checks below are for the last checked files. Check the files again to use your changes.
                </Notice>
              )}
              <ProfileReview key={imported.id} report={imported} />
              <ImportChecks report={imported} summary={summary.data} failed={summary.isError} onRetry={() => void summary.refetch()} />
            </>
          )}
        </Page>
      </div>
      {panel && (
        <div data-view key={panel.view}>
          {panel.view === "history" && (bundleMode ? <BundleHistory onClose={() => setPanel(null)} /> : <FileHistory onClose={() => setPanel(null)} />)}
          {panel.view === "update" && <HistoryUpdate file={panel.file} onClose={() => setPanel(null)} />}
          {panel.view === "assessments" && <AssessmentImport file={panel.file} onClose={() => setPanel(null)} />}
        </div>
      )}
      {replacing && (
        <ChangeDialog title="Replace the current import" confirm="Replace import" changesImport={false}
          onConfirm={async () => { void check(); }} onClose={() => setReplacing(false)}>
          <p>Answers, history changes and results for the current import will be lost. Saved history, profiles and assessments stay.</p>
        </ChangeDialog>
      )}
    </div>
  );
}
