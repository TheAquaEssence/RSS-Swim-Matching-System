import type { ReactNode } from "react";
import { Button } from "../ui/Button";
import { Help } from "../ui/Tooltip";
import { useWorkspace } from "../state/WorkflowProvider";
import { useSource, useSourceState } from "./context";
import { FileButton } from "./FileButton";
import { FileRow } from "./FileRow";
import { HistoryRow } from "./HistoryRow";
import { plural } from "./issues";

export function BundleFiles({ unavailable, onReviewHistory, onUpdateHistory, assessments }: {
  /** Why files cannot change now. */
  unavailable: string | undefined;
  onReviewHistory: () => void;
  onUpdateHistory: (file: File) => void;
  assessments: ReactNode;
}) {
  const source = useSource();
  const { bundle, pool, savedProfiles, history: chosen, historyFile, terms: picked, changed } = useSourceState();
  const report = useWorkspace();
  const checked = report && !report.source_job && !changed ? report : undefined;
  // After a reload the choices are gone, so describe what the open import was checked with.
  const history = chosen ?? checked?.history_source ?? "database";
  const terms = picked ?? (!chosen && checked?.history_source === "database" ? checked.selected_session_ids : null);
  const none = <span>Choose this file first.</span>;
  return (
    <>
      <FileRow
        title="Jackrabbit bundle"
        control={<FileButton label={bundle ? "Change file…" : "Choose file…"} name={`${bundle ? "Change" : "Choose"} Jackrabbit bundle`}
          accept=".json" unavailable={unavailable} onFile={source.chooseBundle} />}
      >
        {bundle ? <span>{bundle.name}</span> : !checked && none}
        {checked && <span>{plural(checked.slots.length, "slot")}</span>}
      </FileRow>
      <FileRow
        title="Available instructors"
        control={<FileButton label={pool ? "Change file…" : "Choose file…"} name={`${pool ? "Change" : "Choose"} available instructors`}
          accept=".csv" unavailable={unavailable} onFile={(file) => source.change({ pool: file })} />}
      >
        {pool ? <span>{pool.name}</span> : checked && <span>{plural(checked.pool.length, "instructor")}</span>}
        <label>
          <input type="checkbox" checked={savedProfiles} disabled={!!unavailable}
            onChange={(event) => source.change({ savedProfiles: event.target.checked })} />
          Fill blanks from saved profiles
        </label>
        <Help about="available instructors" text="Only instructors in this file can be assigned. With saved profiles, a list of instructor_id values is enough." />
      </FileRow>
      <HistoryRow
        source={history}
        terms={terms}
        file={historyFile?.name ?? (checked && history === "csv" ? "File from the last check" : undefined)}
        unavailable={unavailable}
        onSource={(next) => source.change({ history: next, ...(next === "csv" ? {} : { historyFile: undefined }) })}
        onTerms={(next) => source.change({ terms: next })}
        picker={<FileButton label={historyFile ? "Change file…" : "Choose file…"} name={`${historyFile ? "Change" : "Choose"} history file`}
          accept=".csv" unavailable={unavailable} onFile={(file) => source.change({ history: "csv", historyFile: file })} />}
      >
        {checked && !checked.readonly && checked.history_summary && (
          <Button variant="link" onClick={onReviewHistory}>
            Review {checked.history_summary.covered} of {checked.history_summary.swimmers} swimmers with counted lessons…
          </Button>
        )}
        {history === "csv" && historyFile
          ? <Button variant="link" onClick={() => onUpdateHistory(historyFile)}>Update saved history…</Button>
          : <FileButton label="Update saved history…" accept=".csv" variant="link" onFile={onUpdateHistory} />}
      </HistoryRow>
      {assessments}
    </>
  );
}
