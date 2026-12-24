// Pure display rules for the instructor editor, ported from instructor_editor.js.
import type { CapabilityField, Instructor, NewImportRow, QualificationField, ReferenceOption } from "../api/instructors";
import type { ClassicShell } from "../shell/classic";

export type SortKey = "name" | "status";

export interface ListView {
  query: string;
  incompleteOnly: boolean;
  sortKey: SortKey | null;
  sortDir: 1 | -1;
}

export const QUALIFICATIONS: ReadonlyArray<{ field: QualificationField; label: string }> = [
  { field: "can_teach_babies", label: "Babies" },
  { field: "can_teach_adults", label: "Adults" },
  { field: "can_teach_adapted", label: "Adapted" },
];

export const CAPABILITIES: ReadonlyArray<{ field: CapabilityField; label: string; cls: string }> = [
  { field: "can_teach_babies", label: "Babies", cls: "cap-babies" },
  { field: "can_teach_adults", label: "Adults", cls: "cap-adults" },
  { field: "can_teach_adapted", label: "Adapted", cls: "cap-adapted" },
  { field: "is_team_captain", label: "Captain", cls: "cap-captain" },
];

export const IMPORT_FIELD_LABELS: Readonly<Record<string, string>> = {
  first_name: "First name",
  last_name: "Last name",
  primary_color_id: "Primary color",
  secondary_color_id: "Secondary color",
  primary_style_id: "Primary style",
  secondary_style_id: "Secondary style",
  is_team_captain: "Team captain",
  can_teach_babies: "Can teach babies",
  can_teach_adults: "Can teach adults",
  can_teach_adapted: "Can teach adapted",
};

export const fullName = (inst: Pick<Instructor, "first_name" | "last_name">) => `${inst.first_name} ${inst.last_name}`;
export const rowLabel = (inst: Instructor) => `${fullName(inst)} (${inst.instructor_id})`;

export function profileStatus(profileSource: number): { label: string; cls: string } {
  if (profileSource === 0) return { label: "Complete", cls: "instructor-status-complete" };
  if (profileSource === 1) return { label: "Incomplete", cls: "instructor-status-unconfirmed" };
  return { label: "Partial", cls: "instructor-status-partial" };
}

export const isQualificationUnset = (inst: Pick<Instructor, QualificationField>, field: CapabilityField) =>
  field !== "is_team_captain" && inst[field] === null;

/** What staff still need to fill in, or "" for a complete profile. */
export function describeGaps(inst: Instructor, colors: ReferenceOption[], styles: ReferenceOption[], shell: ClassicShell): string {
  if (!inst.needs_update) return "";
  const names = (["first_name", "last_name"] as const).filter((field) => !String(inst[field] || "").trim());
  return `Not set: ${shell.describeMissingFields([...names, ...shell.missingProfileFields(inst, colors, styles)])}`;
}

const statusRank = (inst: Instructor) => (inst.profile_source === 0 ? 0 : inst.profile_source === 1 ? 2 : 1);

export function visibleInstructors(instructors: Instructor[], view: ListView): Instructor[] {
  const q = view.query.trim().toLowerCase();
  const filtered = instructors.filter((inst) => {
    if (view.incompleteOnly && !inst.needs_update) return false;
    return !q || fullName(inst).toLowerCase().includes(q);
  });
  if (!view.sortKey) return filtered;
  const byName = (a: Instructor, b: Instructor) => fullName(a).localeCompare(fullName(b));
  return filtered.sort((a, b) => {
    let cmp = view.sortKey === "status" ? statusRank(a) - statusRank(b) : byName(a, b);
    if (cmp === 0 && view.sortKey !== "name") cmp = byName(a, b);
    return cmp * view.sortDir;
  });
}

export function summary(instructors: Instructor[], shown: number): { counts: string; noCapabilities: string } {
  const total = instructors.length;
  const complete = instructors.filter((i) => i.profile_source === 0).length;
  const pct = total ? Math.round((complete / total) * 100) : 0;
  const incomplete = instructors.filter((i) => i.needs_update).length;
  const noCaps = instructors.filter(
    (i) => i.can_teach_babies === 0 && i.can_teach_adults === 0 && i.can_teach_adapted === 0 && !i.is_team_captain,
  ).length;
  const extra = shown !== total ? ` · showing ${shown}` : "";
  return {
    counts: `${complete} of ${total} profiles complete (${pct}%) · ${incomplete} incomplete${extra}`,
    noCapabilities: noCaps ? `${noCaps} instructor${noCaps === 1 ? "" : "s"} without any capabilities` : "",
  };
}

/** Capability badges for an incoming import row. */
export function capabilityBadges(row: Pick<NewImportRow, CapabilityField>): Array<{ label: string; cls: string }> {
  const caps = CAPABILITIES.filter(({ field }) => Boolean(row[field])).map(({ label, cls }) => ({ label, cls }));
  QUALIFICATIONS.filter(({ field }) => isQualificationUnset(row, field)).forEach(({ label }) =>
    caps.push({ label: `${label} not set`, cls: "cap-unset" }),
  );
  return caps;
}

export function importValueLabel(
  field: string,
  value: string | number | null | undefined,
  colors: ReferenceOption[],
  styles: ReferenceOption[],
): string {
  if (value === null || value === undefined || value === "") return field.startsWith("can_teach") ? "Not set" : "(none)";
  if (field.startsWith("can_teach") || field === "is_team_captain") return value ? "Yes" : "No";
  if (field.endsWith("_color_id") || field.endsWith("_style_id")) {
    const options = field.includes("color") ? colors : styles;
    return options.find((o) => String(o.id) === String(value))?.name ?? String(value);
  }
  return String(value);
}

export const formatWhen = (iso: string) =>
  new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
