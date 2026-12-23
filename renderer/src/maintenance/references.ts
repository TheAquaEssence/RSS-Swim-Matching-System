import { loadReference, type ReferenceTable } from "../api/generated";
import { useSnapshot } from "./shared";

export type ReferencePurpose = ReferenceTable["purpose"];
export interface Trait { id: string; name: string; retired: boolean }

/** Unknown is the absence of an assessment, not a type to choose or rename. */
export const UNKNOWN_TYPE = "Non-Response / Unknown";

export const useReference = (view: string, purpose: ReferencePurpose, dirty = false) => useSnapshot(
  view, `reference ${purpose}`, (signal) => loadReference({ body: { purpose } }, signal), dirty,
);

/** Colors and styles in saved order, as choices for profile editors. */
export function useTraits(view: string) {
  const colors = useReference(view, "personality_colors");
  const styles = useReference(view, "instructor_styles");
  const options = (table?: ReferenceTable): Trait[] => (table?.items ?? []).map(({ id, fields, retired }) => (
    { id, name: fields[table?.title_field ?? ""]?.trim() || id, retired: retired ?? false }));
  return {
    color: options(colors.data),
    style: options(styles.data),
    failed: colors.error ? colors : styles.error ? styles : undefined,
  };
}

export const traitName = (traits: readonly Trait[], id: string | null) =>
  id === null || id === "" ? "Not set" : traits.find((trait) => trait.id === id)?.name ?? `Unknown value ${id}`;
