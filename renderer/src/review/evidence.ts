import { skipToken, useQuery } from "@tanstack/react-query";
import { useStore } from "zustand";
import { reviewEvidence, type ReviewEvidence } from "../api/generated";
import { readKey, type Scope } from "../state/workflow";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";

/** Names, needs and teaching history for the slots with results. Read again when a slot or version is added. */
export function useReviewEvidence() {
  const { choices } = useWorkflow();
  const scope = useStore(choices, state => state.scope);
  const report = useWorkspace();
  // The version stays the same while slots finish, so the finished slots are part of the key.
  const finished = report?.slots.filter(({ exported }) => exported).map(({ index }) => index) ?? [];
  return useQuery<ReviewEvidence>({
    queryKey: [...readKey(scope, "evidence"), finished],
    queryFn: report && finished.length
      ? ({ signal }) => reviewEvidence({ path: { batch_id: report.id }, query: { version: report.version } }, signal) : skipToken,
    // Keep names on screen during a refresh, but never carry them into another import.
    placeholderData: (previous, query) => ((query?.queryKey[1] as Scope | undefined)?.run === scope.run ? previous : undefined),
  });
}
