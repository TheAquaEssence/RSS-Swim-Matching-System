import { useState } from "react";
import * as api from "../api/generated";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { announce } from "../ui/LiveRegion";
import { Page, Summary } from "../ui/Page";
import { ImportReview } from "./InstructorImport";
import { FIELD_NAMES, QUALIFICATIONS, Qualification, TRAIT_FIELDS, TraitSelect } from "./profileFields";
import { traitName, useTraits, type Trait } from "./references";
import {
  ActionError, count, Download, FileButton, matches, operator, Panel, ReadStatus, RecordList, Search, Split, styles,
  Table, useAction, useConfirm, useDraftGuard, useSnapshot,
} from "./shared";

const VIEW = "instructors";
type Instructor = api.Instructor;
type Capability = "can_teach_babies" | "can_teach_adults" | "can_teach_adapted";
type Values = Pick<Instructor, "first_name" | "last_name" | "is_team_captain" | Capability
  | (typeof TRAIT_FIELDS)[number][0]>;
interface Draft { base: Instructor; values: Values }

const SORTS = {
  last: { label: "Last name", by: (item: Instructor) => `${item.last_name} ${item.first_name}` },
  first: { label: "First name", by: (item: Instructor) => `${item.first_name} ${item.last_name}` },
  incomplete: { label: "Incomplete first", by: (item: Instructor) => `${item.needs_update ? 0 : 1} ${item.last_name}` },
};

export const fullName = ({ first_name, last_name }: { first_name: string; last_name: string }) =>
  `${first_name} ${last_name}`.trim() || "Unnamed";

const editable = (item: Instructor): Values => ({
  first_name: item.first_name, last_name: item.last_name, is_team_captain: item.is_team_captain,
  can_teach_babies: item.can_teach_babies, can_teach_adults: item.can_teach_adults,
  can_teach_adapted: item.can_teach_adapted,
  primary_color_id: item.primary_color_id, secondary_color_id: item.secondary_color_id,
  primary_style_id: item.primary_style_id, secondary_style_id: item.secondary_style_id,
});

function changesOf({ base, values }: Draft): Partial<Values> {
  const saved = editable(base);
  return Object.fromEntries(Object.entries(values).filter(([field, value]) => saved[field as keyof Values] !== value));
}

const missing = (item: Instructor) => [...TRAIT_FIELDS, ...QUALIFICATIONS]
  .filter(([field]) => item[field] === null || item[field] === "").map(([field]) => FIELD_NAMES[field]);

function teaches(item: Instructor) {
  const able = QUALIFICATIONS.filter(([field]) => item[field] === 1).map(([, name]) => name.toLowerCase());
  return [item.is_team_captain ? "Team captain" : "", able.length ? `Teaches ${able.join(", ")}` : ""]
    .filter(Boolean).join(". ") || undefined;
}

function Editor({ draft, colors, stylesList, onChange, onClose, onSave, action, onReload }: {
  draft: Draft;
  colors: readonly Trait[];
  stylesList: readonly Trait[];
  onChange: (values: Values) => void;
  onClose: () => void;
  onSave: () => void;
  action: ReturnType<typeof useAction>;
  onReload: () => void;
}) {
  const { base, values } = draft;
  const set = (change: Partial<Values>) => onChange({ ...values, ...change });
  const changed = Object.keys(changesOf(draft)).length > 0;
  return (
    <Panel
      title={fullName(base)}
      subtitle={<>Instructor ID <code>{base.instructor_id}</code></>}
      onClose={onClose}
      footer={(
        <Button
          variant="primary"
          unavailable={action.busy ? "Saving…" : changed ? undefined : "No changes to save."}
          onClick={onSave}
        >
          Save profile
        </Button>
      )}
    >
      <ActionError of={action} onReload={onReload} />
      <div className={styles.pair}>
        {(["first_name", "last_name"] as const).map((field) => (
          <Field key={field} label={FIELD_NAMES[field] ?? field}>
            {(control) => (
              <input {...control} value={values[field]} onChange={(event) => set({ [field]: event.target.value })} />
            )}
          </Field>
        ))}
      </div>
      <div className={styles.pair}>
        {TRAIT_FIELDS.map(([field, label, kind]) => (
          <TraitSelect
            key={field}
            label={label}
            options={kind === "color" ? colors : stylesList}
            value={values[field]}
            saved={base[field]}
            onChange={(value) => set({ [field]: value })}
          />
        ))}
      </div>
      <fieldset className={styles.group}>
        <legend>Can teach</legend>
        {QUALIFICATIONS.map(([field, label]) => (
          <Qualification
            key={field}
            label={label}
            value={values[field] === null ? null : values[field] === 1}
            onChange={(value) => set({ [field]: value === null ? null : Number(value) })}
          />
        ))}
        <label className={styles.check}>
          <input
            type="checkbox"
            checked={values.is_team_captain === 1}
            onChange={(event) => set(event.target.checked
              ? { is_team_captain: 1, can_teach_babies: 1, can_teach_adults: 1, can_teach_adapted: 1 }
              : { is_team_captain: 0 })}
          />
          Team captain, who can teach every group
        </label>
      </fieldset>
      {base.updated_at && (
        <p className={styles.muted}>
          Saved {new Date(base.updated_at).toLocaleString()}{base.updated_by && ` by ${base.updated_by}`}
        </p>
      )}
    </Panel>
  );
}

function Staffing({ onClose }: { onClose: () => void }) {
  const stats = useSnapshot(VIEW, "instructor stats", (signal) => api.instructorStats({}, signal));
  const { data } = stats;
  return (
    <Panel title="Staffing overview" onClose={onClose}>
      <ReadStatus of={stats} subject="the staffing overview" />
      {data && (
        <>
          <p>{data.complete} of {count(data.total, "profile")} complete</p>
          <Table label="Qualified instructors" columns={["Can teach", "Instructors"]}>
            {QUALIFICATIONS.map(([field, name]) => (
              <tr key={field}><td>{name}</td><td>{data.capabilities[field]}</td></tr>
            ))}
            <tr><td>Team captains</td><td>{data.capabilities.is_team_captain}</td></tr>
          </Table>
          {([["Color", data.colors], ["Style", data.styles]] as const).map(([kind, traits]) => (
            <Table key={kind} label={`Instructors by ${kind.toLowerCase()}`} columns={[kind, "Primary", "Secondary"]}>
              {traits.map(({ id, name, primary, secondary }) => (
                <tr key={id ?? "none"}><td>{name ?? id ?? "Not set"}</td><td>{primary}</td><td>{secondary}</td></tr>
              ))}
            </Table>
          ))}
        </>
      )}
    </Panel>
  );
}

export function InstructorsView() {
  const [draft, setDraft] = useState<Draft>();
  const [plan, setPlan] = useState<api.ProfileImport>();
  const [side, setSide] = useState(false);
  const [search, setSearch] = useState("");
  const [incomplete, setIncomplete] = useState(false);
  const [sort, setSort] = useState<keyof typeof SORTS>("last");
  const dirty = !!plan || (!!draft && Object.keys(changesOf(draft)).length > 0);
  const list = useSnapshot(VIEW, "instructors", (signal) => api.listInstructors({ query: {} }, signal), dirty);
  const last = useSnapshot(VIEW, "instructor import", (signal) => api.lastInstructorImport({}, signal));
  const traits = useTraits(VIEW);
  const [discard, guard] = useDraftGuard(dirty);
  const [confirming, ask] = useConfirm();
  const saving = useAction();
  const importing = useAction();

  const all = list.data?.instructors ?? [];
  const shown = all
    .filter((item) => (!incomplete || item.needs_update) && matches(search, fullName(item), item.instructor_id))
    .sort((a, b) => SORTS[sort].by(a).localeCompare(SORTS[sort].by(b)));
  const query = new URLSearchParams();
  if (incomplete) query.set("needs_update", "true");
  if (search.trim()) query.set("q", search.trim());

  function open(id: string) {
    const base = all.find((item) => item.instructor_id === id);
    if (!base) return;
    guard(() => {
      saving.clear();
      setSide(false);
      setDraft({ base, values: editable(base) });
    });
  }

  async function reload() {
    saving.clear();
    importing.clear();
    setPlan(undefined);
    await last.reload();
    const { data } = await list.reload();
    const base = data?.instructors.find((item) => item.instructor_id === draft?.base.instructor_id);
    setDraft(base && { base, values: editable(base) });
  }

  function save() {
    if (!draft) return;
    void saving.run(
      () => api.updateInstructor({
        path: { instructor_id: draft.base.instructor_id },
        body: { ...changesOf(draft), expected_updated_at: draft.base.updated_at, ...operator() },
      }),
      async ({ instructor }) => {
        setDraft({ base: instructor, values: editable(instructor) });
        if (list.data) {
          await list.replace({ ...list.data, instructors: all.map((item) => (
            item.instructor_id === instructor.instructor_id ? instructor : item)) });
        }
      },
      "Profile saved.",
    );
  }

  const record = last.data?.last_import;
  function undo() {
    if (!record) return;
    ask({
      title: "Undo the last profile import?",
      confirm: "Undo import",
      body: (
        <>
          <p>{record.summary}, imported {new Date(record.imported_at).toLocaleString()}.</p>
          <p>Profiles it changed return to their earlier values, including any edits made since. Profiles it added are removed. This cannot be redone.</p>
        </>
      ),
      onConfirm: () => void importing.run(
        () => api.undoInstructorImport({ body: { history_id: record.id } }),
        async ({ restored, removed }) => {
          await reload();
          announce(`Import undone. ${restored} restored, ${removed} removed.`);
        },
      ),
    });
  }

  if (plan) {
    return (
      <>
        <ImportReview
          plan={plan}
          traits={traits}
          action={importing}
          onCancel={() => guard(() => {
            importing.clear();
            setPlan(undefined);
          })}
          onReload={() => void reload()}
          onApply={(accepted_ids) => void importing.run(
            () => api.applyInstructorImport({ body: { csv: plan.csv, version: plan.version, accepted_ids, ...operator() } }),
            async ({ created, updated }) => {
              await reload();
              announce(`Import saved. ${created} added, ${updated} updated.`);
            },
          )}
        />
        {discard}
      </>
    );
  }

  return (
    <Page
      fill
      title="Instructor profiles"
      summary={list.data && <Summary items={[
        { label: "Profiles", value: String(all.length) },
        { label: "Incomplete", value: String(all.filter((item) => item.needs_update).length) },
      ]} />}
      actions={(
        <>
          <Button onClick={() => guard(() => {
            setDraft(undefined);
            setSide(true);
          })}>Staffing overview</Button>
          <FileButton
            label="Import profiles…"
            accept=".csv,.xlsx,.xlsm"
            busy={importing.busy}
            onFile={(file) => guard(() => void importing.run(
              () => api.previewInstructorImport({ body: { file } }),
              (next) => {
                setDraft(undefined);
                setPlan(next);
              },
              undefined, false,
            ))}
          />
        </>
      )}
    >
      <Split
        panel={draft ? (
          <Editor
            key={draft.base.instructor_id}
            draft={draft}
            colors={traits.color}
            stylesList={traits.style}
            action={saving}
            onChange={(values) => setDraft({ ...draft, values })}
            onClose={() => guard(() => setDraft(undefined))}
            onSave={save}
            onReload={() => guard(() => void reload())}
          />
        ) : side && <Staffing onClose={() => setSide(false)} />}
      >
        <ReadStatus of={list} subject="instructor profiles" />
        {traits.failed && <ReadStatus of={traits.failed} subject="colors and styles" />}
        <ActionError
          of={importing}
          onReload={() => guard(() => void reload())}
          texts={{ invalid: "Could not read this file. Choose a CSV or Excel file with instructor IDs and names. Nothing was saved." }}
        />
        <div className={styles.toolbar}>
          <Search label="Search instructors" value={search} onChange={setSearch} />
          <label>
            Sort by
            <select value={sort} onChange={(event) => setSort(event.target.value as keyof typeof SORTS)}>
              {Object.entries(SORTS).map(([id, { label }]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <label>
            <input type="checkbox" checked={incomplete} onChange={(event) => setIncomplete(event.target.checked)} />
            Incomplete only
          </label>
          <Download href={`/api/instructors/export${query.size ? `?${query}` : ""}`} name="instructors.csv">
            Export {incomplete || search.trim() ? "these profiles" : "profiles"}
          </Download>
          {record && <Button variant="link" onClick={() => guard(undo)}>Undo last import…</Button>}
        </div>
        {list.data && (
          <RecordList
            label="Instructor profiles"
            what="profile"
            rows={shown.map((item) => {
              const gaps = missing(item);
              return {
                key: item.instructor_id, id: item.instructor_id, title: fullName(item),
                detail: [traitName(traits.color, item.primary_color_id), traitName(traits.style, item.primary_style_id),
                  teaches(item)].filter((text) => text && text !== "Not set").join(". "),
                flag: item.needs_update && (gaps.length ? `${gaps.length} not set` : "Not confirmed"),
              };
            })}
            openKey={draft?.base.instructor_id}
            onOpen={open}
            empty={all.length ? "No profiles match." : "No saved profiles. Import a file to add them."}
          />
        )}
      </Split>
      {discard}
      {confirming}
    </Page>
  );
}
