import type { RecordedMatch, RecordedSummary } from "../api/generated";

const ORIGINS = { "pre-assigned": "Kept assignment", continuity: "Continuity", compatibility: "Compatibility" };

/** Older results can lack names, scores and labels. Show what was recorded and never fill the gaps. */
export const score = (value: number | null | undefined) => (value == null ? "Not assessed" : `${value.toFixed(1)}%`);
export const origin = (type: string | undefined) => ORIGINS[type as keyof typeof ORIGINS] ?? (type || "Not recorded");

export function members(match: RecordedMatch) {
  const people = match.swimmer_1_id !== undefined
    ? [[match.swimmer_1_id, match.swimmer_1_name], [match.swimmer_2_id, match.swimmer_2_name]]
    : [[match.swimmer_id, match.swimmer_name]];
  return people.filter(([id]) => id !== undefined).map(([id, name]) => ({ id: String(id), name: String(name || id) }));
}

export const names = (match: RecordedMatch) => members(match).map(({ name }) => name).join(" and ") || "Unknown swimmer";
export const slot = (match: RecordedMatch) => [match.day_of_week, match.start_time].filter(Boolean).join(" ");

/** The same rule as the original explanation page. */
export const needsReview = (match: RecordedMatch) => (!!match.review_label && match.review_label !== "Good match")
  || !!match.continuity_dispute || !!match.flags?.length || !["", "none"].includes((match.review_severity ?? "").trim().toLowerCase());

export function facts(summary: RecordedSummary) {
  const values: [string, number | undefined][] = [
    ["Assigned bookings", summary.assigned_bookings], ["Unassigned bookings", summary.unassigned_bookings],
    ["Assigned swimmers", summary.assigned_swimmers], ["Unassigned swimmers", summary.unassigned_swimmers],
  ];
  return [
    ...values.filter(([, value]) => value !== undefined).map(([label, value]) => ({ label, value: String(value) })),
    ...(summary.average_compatibility == null ? []
      : [{ label: "Average compatibility", value: score(summary.average_compatibility) }]),
  ];
}
