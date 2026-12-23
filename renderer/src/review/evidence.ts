import { skipToken, useQuery } from "@tanstack/react-query";
import { useStore } from "zustand";
import { reviewEvidence, type ReviewEvidence } from "../api/generated";
import { WorkflowError } from "../api/transport";
import { evidenceKey, type Scope } from "../state/workflow";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";

/** Names, needs and teaching history for the slots with results. Read again when a slot or version is added. */
export function useReviewEvidence() {
  const { choices } = useWorkflow();
  const scope = useStore(choices, state => state.scope);
  const report = useWorkspace();
  return useQuery<ReviewEvidence>({
    queryKey: evidenceKey(scope, report),
    queryFn: report?.slots.some(({ exported }) => exported)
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
