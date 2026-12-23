import { useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Page } from "../ui/Page";
import { FIELD_NAMES, QUALIFICATIONS, Qualification, TRAIT_FIELDS, TraitSelect } from "./profileFields";
import {
  ActionError, count, matches, Panel, ReadStatus, RecordList, Search, Split, styles, useAction, useDraftGuard, useSnapshot,
} from "./shared";

const VIEW = "instructor-file";
type Field = (typeof TRAIT_FIELDS)[number][0] | (typeof QUALIFICATIONS)[number][0];
type Changes = Omit<api.ProfileUpdate, "source_row_number">;
interface Draft { row: api.SourceProfile; version: string; changes: Changes }

/** Rows are identified by their place in the file, because partner exports can leave staff IDs blank. */
export function InstructorFileView() {
  const [draft, setDraft] = useState<Draft>();
  const [search, setSearch] = useState("");
  const dirty = !!draft && Object.keys(draft.changes).length > 0;
  const file = useSnapshot(VIEW, "instructor file", (signal) => api.loadSourceProfiles({ body: {} }, signal), dirty);
  const [discard, guard] = useDraftGuard(dirty);
  const saving = useAction();
  const { data } = file;
  const colors = data?.colors.map((item) => ({ ...item, retired: item.retired ?? false })) ?? [];
  const stylesList = data?.styles.map((item) => ({ ...item, retired: item.retired ?? false })) ?? [];

  function open(next: api.SourceProfiles | undefined, number: number | undefined) {
    const row = next?.instructors.find((item) => item.source_row_number === number);
    setDraft(next && row && { row, version: next.source_version, changes: {} });
  }

  async function reload() {
    saving.clear();
    open((await file.reload()).data, draft?.row.source_row_number);
  }

  function set(field: Field, value: string | boolean | null) {
    if (!draft) return;
    const { [field]: _, ...rest } = draft.changes;
    setDraft({ ...draft, changes: value === draft.row[field] ? rest : { ...rest, [field]: value } });
  }

  function save() {
    if (!draft) return;
    const { row: { source_row_number }, version, changes } = draft;
    void saving.run(
      () => api.saveSourceProfiles({ body: { source_version: version, updates: [{ source_row_number, ...changes }] } }),
      async (next) => {
        await file.replace(next);
        open(next, source_row_number);
      },
      "Instructor file saved.",
    );
  }

  const rows = data?.instructors.filter((item) => matches(search, item.name, item.instructor_id)) ?? [];
  const value = <Name extends Field>(name: Name) => (
    draft && name in draft.changes ? draft.changes[name] : draft?.row[name]) as api.SourceProfile[Name];

  return (
    <Page fill title="Instructor file">
      <Split
        panel={draft && (
          <Panel
            key={draft.row.source_row_number}
            title={draft.row.name || "Unnamed"}
            subtitle={draft.row.instructor_id
              ? <>Instructor ID <code>{draft.row.instructor_id}</code></> : `File row ${draft.row.source_row_number}`}
            onClose={() => guard(() => setDraft(undefined))}
            footer={(
              <Button
                variant="primary"
                unavailable={saving.busy ? "Saving…" : dirty ? undefined : "No changes to save."}
                onClick={save}
              >
                Save to file
              </Button>
            )}
          >
            <ActionError
              of={saving}
              onReload={() => guard(() => void reload())}
              reloadInvalid
              texts={{
                invalid: "Nothing was saved. The file may have changed after you opened it, or a value was retired. Reload it before trying again.",
                failed: "Could not save the file. Close it in other apps, then reload to check it.",
              }}
            />
            {draft.row.missing_fields.length > 0 && (
              <p>Not set in the file: {draft.row.missing_fields.map((name) => FIELD_NAMES[name] ?? name).join(", ")}</p>
            )}
            <div className={styles.pair}>
              {TRAIT_FIELDS.map(([field, label, kind]) => (
                <TraitSelect
                  key={field}
                  label={label}
                  options={kind === "color" ? colors : stylesList}
                  value={value(field)}
                  saved={draft.row[field]}
                  onChange={(next) => set(field, next)}
                />
              ))}
            </div>
            <fieldset className={styles.group}>
              <legend>Can teach</legend>
              {QUALIFICATIONS.map(([field, label]) => (
                <Qualification key={field} label={label} value={value(field)} onChange={(next) => set(field, next)} />
              ))}
            </fieldset>
          </Panel>
        )}
      >
        <ReadStatus of={file} subject="the selected instructor file" />
        {data && (
          <>
            <p>Changes are written to <strong>{data.source_file_name}</strong>. Saved profiles are separate.</p>
            <div className={styles.toolbar}>
              <Search label="Search this file" value={search} onChange={setSearch} />
            </div>
            <RecordList
              label="Instructors in the selected file"
              what="instructor"
              rows={rows.map((item) => ({
                key: String(item.source_row_number), title: item.name || "Unnamed",
                id: item.instructor_id || `Row ${item.source_row_number}`, detail: item.position,
                flag: item.missing_fields.length > 0 && `${count(item.missing_fields.length, "field")} not set`,
              }))}
              openKey={draft && String(draft.row.source_row_number)}
              onOpen={(key) => guard(() => {
                saving.clear();
                open(data, Number(key));
              })}
              empty={data.instructors.length ? "No instructors match." : "This file has no active instructors."}
            />
          </>
        )}
      </Split>
      {discard}
    </Page>
  );
}
