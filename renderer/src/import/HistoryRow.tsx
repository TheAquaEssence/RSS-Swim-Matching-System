import { useState } from "react";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Notice } from "../ui/Page";
import { Help } from "../ui/Tooltip";
import { explain, useSessions } from "./context";
import { FileRow } from "./FileRow";
import { Choices } from "./ImportChecks";
import { plural } from "./issues";
import type { HistorySource } from "./source";

const ORIGINS: Record<string, string> = { solver: "proposals", history_csv: "history file", jackrabbit_import: "Jackrabbit" };

function TermsDialog({ terms, onUse, onClose }: {
  terms: readonly number[] | null; onUse: (terms: number[] | null) => void; onClose: () => void;
}) {
  const sessions = useSessions();
  const list = sessions.data?.sessions ?? [];
  const [chosen, setChosen] = useState<string[] | null>(terms && terms.map(String));
  const selected = chosen ?? list.map(({ id }) => String(id));
  return (
    <Dialog
      title="Terms to use"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" unavailable={selected.length ? undefined : "Choose at least one term."}
            // Every term means every term saved when the run starts, including later additions.
            onClick={() => { onUse(selected.length === list.length ? null : selected.map(Number)); onClose(); }}>
            Use {plural(selected.length, "term")}
          </Button>
        </>
      }
    >
      {sessions.isPending && <p role="status">Loading saved terms…</p>}
      {sessions.isError && (
        <Notice tone="danger" action={<Button onClick={() => void sessions.refetch()}>Load terms again</Button>}>{explain(sessions.error)}</Notice>
      )}
      {sessions.data && !list.length && <p>Saved history is empty.</p>}
      {!!list.length && (
        <Choices legend="Saved terms" chosen={selected} onChange={setChosen}
          options={list.map(({ id, label, pairing_count, sources }) => ({
            value: String(id),
            label: `${label}, ${plural(pairing_count, "relationship")} from ${sources.map(name => ORIGINS[name] ?? "another source").join(" and ") || "no source"}`,
          }))} />
      )}
    </Dialog>
  );
}

/** Saved history is the default. A file or no history applies to one run. */
export function HistoryRow({ source, terms, file, unavailable, onSource, onTerms, picker, children }: {
  source: HistorySource;
  terms: readonly number[] | null;
  file: string | undefined;
  unavailable?: string | undefined;
  onSource: (source: HistorySource) => void;
  onTerms: (terms: number[] | null) => void;
  picker: React.ReactNode;
  children?: React.ReactNode;
}) {
  const [choosing, setChoosing] = useState(false);
  return (
    <FileRow
      title="Teaching history"
      control={
        <select aria-label="Teaching history" value={source} disabled={!!unavailable} onChange={(event) => onSource(event.target.value as HistorySource)}>
          <option value="database">Saved history</option>
          <option value="csv">History file</option>
          <option value="none">No history</option>
        </select>
      }
    >
      {source === "database" && (
        <>
          <span>{terms ? plural(terms.length, "saved term") : "Every saved term"}</span>
          <Button variant="link" unavailable={unavailable} onClick={() => setChoosing(true)}>Choose terms…</Button>
        </>
      )}
      {source === "csv" && (
        <>
          {file && <span>{file}</span>}
          {picker}
          <Help about="the history file" text="Only this file is used, even for swimmers it leaves out. It is not saved, and the next run returns to saved history." />
        </>
      )}
      {source === "none" && <span>Previous instructors have no effect.</span>}
      {children}
      {choosing && <TermsDialog terms={terms} onUse={onTerms} onClose={() => setChoosing(false)} />}
    </FileRow>
  );
}
