import { useState } from "react";
import type { ApplyImport, ProfileImport } from "../api/generated";
import { Button } from "../ui/Button";
import { Notice, Page } from "../ui/Page";
import { FIELD_NAMES } from "./profileFields";
import { traitName, type useTraits } from "./references";
import { ActionError, count, Split, styles, Table, useAction, useCapped, useHeadingFocus } from "./shared";

type Accepted = ApplyImport["accepted_ids"];

/** Nothing is saved until the operator applies the chosen rows and fields. */
export function ImportReview({ plan, traits, action, onCancel, onApply, onReload }: {
  plan: ProfileImport;
  traits: ReturnType<typeof useTraits>;
  action: ReturnType<typeof useAction>;
  onCancel: () => void;
  onApply: (accepted: Accepted) => void;
  onReload: () => void;
}) {
  useHeadingFocus();
  const [added, setAdded] = useState<ReadonlySet<string>>(() => new Set(plan.new.map((item) => item.instructor_id)));
  const [fields, setFields] = useState<Readonly<Record<string, readonly string[]>>>(() => (
    Object.fromEntries(plan.changed.map((item) => [item.instructor_id, item.changes.map(({ field }) => field)]))));
  const [newRows, moreNew] = useCapped(plan.new, "new profile");
  const [changedRows, moreChanged] = useCapped(plan.changed, "changed profile");
  const [missing, moreMissing] = useCapped(plan.missing_from_csv, "profile");

  const accepted: Accepted = [
    ...added,
    ...Object.entries(fields).filter(([, chosen]) => chosen.length)
      .map(([instructor_id, chosen]) => ({ instructor_id, fields: [...chosen] })),
  ];

  function show(field: string, value: string | number | null) {
    if (value === null || value === "") return "Not set";
    if (field.endsWith("_color_id")) return traitName(traits.color, String(value));
    if (field.endsWith("_style_id")) return traitName(traits.style, String(value));
    if (field === "is_team_captain" || field.startsWith("can_teach")) return Number(value) ? "Yes" : "No";
    return String(value);
  }

  function toggle(id: string, field: string) {
    const chosen = fields[id] ?? [];
    setFields({ ...fields, [id]: chosen.includes(field) ? chosen.filter((name) => name !== field) : [...chosen, field] });
  }

  return (
    <Page
      fill
      title="Review profile import"
      actions={(
        <>
          <Button onClick={onCancel}>Cancel import</Button>
          <Button
            variant="primary"
            unavailable={action.busy ? "Saving…" : accepted.length ? undefined : "Choose at least one profile."}
            onClick={() => onApply(accepted)}
          >
            Save {count(accepted.length, "profile")}
          </Button>
        </>
      )}
    >
      <Split>
        <ActionError of={action} onReload={onReload} />
        {plan.warnings.length > 0 && (
          <Notice tone="warning">
            <ul className={styles.bullets}>{plan.warnings.map((text) => <li key={text}>{text}</li>)}</ul>
          </Notice>
        )}
        {!plan.new.length && !plan.changed.length && <p>Every profile in this file is already saved.</p>}
        {plan.changed.length > 0 && (
          <section className={styles.section}>
            <h2>{count(plan.changed.length, "changed profile")}</h2>
            <Table label="Changed profiles" columns={["Use", "Instructor", "Field", "Saved", "File"]}>
              {changedRows.flatMap((item) => item.changes.map(({ field, old, new: next }, index) => (
                <tr key={`${item.instructor_id} ${field}`}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Use the file value for ${item.current_name || item.name}, ${FIELD_NAMES[field]}`}
                      checked={fields[item.instructor_id]?.includes(field) ?? false}
                      onChange={() => toggle(item.instructor_id, field)}
                    />
                  </td>
                  <td>{index === 0 && <>{item.current_name || item.name} <code>{item.instructor_id}</code></>}</td>
                  <td>{FIELD_NAMES[field]}</td>
                  <td>{show(field, old)}</td>
                  <td>{show(field, next)}</td>
                </tr>
              )))}
            </Table>
            {moreChanged}
          </section>
        )}
        {plan.new.length > 0 && (
          <section className={styles.section}>
            <h2>{count(plan.new.length, "new profile")}</h2>
            <Table label="New profiles" columns={["Add", "Instructor", "ID"]}>
              {newRows.map((item) => {
                const name = `${item.first_name} ${item.last_name}`.trim();
                return (
                  <tr key={item.instructor_id}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Add ${name}, ${item.instructor_id}`}
                        checked={added.has(item.instructor_id)}
                        onChange={() => {
                          const next = new Set(added);
                          if (!next.delete(item.instructor_id)) next.add(item.instructor_id);
                          setAdded(next);
                        }}
                      />
                    </td>
                    <td>{name}</td>
                    <td><code>{item.instructor_id}</code></td>
                  </tr>
                );
              })}
            </Table>
            {moreNew}
          </section>
        )}
        {plan.missing_from_csv.length > 0 && (
          <section className={styles.section}>
            <h2>{count(plan.missing_from_csv.length, "saved profile")} not in this file</h2>
            <p>These stay saved.</p>
            <ul>{missing.map((item) => <li key={item.instructor_id}>{item.name} <code>{item.instructor_id}</code></li>)}</ul>
            {moreMissing}
          </section>
        )}
        {plan.unchanged > 0 && <p className={styles.muted}>{count(plan.unchanged, "profile")} already up to date.</p>}
      </Split>
    </Page>
  );
}
