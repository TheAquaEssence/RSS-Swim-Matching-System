import type { ReviewEvidence, ReviewedSlot, Workspace } from "../api/generated";
import { plural } from "../import/issues";
import { issueTitle, records, type ReviewRecord } from "../review/reviewData";

// Groups what the service already decided. Only its preview says which slots can be finalized.

export interface WorkItem { key: string; record: ReviewRecord; title: string }
export interface SlotWork {
  slot: ReviewedSlot;
  /** What still stops this slot, in the words shown beside it. */
  blockers: readonly string[];
  unassigned: number;
}

export type WorkGroup = "resolve" | "acknowledge" | "optional";

export function finishWork(report: Workspace, evidence: ReviewEvidence | undefined) {
  const groups: Record<WorkGroup, WorkItem[]> = { resolve: [], acknowledge: [], optional: [] };
  const bySlot = Map.groupBy(records(report, evidence), ({ slot }) => slot);
  const slots = report.slots.flatMap((slot): SlotWork[] => {
    if (!slot.exported) return [];
    const list = bySlot.get(slot) ?? [];
    const unassigned = list.filter(({ booking }) => !booking.instructor).length;
    if (slot.finalized) return [{ slot, blockers: [], unassigned }];
    const count = { resolve: 0, acknowledge: 0 };
    for (const record of list) {
      const add = (group: WorkGroup, code: string, title: string) => {
        groups[group].push({ key: `${slot.index}/${record.id}/${code}`, record, title });
        if (group !== "optional") count[group] += 1;
      };
      if (record.invalid) add("resolve", "invalid", "Not eligible");
      // The warnings of an outdated slot describe results that have to be replaced first.
      if (slot.stale) continue;
      for (const issue of record.booking.issues) {
        if (issue.acknowledged || issue.level === "info") continue;
        add(issue.level === "block" ? "resolve" : issue.level === "required" ? "acknowledge" : "optional", issue.code, issueTitle(issue, record.booking));
      }
    }
    return [{ slot, unassigned, blockers: [
      slot.stale && "Outdated", count.resolve > 0 && `${count.resolve} to resolve`, count.acknowledge > 0 && `${plural(count.acknowledge, "warning")} to acknowledge`,
    ].filter((text) => !!text) as string[] }];
  });
  return { groups, slots, ready: slots.filter(({ slot, blockers }) => !slot.finalized && !blockers.length).map(({ slot }) => slot.index) };
}
