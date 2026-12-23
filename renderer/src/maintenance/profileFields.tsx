import { useId } from "react";
import { Field } from "../ui/Field";
import { traitName, type Trait } from "./references";
import { styles } from "./shared";

export const TRAIT_FIELDS = [
  ["primary_color_id", "Primary color", "color"],
  ["secondary_color_id", "Secondary color", "color"],
  ["primary_style_id", "Primary style", "style"],
  ["secondary_style_id", "Secondary style", "style"],
] as const;

export const QUALIFICATIONS = [
  ["can_teach_babies", "Babies"],
  ["can_teach_adults", "Adults"],
  ["can_teach_adapted", "Adapted needs"],
] as const;

export const FIELD_NAMES: Readonly<Record<string, string>> = {
  first_name: "First name",
  last_name: "Last name",
  is_team_captain: "Team captain",
  ...Object.fromEntries(TRAIT_FIELDS.map(([field, name]) => [field, name])),
  ...Object.fromEntries(QUALIFICATIONS.map(([field, name]) => [field, `Teaches ${name.toLowerCase()}`])),
};

/** A retired value can stay where it is already saved. It cannot be newly chosen. */
export function TraitSelect({ label, options, value, saved, onChange }: {
  label: string;
  options: readonly Trait[];
  value: string | null;
  saved: string | null;
  onChange: (value: string | null) => void;
}) {
  const known = options.some(({ id }) => id === saved);
  return (
    <Field label={label}>
      {(control) => (
        <select {...control} value={value ?? ""} onChange={(event) => onChange(event.target.value || null)}>
          <option value="">Not set</option>
          {options.filter(({ id, retired }) => !retired || id === saved).map(({ id, name, retired }) => (
            <option key={id} value={id}>{retired ? `${name} (retired)` : name}</option>
          ))}
          {saved && !known && <option value={saved}>{traitName(options, saved)}</option>}
        </select>
      )}
    </Field>
  );
}

/** Not set is unknown. It is never treated as No. */
export function Qualification({ label, value, onChange }: {
  label: string;
  value: boolean | null;
  onChange: (value: boolean | null) => void;
}) {
  const name = useId();
  return (
    <fieldset className={styles.choice}>
      <legend>{label}</legend>
      <div>
        {([["Yes", true], ["No", false], ["Not set", null]] as const).map(([text, option]) => (
          <label key={text}>
            <input type="radio" name={name} checked={value === option} onChange={() => onChange(option)} />
            {text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
