import { useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Page, Summary } from "../ui/Page";
import { AssessmentImportReview, type Decisions } from "./AssessmentImport";
import { UNKNOWN_TYPE } from "./references";
import {
  ActionError, FileButton, matches, Panel, ReadStatus, RecordList, Search, Split, styles, Table, useAction, useConfirm,
  useDraftGuard, useSnapshot,
} from "./shared";

const VIEW = "assessments";
const ORIGINS = { import: "File", manual: "Entered by staff", linked: "File, linked by staff", restored: "Restored" };
const EMPTY = { type: "", date: "" };

interface Draft { id: string; adding: boolean; base: api.ListedAssessment | undefined; type: string; date: string }

const today = () => new Date().toLocaleDateString("en-CA");
export const dated = (date: string | null | undefined) => date || "No date";

function Versions({ base, busy, onRestore }: {
  base: api.ListedAssessment;
  busy: boolean;
  onRestore: (version: api.Assessment) => void;
}) {
  const versions = useSnapshot(VIEW, `assessment versions ${base.swimmer_id} ${base.assessment_id} ${base.active}`,
    (signal) => api.assessmentVersions({ path: { swimmer_id: base.swimmer_id } }, signal));
  return (
    <section className={styles.section}>
      <h3>Saved versions</h3>
      <ReadStatus of={versions} subject="saved versions" />
      {versions.data && (
        <Table label="Saved versions" columns={["Type", "Assessed", "Source", ""]}>
          {versions.data.versions.map((item) => (
            <tr key={item.assessment_id}>
              <td>{item.type_name || `Unknown value ${item.swimmer_type_id}`}</td>
              <td>{dated(item.assessment_date)}</td>
              <td>{ORIGINS[item.origin]}<br />{new Date(item.updated_at).toLocaleDateString()}</td>
              <td>
                {item.active ? "In use" : (
                  <Button
                    variant="link"
                    aria-label={`Use ${item.type_name}, ${dated(item.assessment_date)}`}
                    unavailable={busy ? "Saving…" : undefined}
                    onClick={() => onRestore(item)}
                  >
                    Use this version
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </section>
  );
}

function DeleteDialog({ item, onClose, onDelete }: { item: api.ListedAssessment; onClose: () => void; onDelete: () => void }) {
  const [typed, setTyped] = useState("");
  return (
    <Dialog
      title="Delete assessment and history"
      onClose={onClose}
      footer={(
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            unavailable={typed === item.swimmer_id ? undefined : "Type the exact Student ID first."}
            onClick={onDelete}
          >
            Delete permanently
          </Button>
        </>
      )}
    >
      <p>
        Every saved version for {item.name || "this swimmer"}, <code>{item.swimmer_id}</code>, is removed. This cannot be undone.
      </p>
      <Field label="Student ID">
        {(control) => (
          <input {...control} data-autofocus="" autoComplete="off" value={typed} onChange={(event) => setTyped(event.target.value)} />
        )}
      </Field>
    </Dialog>
  );
}

export function AssessmentsView() {
  const [draft, setDraft] = useState<Draft>();
  const [upload, setUpload] = useState<{ file: File; decisions: Decisions; plan: api.AssessmentImport }>();
  const [deleting, setDeleting] = useState<api.ListedAssessment>();
  const [search, setSearch] = useState("");
  const before = draft?.base ? { type: draft.base.active ? draft.base.swimmer_type_id : "", date: draft.base.assessment_date ?? "" } : EMPTY;
  const edited = !!draft && ((draft.adding && draft.id !== "") || draft.type !== before.type || draft.date !== before.date);
  const list = useSnapshot(VIEW, "assessments", (signal) => api.listAssessments({}, signal), edited);
  const [discard, guard] = useDraftGuard(edited || !!upload);
  const [confirming, ask] = useConfirm();
  const saving = useAction();
  const importing = useAction();
  const { data } = list;
  const types = data?.types.filter(({ name }) => name !== UNKNOWN_TYPE) ?? [];

  function open(next: api.Assessments | undefined, id: string | undefined) {
    const base = next?.assessments.find((item) => item.swimmer_id === id);
    setDraft(base && {
      id: base.swimmer_id, adding: false, base,
      type: base.active ? base.swimmer_type_id : "", date: base.assessment_date ?? "",
    });
  }

  async function reload() {
    saving.clear();
    importing.clear();
    setUpload(undefined);
    open((await list.reload()).data, draft?.id);
  }

  function write(request: () => Promise<api.Assessments>, message: string) {
    const id = draft?.id;
    void saving.run(request, async (next) => {
      await list.replace(next);
      open(next, id);
    }, message);
  }

  function save() {
    if (!draft) return;
    const { id, type, date } = draft;
    // Adding uses the listed record too, so an existing assessment is never replaced unseen.
    const seen = draft.base ?? data?.assessments.find((item) => item.swimmer_id === id);
    write(() => api.saveAssessment({
      path: { swimmer_id: id },
      body: { swimmer_type_id: type, assessment_date: date, expected_assessment_id: seen?.assessment_id ?? null },
    }), "Assessment saved.");
  }

  function preview(file: File, decisions: Decisions) {
    void importing.run(
      () => api.importAssessments({ body: { file, decisions: JSON.stringify(decisions) } }),
      (plan) => {
        setDraft(undefined);
        setUpload({ file, decisions, plan });
      },
      undefined, false,
    );
  }

  const unreadable = {
    invalid: "Could not use this file. Choose a CSV or Excel file up to 5 MB with a swimmer type column and Student IDs, or names and birth dates. Nothing was saved.",
  };

  if (upload) {
    return (
      <>
        <AssessmentImportReview
          {...upload}
          assessments={data}
          action={importing}
          onChoose={(decisions) => preview(upload.file, decisions)}
          onReload={() => preview(upload.file, upload.decisions)}
          onCancel={() => guard(() => {
            importing.clear();
            setUpload(undefined);
          })}
          onApply={() => void importing.run(
            () => api.importAssessments({ body: {
              file: upload.file, decisions: JSON.stringify(upload.decisions), apply: "1", version: upload.plan.version,
            } }),
            async () => {
              setUpload(undefined);
              await list.reload();
            },
            "Assessments saved.",
          )}
        />
        {discard}
      </>
    );
  }

  const existing = draft?.adding && data?.assessments.find((item) => item.swimmer_id === draft.id.trim());
  const wrongDate = draft?.date && draft.date > today() ? "Choose today or an earlier date." : undefined;
  return (
    <Page
      fill
      title="Assessments"
      summary={data && <Summary items={[
        { label: "Current swimmers", value: String(data.swimmers) },
        { label: "Assessed", value: String(data.assessed) },
      ]} />}
      actions={(
        <>
          <Button onClick={() => guard(() => {
            saving.clear();
            setDraft({ id: "", adding: true, base: undefined, ...EMPTY });
          })}>Add assessment</Button>
          <FileButton
            label="Import assessments…"
            accept=".csv,.xlsx"
            busy={importing.busy}
            onFile={(file) => guard(() => preview(file, {}))}
          />
        </>
      )}
    >
      <Split
        panel={draft && (
          <Panel
            key={draft.adding ? "new" : draft.id}
            title={draft.adding ? "Add assessment" : draft.base?.name || "Not in the current swimmers"}
            subtitle={!draft.adding && <>Student ID <code>{draft.id}</code></>}
            onClose={() => guard(() => setDraft(undefined))}
            footer={(
              <Button
                variant="primary"
                unavailable={saving.busy ? "Saving…" : !draft.id.trim() ? "Enter the Student ID." : !draft.type ? "Choose a swimmer type."
                  : existing ? "This swimmer already has a saved assessment. Open it from the list."
                    : wrongDate ?? (edited ? undefined : "No changes to save.")}
                onClick={save}
              >
                Save assessment
              </Button>
            )}
          >
            <ActionError
              of={saving}
              onReload={() => guard(() => void reload())}
              texts={{ invalid: "Nothing was saved. Use the exact Student ID of a current swimmer, a listed type and a date up to today." }}
            />
            {draft.adding && (
              <Field label="Student ID">
                {(control) => (
                  <input {...control} autoComplete="off" value={draft.id} onChange={(event) => setDraft({ ...draft, id: event.target.value })} />
                )}
              </Field>
            )}
            <Field label="Swimmer type">
              {(control) => (
                <select {...control} value={draft.type} onChange={(event) => setDraft({ ...draft, type: event.target.value })}>
                  {!before.type && <option value="">Unknown</option>}
                  {before.type && !types.some(({ id }) => id === before.type) && (
                    <option value={before.type}>{draft.base?.type_name || `Unknown value ${before.type}`}</option>
                  )}
                  {types.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
                </select>
              )}
            </Field>
            <Field label="Assessment date" error={wrongDate}>
              {(control) => (
                <input {...control} type="date" max={today()} value={draft.date} onChange={(event) => setDraft({ ...draft, date: event.target.value })} />
              )}
            </Field>
            {draft.base && (
              <>
                <Versions
                  base={draft.base}
                  busy={saving.busy}
                  onRestore={(version) => guard(() => write(() => api.restoreAssessment({
                    path: { swimmer_id: version.swimmer_id },
                    body: { assessment_id: version.assessment_id, expected_assessment_id: draft.base?.assessment_id ?? null },
                  }), "Earlier version in use."))}
                />
                <div className={styles.actions}>
                  {draft.base.active === 1 && (
                    <Button onClick={() => guard(() => ask({
                      title: "Match this swimmer as Unknown?",
                      body: <p>The saved versions stay, so you can use one again later.</p>,
                      confirm: "Use Unknown",
                      onConfirm: () => write(() => api.deactivateAssessment({
                        path: { swimmer_id: draft.id }, query: { assessment_id: draft.base?.assessment_id ?? null },
                      }), "The swimmer is now Unknown."),
                    }))}>Use Unknown…</Button>
                  )}
                  <Button onClick={() => guard(() => setDeleting(draft.base))}>Delete with history…</Button>
                </div>
              </>
            )}
          </Panel>
        )}
      >
        <ReadStatus of={list} subject="saved assessments" />
        <ActionError of={importing} texts={unreadable} onReload={() => guard(() => void reload())} />
        {data && (
          <>
            {data.swimmers === 0 && <p>Import or select swimmers first to add assessments for them.</p>}
            <div className={styles.toolbar}>
              <Search label="Search assessments" value={search} onChange={setSearch} />
            </div>
            <RecordList
              label="Saved assessments"
              what="assessment"
              rows={data.assessments.filter((item) => matches(search, item.name, item.swimmer_id)).map((item) => ({
                key: item.swimmer_id, id: item.swimmer_id, title: item.name || "Not in the current swimmers",
                detail: `${item.active ? item.type_name || `Unknown value ${item.swimmer_type_id}` : "Unknown, set by staff"}. ${dated(item.assessment_date)}`,
              }))}
              openKey={draft?.id}
              onOpen={(id) => guard(() => {
                saving.clear();
                open(data, id);
              })}
              empty={data.assessments.length ? "No assessments match." : "No saved assessments."}
            />
          </>
        )}
      </Split>
      {discard}
      {confirming}
      {deleting && (
        <DeleteDialog
          item={deleting}
          onClose={() => setDeleting(undefined)}
          onDelete={() => {
            const { swimmer_id } = deleting;
            setDeleting(undefined);
            write(() => api.deleteAssessment({ path: { swimmer_id }, body: { confirm: swimmer_id } }), "Assessment and history deleted.");
          }}
        />
      )}
    </Page>
  );
}
