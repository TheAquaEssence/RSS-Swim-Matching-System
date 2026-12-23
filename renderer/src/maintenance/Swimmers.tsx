import { useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Page } from "../ui/Page";
import {
  ActionError, matches, Panel, ReadStatus, RecordList, Search, Split, styles, useAction, useDraftGuard, useSnapshot,
} from "./shared";

const VIEW = "swimmers";
const NEEDS = [["", "Unknown"], ["1", "Yes"], ["0", "No"]] as const;
type Key = Exclude<keyof api.SwimmerRow, "swimmer_id">;
interface Draft { base: api.SwimmerRow; version: string; values: api.SwimmerRow }

const name = (row: api.SwimmerRow) => `${row.first_name} ${row.last_name}`.trim() || "Unnamed";

/** Send only the touched fields, so untouched text in the file stays exactly as it was. */
const changesOf = ({ base, values }: Draft) => Object.fromEntries(
  (Object.keys(values) as (keyof api.SwimmerRow)[]).filter((key) => values[key] !== base[key]).map((key) => [key, values[key]]),
);

function problems({ age, dob }: api.SwimmerRow): { age?: string | undefined; dob?: string | undefined } {
  return {
    age: age.trim() && !(Number(age) >= 0 && Number(age) <= 100) ? "Enter an age from 0 to 100." : undefined,
    dob: dob.trim() && !/^\d{4}-\d{2}-\d{2}$/.test(dob) ? "Enter the date as YYYY-MM-DD." : undefined,
  };
}

export function SwimmersView() {
  const [draft, setDraft] = useState<Draft>();
  const [search, setSearch] = useState("");
  const dirty = !!draft && Object.keys(changesOf(draft)).length > 0;
  const roster = useSnapshot(VIEW, "run swimmers", (signal) => api.runSwimmers({}, signal), dirty);
  const [discard, guard] = useDraftGuard(dirty);
  const saving = useAction();
  const { data } = roster;
  const typeName = (id: string) => data?.types.find((type) => type.id === id)?.name ?? (id ? `Unknown value ${id}` : "Unknown");

  function open(next: api.RunSwimmers | undefined, id: string | undefined) {
    const base = next?.swimmers.find((item) => item.swimmer_id === id);
    setDraft(next && base && { base, version: next.version, values: base });
  }

  async function reload() {
    saving.clear();
    open((await roster.reload()).data, draft?.base.swimmer_id);
  }

  function save() {
    if (!draft) return;
    const { base: { swimmer_id }, version } = draft;
    void saving.run(
      () => api.saveRunSwimmer({ body: { swimmer_id, version, changes: changesOf(draft) } }),
      async (next) => {
        await roster.replace(next);
        open(next, swimmer_id);
      },
      "Swimmer details saved. Match again to use them.",
    );
  }

  const errors: ReturnType<typeof problems> = draft ? problems(draft.values) : {};
  const text = (key: Key, label: string, error?: string) => draft && (
    <Field label={label} error={error}>
      {(control) => (
        <input
          {...control}
          value={draft.values[key]}
          onChange={(event) => setDraft({ ...draft, values: { ...draft.values, [key]: event.target.value } })}
        />
      )}
    </Field>
  );
  const choose = (key: "swimmer_type_id" | "has_special_needs", label: string, options: readonly (readonly [string, string])[]) => (
    draft && (
      <Field label={label}>
        {(control) => (
          <select
            {...control}
            value={draft.values[key]}
            onChange={(event) => setDraft({ ...draft, values: { ...draft.values, [key]: event.target.value } })}
          >
            {!options.some(([id]) => id === draft.base[key]) && <option value={draft.base[key]}>{typeName(draft.base[key])}</option>}
            {options.map(([id, optionName]) => <option key={id} value={id}>{optionName}</option>)}
          </select>
        )}
      </Field>
    ));

  return (
    <Page fill title="Swimmer details">
      <Split
        panel={draft && (
          <Panel
            key={draft.base.swimmer_id}
            title={name(draft.base)}
            subtitle={<>Student ID <code>{draft.base.swimmer_id}</code></>}
            onClose={() => guard(() => setDraft(undefined))}
            footer={(
              <Button
                variant="primary"
                unavailable={saving.busy ? "Saving…" : !dirty ? "No changes to save."
                  : errors.age ?? errors.dob}
                onClick={save}
              >
                Save swimmer details
              </Button>
            )}
          >
            <ActionError
              of={saving}
              onReload={() => guard(() => void reload())}
              texts={{ outdated: "Matching is running, or the selected swimmers changed. Nothing was saved. Wait for matching to finish, then reload." }}
            />
            <div className={styles.pair}>
              {text("first_name", "First name")}
              {text("last_name", "Last name")}
              {text("dob", "Date of birth, YYYY-MM-DD", errors.dob)}
              {text("age", "Age in years", errors.age)}
            </div>
            {choose("swimmer_type_id", "Swimmer type", data?.types.map((type) => [type.id, type.name] as const) ?? [])}
            {choose("has_special_needs", "Requires adapted teaching", NEEDS)}
            <Field label="Adapted teaching details">
              {(control) => (
                <textarea
                  {...control}
                  className={styles.control}
                  rows={4}
                  maxLength={10000}
                  value={draft.values.special_needs_details}
                  onChange={(event) => setDraft({ ...draft, values: { ...draft.values, special_needs_details: event.target.value } })}
                />
              )}
            </Field>
          </Panel>
        )}
      >
        <ReadStatus of={roster} subject="the selected swimmers" />
        {data && (
          <>
            <p>Edits apply to the selected single-slot files, not to saved records. A new import starts again from its own file.</p>
            <div className={styles.toolbar}>
              <Search label="Search swimmers" value={search} onChange={setSearch} />
            </div>
            <RecordList
              label="Swimmers in the selected file"
              what="swimmer"
              rows={data.swimmers.filter((item) => matches(search, name(item), item.swimmer_id)).map((item) => ({
                key: item.swimmer_id, id: item.swimmer_id, title: name(item),
                detail: [item.age && `Age ${item.age}`, typeName(item.swimmer_type_id),
                  item.has_special_needs === "1" && "Requires adapted teaching"].filter(Boolean).join(". "),
              }))}
              openKey={draft?.base.swimmer_id}
              onOpen={(id) => guard(() => {
                saving.clear();
                open(data, id);
              })}
              empty={data.swimmers.length ? "No swimmers match." : "The selected file has no swimmers."}
            />
          </>
        )}
      </Split>
      {discard}
    </Page>
  );
}
