import { useCallback, useMemo, useRef } from "react";
import type { Action, Proposal } from "../api/generated";
import { safeError, WorkflowError } from "../api/transport";
import { useWorkflow } from "../state/WorkflowProvider";
import { changesBlocked } from "./reviewData";

/** The change may be saved, but its reply never arrived. */
export class LostReply extends WorkflowError {}

const refused = (error: WorkflowError) => ["invalid", "outdated", "blocked", "busy"].includes(error.kind);

/** Preview, discard and apply one change to the results. Shared by every step that changes them. */
export function useProposals() {
  const workflow = useWorkflow();
  const settling = useRef<Promise<unknown>>(undefined);

  /** Checked again when it is sent, because results can change while a dialog is open. */
  const allowed = useCallback(() => {
    const now = workflow.snapshot();
    const reason = now && changesBlocked(now);
    if (reason) throw new WorkflowError("blocked", reason);
  }, [workflow]);

  const propose = useCallback(async (edit: Omit<Action, "version">, version: string) => {
    await settling.current;
    allowed();
    return workflow.propose({ ...edit, version });
  }, [workflow, allowed]);

  /** Drop a preview without applying it. A failure here leaves nothing to apply either. */
  const discard = useCallback((plan: Proposal) => {
    if (workflow.proposal()?.token === plan.token) settling.current = workflow.confirm(plan.token, false).catch(() => undefined);
  }, [workflow]);

  /** The service's own copy, without sending any change again. */
  const reread = useCallback(async () => {
    const job = workflow.snapshot()?.source_job;
    await (job ? workflow.reviewRun(job) : workflow.refresh());
  }, [workflow]);

  /** Never send a change twice. After a failure, read what the service holds and say what happened. */
  const confirm = useCallback(async (token: string) => {
    const version = workflow.snapshot()?.version;
    try {
      allowed();
      await workflow.confirm(token, true);
    } catch (caught) {
      const error = safeError(caught);
      const read = error.kind !== "cancelled" && await reread().then(() => true, () => false);
      if (!read) throw error;
      if (workflow.snapshot()?.version === version) throw new WorkflowError(error.kind, `${error.detail ?? "Could not apply the change."} Nothing changed.`);
      if (refused(error)) throw new WorkflowError("outdated", "The review changed before this was applied. The list shows the current results. Check them, then try again.");
      throw new LostReply("failed", "The review changed, but the reply was lost. The list shows what is saved now. Check it before another change.");
    }
  }, [workflow, allowed, reread]);

  return useMemo(() => ({ propose, discard, confirm, reread }), [propose, discard, confirm, reread]);
}
