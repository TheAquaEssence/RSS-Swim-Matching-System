import type { ImportGroup, PendingSlot, ReviewedSlot, Schedule, Workspace } from "../api/generated";

export type Slot = PendingSlot | ReviewedSlot;
export type Question = "program" | "time" | "starts" | "swimmers" | "undo-swimmers";

export interface Issue {
  key: string;
  name: string;
  where: string;
  title: string;
  detail: string;
  /** Without a question there is nothing to answer in the app. */
  ask?: { kind: Question; id: string; slot: Slot; label: string };
}

export const plural = (count: number, one: string, many = one + "s") => `${count} ${count === 1 ? one : many}`;
export const slotTime = (slot: Slot) => `${slot.weekday} ${slot.start}`;
export const editable = (report: Workspace | undefined) =>
  !!report && !report.readonly && !report.source_job && ["preview", "paused", "finished"].includes(report.phase);

export function timeRange({ days, start, end }: Schedule["source"]) {
  const hours = start && end ? `${start}–${end}` : start || "no start time";
  return `${(Array.isArray(days) ? days.join(", ") : days) || "No weekday"} ${hours}`;
}

/** Bookings whose listed start needs a shared-weekday confirmation. */
export const recurringStarts = (report: Workspace) => report.slots.flatMap(slot =>
  slot.lesson || slot.status === "unsupported" || (slot.exported && slot.finalized) ? []
    : Object.entries(slot.schedules ?? {}).filter(([, entry]) => entry.confirm_uniform).map(([id, entry]) => ({ id, entry, slot })));

// These summary codes repeat what the slots already show with more detail and an answer.
const SHOWN = new Set(["lesson", "conflict", "schedule", "membership", "time_adjusted"]);

/** Everything the import still needs or assumed, by booking. Answerable questions come first. */
export function importIssues(report: Workspace, groups: readonly ImportGroup[]): Issue[] {
  const issues: Issue[] = [];
  const starts = recurringStarts(report);
  const first = starts[0];
  if (first) {
    issues.push({
      key: "starts", name: plural(starts.length, "recurring booking"), where: "", title: "Shared start not confirmed",
      detail: "The listed start must apply on every listed weekday.",
      ask: { kind: "starts", id: first.id, slot: first.slot, label: "Confirm starts…" },
    });
  }
  for (const slot of report.slots) {
    const finalized = slot.exported && slot.finalized;
    const put = (id: string, title: string, detail: string, kind?: Question, label = "") => issues.push({
      key: `${kind ?? title}/${slot.index}/${id}`, name: slot.names?.[id] || `Booking ${id}`,
      where: `Booking ${id}, ${slotTime(slot)}`, title, detail,
      ...(kind && !finalized && editable(report) ? { ask: { kind, id, slot, label } } : {}),
    });
    if (slot.lesson) {
      put(slot.lesson, "Program not confirmed", slot.messages.join(" "), "program", "Confirm program…");
      continue;
    }
    if (slot.status === "unsupported") continue;
    const schedules = Object.entries(slot.schedules ?? {});
    for (const [id, entry] of schedules) {
      if (entry.problem && !entry.confirm_uniform) put(id, "Lesson time not confirmed", entry.problem, "time", "Confirm time…");
      else if (entry.reason) {
        put(id, "Lesson time adjusted", `Recorded as ${timeRange(entry.source)}. Matching uses ${timeRange(entry.applied)}. ${entry.reason}`,
          "time", "Review time…");
      } else if (entry.confirmed_uniform) {
        put(id, "Shared start confirmed", `Matching uses ${timeRange(entry.applied)}.`, "time", "Review time…");
      }
    }
    const held = Object.entries(slot.held_rosters ?? {});
    for (const [id, { ids, reason }] of held) {
      const options = new Set([...ids, ...(slot.suggestions?.[id] ?? [])]);
      const answer = slot.suggestions?.[id] && options.size && ids.length <= 2;
      put(id, "Swimmers not confirmed", `This booking is held because of ${reason}.${answer ? "" : " Correct it at the source and import again."}`,
        answer ? "swimmers" : undefined, "Confirm swimmers…");
    }
    for (const id of slot.placed ?? []) put(id, "Swimmers confirmed by staff", "Used for this import only.", "undo-swimmers", "Undo…");
    if (slot.status === "blocked" && !held.length && !schedules.some(([, entry]) => entry.problem)) {
      for (const id of Object.keys(slot.blocked_members ?? {})) put(id, "Booking held", slot.messages.join(" "));
    }
  }
  for (const group of groups) {
    if (["recovered", "excluded", "confirmed"].includes(group.code)) continue;
    for (const item of group.items) {
      if (SHOWN.has(item.code)) continue;
      const places = item.bookings.map(([index, id]) => {
        const slot = report.slots[index];
        return `${id}${slot ? ` on ${slotTime(slot)}` : ""}`;
      });
      issues.push({
        key: `${group.code}/${item.code}/${item.title}`, name: plural(item.count, places.length ? "booking" : "record"),
        where: places.slice(0, 6).join(", ") + (places.length > 6 ? ` and ${places.length - 6} more` : ""),
        title: item.title, detail: [item.assumption, item.action].filter(Boolean).join(" "),
      });
    }
  }
  return issues.sort((a, b) => Number(!!b.ask) - Number(!!a.ask));
}

/** Staff answers that a new import would lose. */
export function hasWork(report: Workspace | undefined, groups: readonly ImportGroup[]) {
  if (!report || report.readonly) return false;
  return !!report.history_edits?.length || groups.some(({ code }) => code === "confirmed") ||
    !!report.staff_review?.some(({ conflicts }) => conflicts.some(({ choice }) => choice)) ||
    report.slots.some(slot => slot.exported || !!slot.placed?.length || !!Object.keys(slot.corrections ?? {}).length ||
      !!Object.keys(slot.choices ?? {}).length || Object.values(slot.schedules ?? {}).some(entry => entry.confirmed_uniform));
}
