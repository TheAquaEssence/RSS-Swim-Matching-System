import { useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Page } from "../ui/Page";
import {
  ActionError, count, Download, FileButton, matches, operator, Panel, ReadStatus, RecordList, Search, Split, styles, Table,
  useAction, useCapped, useConfirm, useDraftGuard, useHeadingFocus, useSnapshot,
} from "./shared";

const VIEW = "history";
type Decision = "stored" | "incoming" | "confirm_verified";
type Decisions = Readonly<Record<string, Decision>>;
interface Upload { file: File; decisions: Decisions; plan: api.HistoryUpdate }

const RESULTS: Record<api.HistoryUpdateRow["status"], string> = {
  new: "New", added: "New evidence", duplicate: "Already saved", conflict: "Needs a choice",
  use_incoming: "File value chosen", kept: "Saved value kept",
};
const SOURCES: Readonly<Record<string, string>> = {
  history_csv: "History file", jackrabbit_import: "Jackrabbit", staff: "Staff", solver: "Proposed assignment",
};
const source = (id: string) => SOURCES[id] ?? id;

/** Stored values change only where staff choose the file value. */
function Review({ file, plan, decisions, action, onChoose, onSave, onCancel }: Upload & {
  action: ReturnType<typeof useAction>;
  onChoose: (decisions: Decisions) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  useHeadingFocus();
  const [confirming, ask] = useConfirm();
  const rank = (row: api.HistoryUpdateRow) => (row.status === "conflict" ? 0 : row.id ? 1 : 2);
  const [shown, more] = useCapped([...plan.outcomes].sort((a, b) => rank(a) - rank(b)), "relationship");
  const open = plan.outcomes.filter(({ status }) => status === "conflict");
  // Values that staff verified are only replaced one at a time.
  const unverified = open.filter(({ verified }) => !verified);
  const saving = plan.outcomes.filter(({ status }) => ["new", "added", "use_incoming"].includes(status)).length;
  const busy = action.busy ? "Checking the file…" : undefined;
  const choose = (rows: readonly api.HistoryUpdateRow[], decision: Decision) =>
    onChoose({ ...decisions, ...Object.fromEntries(rows.map(({ id }) => [id, decision])) });

  return (
    <Page
      fill
      title="Review history import"
      actions={(
        <>
          <Button onClick={onCancel}>Cancel import</Button>
          <Button variant="primary" unavailable={busy ?? (saving ? undefined : "This file has nothing new to save.")} onClick={onSave}>
            Save {count(saving, "relationship")}
          </Button>
        </>
      )}
    >
      <Split>
        <ActionError of={action} onReload={() => onChoose(decisions)} />
        <p><strong>{file.name}</strong>, {count(plan.outcomes.length, "relationship")}.
          {open.length > 0 && ` ${count(open.length, "saved value")} ${open.length === 1 ? "stays" : "stay"} until you choose.`}</p>
        {plan.notices.length > 0 && <ul className={styles.bullets}>{plan.notices.map((text) => <li key={text}>{text}</li>)}</ul>}
        {open.length > 1 && (
          <div className={styles.actions}>
            <Button unavailable={busy} onClick={() => choose(open, "stored")}>Keep all {open.length} saved values</Button>
            {unverified.length > 0 && (
              <Button unavailable={busy} onClick={() => choose(unverified, "incoming")}>
                Use {count(unverified.length, "file value")}{unverified.length < open.length && " not verified by staff"}
              </Button>
            )}
          </div>
        )}
        <Table label="Relationships in this file" columns={["Swimmer", "Instructor", "Term", "Saved", "File", "Result", "Choice"]}>
          {shown.map((row, index) => {
            const who = `swimmer ${row.swimmer_id}, instructor ${row.instructor_id}, ${row.session}`;
            return (
              <tr key={row.id || `${row.swimmer_id} ${row.instructor_id} ${row.session} ${index}`}>
                <td><code>{row.swimmer_id}</code></td>
                <td><code>{row.instructor_id}</code></td>
                <td>{row.session}</td>
                <td>
                  {row.stored}
                  {row.stored && (row.verified || row.origin) && (
                    <><br /><span className={styles.muted}>{row.verified
                      ? `Verified by staff ${row.verified.slice(0, 10)}` : source(row.origin ?? "")}</span></>
                  )}
                </td>
                <td>{row.incoming}</td>
                <td>{RESULTS[row.status]}</td>
                <td>
                  {row.id && (
                    <div className={styles.actions}>
                      {row.status !== "kept" && (
                        <Button unavailable={busy} aria-label={`Keep the saved value for ${who}`} onClick={() => choose([row], "stored")}>
                          Keep saved
                        </Button>
                      )}
                      {row.status !== "use_incoming" && (
                        <Button
                          unavailable={busy}
                          aria-label={`Use the file value for ${who}`}
                          onClick={() => (row.verified ? ask({
                            title: "Replace a value verified by staff?",
                            body: <p>For {who}, {row.stored} becomes {row.incoming}.</p>,
                            confirm: "Use file value",
                            onConfirm: () => choose([row], "confirm_verified"),
                          }) : choose([row], "incoming"))}
                        >
                          Use file
                        </Button>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </Table>
        {more}
        {confirming}
      </Split>
    </Page>
  );
}

export function HistoryView() {
  const [draft, setDraft] = useState<{ base: api.SavedTerm; label: string }>();
  const [upload, setUpload] = useState<Upload>();
  const [search, setSearch] = useState("");
  const edited = !!draft && draft.label !== draft.base.label;
  const terms = useSnapshot(VIEW, "terms", (signal) => api.listTerms({}, signal), edited);
  const [discard, guard] = useDraftGuard(edited || !!upload);
  const [confirming, ask] = useConfirm();
  const saving = useAction();
  const importing = useAction();
  const all = terms.data?.sessions ?? [];
  const label = draft?.label.trim() ?? "";
  const taken = !!draft && all.some((term) => term.id !== draft.base.id && term.label.toLowerCase() === label.toLowerCase());

  async function refresh(id?: number) {
    const { data } = await terms.reload();
    const base = data?.sessions.find((term) => term.id === id);
    setDraft(base && { base, label: base.label });
  }

  function reload() {
    saving.clear();
    importing.clear();
    void refresh(draft?.base.id);
  }

  function preview(file: File, decisions: Decisions) {
    void importing.run(
      () => api.previewHistory({ body: { file, decisions: JSON.stringify(decisions) } }),
      (plan) => {
        setDraft(undefined);
        setUpload({ file, decisions, plan });
      },
      undefined, false,
    );
  }

  if (upload) {
    return (
      <>
        <Review
          {...upload}
          action={importing}
          onChoose={(decisions) => preview(upload.file, decisions)}
          onCancel={() => guard(() => {
            importing.clear();
            setUpload(undefined);
          })}
          onSave={() => void importing.run(
            () => api.importHistory({ body: { file: upload.file, decisions: JSON.stringify(upload.decisions), ...operator() } }),
            async () => {
              setUpload(undefined);
              await refresh();
            },
            "Teaching history saved.",
          )}
        />
        {discard}
      </>
    );
  }

  return (
    <Page
      fill
      title="Teaching history"
      actions={(
        <FileButton label="Import history…" accept=".csv" busy={importing.busy} onFile={(file) => guard(() => preview(file, {}))} />
      )}
    >
      <Split
        panel={draft && (
          <Panel
            key={draft.base.id}
            title={draft.base.label}
            subtitle={count(draft.base.pairing_count, "relationship")}
            onClose={() => guard(() => setDraft(undefined))}
            footer={(
              <Button
                variant="primary"
                unavailable={saving.busy ? "Saving…" : !label ? "Enter a term name." : taken ? "Another term uses this name."
                  : edited ? undefined : "No changes to save."}
                onClick={() => void saving.run(
                  () => api.renameTerm({ path: { session_id: draft.base.id }, body: { label, version: draft.base.version } }),
                  () => refresh(draft.base.id),
                  "Term renamed.",
                )}
              >
                Rename term
              </Button>
            )}
          >
            <ActionError of={saving} onReload={() => guard(reload)} />
            <Field label="Term name" error={taken ? "Another term uses this name." : undefined}>
              {(control) => (
                <input {...control} value={draft.label} onChange={(event) => setDraft({ ...draft, label: event.target.value })} />
              )}
            </Field>
            <p>{draft.base.sources.length > 0 && `From ${draft.base.sources.map(source).join(", ")}. `}
              Added {new Date(draft.base.imported_at).toLocaleDateString()}.</p>
            <div className={styles.actions}>
              <Button onClick={() => guard(() => ask({
                title: `Delete ${draft.base.label}?`,
                body: <p>{count(draft.base.pairing_count, "relationship")} will no longer count toward continuity. This cannot be undone.</p>,
                confirm: "Delete term",
                onConfirm: () => void saving.run(
                  () => api.deleteTerm({ path: { session_id: draft.base.id }, query: { version: draft.base.version } }),
                  () => refresh(),
                  "Term deleted.",
                ),
              }))}>Delete term…</Button>
            </div>
          </Panel>
        )}
      >
        <ReadStatus of={terms} subject="saved terms" />
        <ActionError
          of={importing}
          onReload={() => guard(reload)}
          texts={{ invalid: "Could not use this file. Choose a CSV with swimmer IDs, instructor IDs and terms, saved with UTF-8 encoding. Nothing was saved." }}
        />
        {terms.data && (
          <>
            <div className={styles.toolbar}>
              <Search label="Search terms" value={search} onChange={setSearch} />
              {all.length > 0 && <Download href="/api/historical_pairings" name="historical_pairings.csv">Download history</Download>}
            </div>
            <RecordList
              label="Saved terms"
              what="term"
              rows={all.filter((term) => matches(search, term.label)).map((term) => ({
                key: String(term.id), title: term.label,
                detail: `${count(term.pairing_count, "relationship")}${term.sources.length ? `. ${term.sources.map(source).join(", ")}` : ""}`,
              }))}
              openKey={draft && String(draft.base.id)}
              onOpen={(id) => guard(() => {
                const base = all.find((term) => String(term.id) === id);
                saving.clear();
                setDraft(base && { base, label: base.label });
              })}
              empty={all.length ? "No terms match." : "No saved teaching history."}
            />
          </>
        )}
      </Split>
      {discard}
      {confirming}
    </Page>
  );
}
