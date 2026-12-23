import { useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Page } from "../ui/Page";
import { UNKNOWN_TYPE, useReference, type ReferencePurpose } from "./references";
import {
  ActionError, matches, Panel, ReadStatus, RecordList, Search, Split, styles, useAction, useDraftGuard,
} from "./shared";

const VIEW = "references";
export const TABLES: Readonly<Record<ReferencePurpose, string>> = {
  personality_colors: "Colors", instructor_styles: "Styles", swimmer_types: "Swimmer types",
};

interface Item { key: string; id: string; fields: Record<string, string>; retired: boolean; wasRetired: boolean }
interface Draft { version: string; items: readonly Item[] }

const label = (column: string) => {
  const words = column.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};

const draftOf = (table: api.ReferenceTable): Draft => ({
  version: table.version,
  items: table.items.map(({ client_key, id, fields, retired = false }) => ({
    key: client_key, id, fields, retired, wasRetired: retired })),
});

const isNew = (item: Item) => !item.id;

export function ReferenceTablesView() {
  const [purpose, setPurpose] = useState<ReferencePurpose>("personality_colors");
  const [draft, setDraft] = useState<Draft>();
  const [openKey, setOpenKey] = useState<string>();
  const [search, setSearch] = useState("");
  const table = useReference(VIEW, purpose, !!draft);
  const [discard, guard] = useDraftGuard(!!draft);
  const saving = useAction();
  const { data } = table;
  const current = draft ?? (data && draftOf(data));
  const items = current?.items ?? [];
  const title = data?.title_field ?? "";
  const nameOf = (item: Item) => item.fields[title]?.trim() ?? "";
  const open = items.find((item) => item.key === openKey);

  function change(next: readonly Item[]) {
    if (current) setDraft({ version: current.version, items: next });
  }
  const update = (key: string, next: Partial<Item>) =>
    change(items.map((item) => (item.key === key ? { ...item, ...next } : item)));

  function problem(item: Item) {
    const name = nameOf(item);
    if (!name) return "Enter a name.";
    return items.some((other) => other !== item && nameOf(other).toLowerCase() === name.toLowerCase())
      ? "Another item uses this name." : undefined;
  }
  const invalid = items.find((item) => !item.wasRetired && problem(item));

  function reset() {
    saving.clear();
    setDraft(undefined);
    setOpenKey(undefined);
  }

  function save() {
    if (!draft) return;
    void saving.run(
      () => api.saveReference({ body: {
        purpose, version: draft.version,
        items: draft.items.map(({ key, id, fields, retired }) => ({
          client_key: key, ...(id && { id }), fields, ...(retired && { retired }) })),
      } }),
      async () => {
        reset();
        await table.reload();
      },
      `${TABLES[purpose]} saved.`,
    );
  }

  return (
    <Page
      fill
      title="Reference tables"
      actions={(
        <>
          {draft && <Button onClick={() => guard(reset)}>Discard changes…</Button>}
          <Button
            variant="primary"
            unavailable={saving.busy ? "Saving…" : !draft ? "No changes to save."
              : invalid && `Fix ${nameOf(invalid) || "the unnamed item"} first. ${problem(invalid)}`}
            onClick={save}
          >
            Save {TABLES[purpose].toLowerCase()}
          </Button>
        </>
      )}
    >
      <Split
        panel={open && data && (
          <Panel
            key={open.key}
            title={nameOf(open) || `New ${data.item_singular}`}
            subtitle={isNew(open) ? "Not saved yet" : <>ID <code>{open.id}</code></>}
            onClose={() => setOpenKey(undefined)}
          >
            {data.field_columns.map((column) => (open.wasRetired ? (
              <div key={column}><strong>{label(column)}</strong><p>{open.fields[column] || "Not set"}</p></div>
            ) : (
              <Field key={column} label={label(column)} error={column === title ? problem(open) : undefined}>
                {(control) => (
                  <input
                    {...control}
                    value={open.fields[column] ?? ""}
                    onChange={(event) => update(open.key, { fields: { ...open.fields, [column]: event.target.value } })}
                  />
                )}
              </Field>
            )))}
            {open.wasRetired ? (
              <p>Retired. Existing profiles keep it, and nobody new can choose it.</p>
            ) : purpose !== "swimmer_types" && !isNew(open) ? (
              <div className={styles.section}>
                <p>{open.retired
                  ? "This retires when you save. Existing profiles keep it, and retirement cannot be undone after saving."
                  : "Retire a value you no longer use. Existing profiles keep it."}</p>
                <div className={styles.actions}>
                  <Button onClick={() => update(open.key, { retired: !open.retired })}>
                    {open.retired ? "Undo retirement" : `Retire ${data.item_singular}`}
                  </Button>
                </div>
              </div>
            ) : (
              <div className={styles.actions}>
                <Button onClick={() => {
                  setOpenKey(undefined);
                  change(items.filter((item) => item !== open));
                }}>
                  Remove {data.item_singular}
                </Button>
              </div>
            )}
          </Panel>
        )}
      >
        <ReadStatus of={table} subject={TABLES[purpose].toLowerCase()} />
        <ActionError
          of={saving}
          onReload={() => guard(() => {
            reset();
            void table.reload();
          })}
        />
        <div className={styles.toolbar}>
          <label>
            Table
            <select value={purpose} onChange={(event) => {
              const next = event.target.value as ReferencePurpose;
              guard(() => {
                reset();
                setSearch("");
                setPurpose(next);
              });
            }}>
              {Object.entries(TABLES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <Search label="Search this table" value={search} onChange={setSearch} />
          {data && (
            <Button onClick={() => {
              const key = `new-${crypto.randomUUID()}`;
              const fields = Object.fromEntries(data.field_columns.map((column) => [column, ""]));
              change([{ key, id: "", fields, retired: false, wasRetired: false }, ...items]);
              setSearch("");
              setOpenKey(key);
            }}>
              Add {data.item_singular}
            </Button>
          )}
        </div>
        {data && (
          <RecordList
            label={TABLES[purpose]}
            what="item"
            rows={items
              .filter((item) => purpose !== "swimmer_types" || nameOf(item).toLowerCase() !== UNKNOWN_TYPE.toLowerCase())
              .filter((item) => matches(search, ...Object.values(item.fields)))
              .map((item) => ({
                key: item.key, id: item.id || "Not saved yet", title: nameOf(item) || "Unnamed",
                detail: [item.retired && (item.wasRetired ? "Retired" : "Retires when saved"),
                  ...data.field_columns.filter((column) => column !== title).map((column) => item.fields[column])]
                  .filter(Boolean).join(". "),
                flag: !item.wasRetired && problem(item),
              }))}
            openKey={openKey}
            onOpen={setOpenKey}
            empty={search ? "No items match." : "This table is empty."}
          />
        )}
      </Split>
      {discard}
    </Page>
  );
}
