import { skipToken, useQuery } from "@tanstack/react-query";
import { useStore } from "zustand";
import { reviewEvidence, type ReviewEvidence } from "../api/generated";
import { WorkflowError } from "../api/transport";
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
      ? async ({ signal }) => {
          const value = await reviewEvidence({ path: { batch_id: report.id }, query: { version: report.version } }, signal);
          if (value.version !== report.version) throw new WorkflowError("outdated");
          return value;
        }
      : skipToken,
    // Preserve names as additional slots finish, never across corrections or imports.
    placeholderData: (previous, query) => {
      const prior = query?.queryKey[1] as Scope | undefined;
      return prior?.source === scope.source && prior.run === scope.run && previous?.version === scope.version
        ? previous : undefined;
    },
  });
}
