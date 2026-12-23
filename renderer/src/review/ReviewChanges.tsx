import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Action, Issue, Proposal, ReviewEvidence, Workspace } from "../api/generated";
import { safeError, WorkflowError } from "../api/transport";
import { useAction, useDraft } from "../import/context";
import { slotList } from "../slots/slots";
import type { Workflow } from "../state/workflow";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Notice } from "../ui/Page";
import type { ReviewContext } from "./BookingDetails";
import { AgainForm, BulkForm, scopeOf, type BulkDraft } from "./BulkForm";
import { ChangePreview } from "./ChangePreview";
import styles from "./changes.module.css";
import { exclusionText, namesFor } from "./compare";
import { correction, CorrectionForm, newCorrection, type CorrectionDraft } from "./CorrectionForm";
import { useReviewEvidence } from "./evidence";
import { InstructorForm } from "./InstructorForm";
import { changesBlocked, instructorNames, issueTitle, swimmerName, type ReviewRecord } from "./reviewData";
import { ReviewStep, type ReviewStepProps } from "./ReviewStep";

type Edit = Omit<Action, "version">;
type Form =
  | { kind: "correct"; context: ReviewContext; swimmer: string; draft: CorrectionDraft; initial: CorrectionDraft }
  | { kind: "instructor"; context: ReviewContext; choice: string }
  | { kind: "bulk"; records: readonly ReviewRecord[]; draft: BulkDraft; clear: () => void }
  | { kind: "again"; chosen: readonly number[] };
type Step = Form | { kind: "preview"; plan: Proposal; report: Workspace; evidence: ReviewEvidence | undefined; form?: Form | undefined };

const DONE: Readonly<Record<string, string>> = {
  correct: "Correction applied.", manual: "Instructor changed.", regenerate: "New results applied.", unlock: "Unlocked.",
  lock: "Locked.", accept: "Confirmed.", acknowledge: "Acknowledged.", undo: "Last change undone.",
};

/** The service's own copy, without sending any change again. */
const reread = async (workflow: Workflow) => {
  const job = workflow.snapshot()?.source_job;
  await (job ? workflow.reviewRun(job) : workflow.refresh());
};

/** The change may be saved, but its reply never arrived. */
class LostReply extends WorkflowError {}

const refused = (error: WorkflowError) => ["invalid", "outdated", "blocked", "busy"].includes(error.kind);

/** Never send a change twice. After a failure, read what the service holds and say what happened. */
async function confirm(workflow: Workflow, token: string) {
  const version = workflow.snapshot()?.version;
  try {
    await workflow.confirm(token, true);
  } catch (caught) {
    const error = safeError(caught);
    const read = error.kind !== "cancelled" && await reread(workflow).then(() => true, () => false);
    if (!read) throw error;
    if (workflow.snapshot()?.version === version) throw new WorkflowError(error.kind, `${error.detail ?? "Could not apply the change."} Nothing changed.`);
    if (refused(error)) throw new WorkflowError("outdated", "The review changed before this was applied. The list shows the current results. Check them, then try again.");
    throw new LostReply("failed", "The review changed, but the reply was lost. The list shows what is saved now. Check it before another change.");
  }
}

function edited(step: Step | null) {
  if (!step) return false;
  if (step.kind === "correct") return JSON.stringify(step.draft) !== JSON.stringify(step.initial);
  return step.kind === "preview" || (step.kind === "instructor" && !!step.choice);
}

function useReviewChanges(): { actions: NonNullable<ReviewStepProps["actions"]>; dialog: ReactNode } {
  const workflow = useWorkflow();
  const report = useWorkspace();
  const { data } = useReviewEvidence();
  const { busy, error, run: act, clear: clearError } = useAction();
  const [reloads, setReloads] = useState(true);
  const [step, setStep] = useState<Step | null>(null);
  const settling = useRef<Promise<unknown>>(undefined);
  const spoken = useRef("");
  useDraft("review", edited(step));

  /** Reloading helps after a conflict or a failure, not after a wrong value. */
  const run = useCallback((work: () => Promise<void>) => act(async () => {
    try {
      await work();
    } catch (caught) {
      setReloads(!["invalid", "busy"].includes(safeError(caught).kind));
      throw caught;
    }
  }), [act]);

  const instructor = useMemo(() => (report ? instructorNames(report, data) : (id: string) => id), [report, data]);
  const names = useMemo(() => report && namesFor(report, data, instructor), [report, data, instructor]);

  // Another import or run has other bookings. Its predecessor's forms cannot apply to it.
  const id = report?.id;
  useEffect(() => { setStep(null); }, [id]);

  // Speak after the dialog has closed, from the page's own region.
  useEffect(() => {
    if (step || !spoken.current) return;
    announce(spoken.current);
    spoken.current = "";
  }, [step]);

  const propose = useCallback(async (edit: Edit, version: string) => {
    await settling.current;
    const now = workflow.snapshot();
    const reason = now && changesBlocked(now);
    if (reason) throw new WorkflowError("blocked", reason);
    return workflow.propose({ ...edit, version });
  }, [workflow]);

  /** Drop a preview without applying it. A failure here leaves nothing to apply either. */
  const discard = useCallback((plan: Proposal) => {
    if (workflow.proposal()?.token === plan.token) settling.current = workflow.confirm(plan.token, false).catch(() => undefined);
  }, [workflow]);

  if (!report || !names) return { actions: {}, dialog: null };

  const open = (next: Form) => {
    clearError();
    setStep(next);
  };
  const preview = (edit: Edit, form?: Form) => run(async () => {
    const plan = await propose(edit, report.version);
    setStep({ kind: "preview", plan, report, evidence: data, form });
  });

  /** One lock or acknowledgement changes nothing else, and can be undone. Anything more is refused here. */
  const direct = (edit: Edit) => {
    clearError();
    void run(async () => {
      const plan = await propose(edit, report.version);
      if (plan.eligible !== 1 || plan.excluded.length) {
        discard(plan);
        throw new WorkflowError("blocked", `${exclusionText(plan.excluded[0]?.reason ?? "This booking cannot change")}.`);
      }
      await confirm(workflow, plan.token);
      announce(DONE[edit.action] ?? "Applied.");
      // The used control is gone. Stay with the open booking.
      window.setTimeout(() => {
        if (document.activeElement === document.body) document.querySelector<HTMLElement>("main section:not([hidden]) aside h2")?.focus({ preventScroll: true });
      });
    });
  };

  const reload = (
    <Button onClick={() => void run(async () => {
      await reread(workflow);
      setStep((now) => (now?.kind === "preview" ? now.form ?? null : now));
    })}>Reload results</Button>
  );
  const failure = error && <Notice key="change" tone="danger" action={!busy && reloads && reload}>{error}</Notice>;
  const waiting = busy ? "Wait for the current change." : undefined;
  const again = (chosen: readonly number[]) => open({ kind: "again", chosen });
  const locked = !!report.readonly;

  const actions: NonNullable<ReviewStepProps["actions"]> = {
    busy: waiting,
    notice: !step && failure,
    ...(locked ? {} : {
      page: (scope: string) => {
        const unavailable = changesBlocked(report) ?? waiting;
        const slots = report.slots.filter((slot) => slot.exported && !slot.finalized);
        const inView = slots.filter(({ index }) => scope === "all" || String(index) === scope);
        const old = inView.filter((slot) => slot.exported && slot.stale);
        return (
          <>
            {report.can_undo && <Button unavailable={unavailable} onClick={() => { clearError(); void preview({ action: "undo", scope: {} }); }}>Undo last change…</Button>}
            {slots.length > 0 && (
              <Button unavailable={unavailable} onClick={() => again((old.length ? old : scope === "all" ? [] : inView).map(({ index }) => index))}>Match again…</Button>
            )}
          </>
        );
      },
      stale: (slots, unavailable) => {
        const chosen = slots.filter(({ finalized }) => !finalized).map(({ index }) => index);
        return chosen.length > 0 && <Button unavailable={unavailable} onClick={() => again(chosen)}>Match {slotList(chosen)} again…</Button>;
      },
      bulk: (records, clear) => open({ kind: "bulk", records, clear, draft: { action: "lock", issue: "all" } }),
      booking: (context) => {
        const { record, unavailable } = context;
        const { slot, booking, id, held } = record;
        if (slot.finalized || held) return null;
        const outdated = slot.stale ? "Match this slot again first." : undefined;
        const scope = { [slot.index]: [id] };
        return (
          <div className={styles.actions}>
            <Button
              unavailable={unavailable ?? outdated ?? (booking.lock ? "Unlock this booking first."
                : booking.eligible === 0 ? "Nobody available is qualified. Correct the details, or import again with a qualified instructor." : undefined)}
              onClick={() => open({ kind: "instructor", context, choice: "" })}
            >
              {booking.instructor ? "Change instructor…" : "Choose instructor…"}
            </Button>
            {booking.instructor && (
              <Button
                unavailable={unavailable ?? outdated}
                onClick={() => (booking.lock ? (clearError(), void preview({ action: "unlock", scope })) : direct({ action: "lock", scope }))}
              >
                {booking.lock ? "Unlock…" : "Lock"}
              </Button>
            )}
          </div>
        );
      },
      issue: ({ record, unavailable }, issue: Issue) => {
        if (record.slot.finalized || issue.acknowledged || (issue.level !== "required" && issue.level !== "suggested")) return null;
        const swimmer = record.members.find((id) => issue.code.split("/")[1] === id);
        const title = issueTitle(issue, record.booking);
        return (
          <Button
            aria-label={`Acknowledge ${title}${swimmer && record.members.length > 1 ? ` for ${swimmerName(record, swimmer)}` : ""}`}
            unavailable={unavailable ?? (record.slot.stale ? "Match this slot again first." : undefined)}
            onClick={() => direct({ action: "acknowledge", scope: { [record.slot.index]: [record.id] }, issue: issue.code })}
          >
            Acknowledge
          </Button>
        );
      },
      swimmer: (context, swimmer) => {
        const { record, unavailable } = context;
        // Held members are not verified. Their source has to be corrected.
        if (record.slot.finalized || !record.slot.membership[record.id]?.includes(swimmer)) return null;
        return (
          <div className={styles.actions}>
            <Button
              aria-label={`Correct details for ${swimmerName(record, swimmer)}`}
              unavailable={unavailable}
              onClick={() => {
                const draft = newCorrection(context, swimmer);
                open({ kind: "correct", context, swimmer, draft, initial: draft });
              }}
            >
              Correct details…
            </Button>
          </div>
        );
      },
    } satisfies ReviewStepProps["actions"]),
  };

  const close = () => {
    clearError();
    setStep(null);
  };
  const form = { busy, failure, onClose: close };

  function dialog() {
    if (!step || !report || !names) return null;
    switch (step.kind) {
      case "correct": {
        const context = { ...step.context, report };
        return <CorrectionForm key="correct" {...form} context={context} swimmer={step.swimmer} draft={step.draft}
          onDraft={(draft) => setStep({ ...step, draft })} onPreview={() => void preview(correction(context, step.swimmer, step.draft), step)} />;
      }
      case "instructor": {
        const { slot, id } = step.context.record;
        return <InstructorForm key="instructor" {...form} context={{ ...step.context, report }} names={names} choice={step.choice}
          onChoice={(choice) => setStep({ ...step, choice })}
          onPreview={() => void preview({ action: "manual", scope: { [slot.index]: [id] }, instructor: step.choice }, step)} />;
      }
      case "bulk":
        return <BulkForm key="bulk" {...form} records={step.records} draft={step.draft} onDraft={(draft) => setStep({ ...step, draft })}
          onPreview={() => void preview({
            action: step.draft.action, scope: scopeOf(step.records), ...(step.draft.action === "acknowledge" ? { issue: step.draft.issue } : {}),
          }, step)} />;
      case "again":
        return <AgainForm key="again" {...form} report={report} names={names} chosen={step.chosen} onChosen={(chosen) => setStep({ ...step, chosen })}
          onPreview={() => void preview({
            action: "regenerate",
            scope: Object.fromEntries(report.slots.flatMap((slot) => (slot.exported && !slot.finalized && step.chosen.includes(slot.index)
              ? [[String(slot.index), Object.keys(slot.results)]] : []))),
          }, step)} />;
      case "preview": {
        const { plan, form: back } = step;
        return (
          <ChangePreview
            key={plan.token} plan={plan} report={step.report} evidence={step.evidence} names={names} busy={busy} problem={failure}
            onCancel={() => { discard(plan); close(); }}
            onBack={back && (() => { discard(plan); clearError(); setStep(back); })}
            onApply={() => void run(async () => {
              try {
                await confirm(workflow, plan.token);
              } catch (caught) {
                // This preview is used up. The entered values stay, unless the change may already be saved.
                setStep(caught instanceof LostReply ? null : back ?? null);
                throw caught;
              }
              if (back?.kind === "bulk") back.clear();
              spoken.current = DONE[plan.action] ?? "Applied.";
              setStep(null);
            })}
          />
        );
      }
    }
  }
  return { actions, dialog: dialog() };
}

/** Review with corrections, locks, acknowledgement, undo and matching again. `actions` adds to these. */
export function EditableReviewStep({ actions: extra }: ReviewStepProps) {
  const { actions, dialog } = useReviewChanges();
  return (
    <>
      <ReviewStep actions={{
        ...actions, ...extra,
        page: (scope) => <>{actions.page?.(scope)}{extra?.page?.(scope)}</>,
      }} />
      {dialog}
    </>
  );
}
