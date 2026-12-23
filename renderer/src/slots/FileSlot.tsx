import { useState } from "react";
import { useStore } from "zustand";
import * as api from "../api/generated";
import { WorkflowError } from "../api/transport";
import { ChangeDialog } from "../import/ChangeDialog";
import { explain, useDraft, usePool, useRefreshSources, useSettings, useSource, useSourceState } from "../import/context";
import { plural } from "../import/issues";
import { runHistory } from "../import/source";
import { useNavigation } from "../navigation";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import type { Answers } from "../state/workflow";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page } from "../ui/Page";
import { ExistingAssignments } from "./Existing";
import { PoolCard } from "./Pool";
import { isRunning, rivals, unanswered } from "./slots";
import styles from "./slots.module.css";

type Question = { subject: string; fingerprint: string; existing: api.Existing[]; again: boolean };
type Problem = {
  text: string;
  /** The reply was lost, so a result can exist. `before` is the latest run from before the request. */
  lost?: { before: string | undefined };
  /** This run finished and only its review did not open. */
  job?: string;
};

const latestRun = async () => {
  const found = await api.latestResult({});
  return found.has_result ? found.run : undefined;
};
const jobOf = ({ result_files }: api.Generation) => Object.values(result_files)[0]?.split("/")[2];

/** The one slot described by separate files. The service names its existing assignments when matching is first asked for. */
export function FileSlot() {
  const workflow = useWorkflow();
  const report = useWorkspace();
  const source = useSource();
  const state = useSourceState();
  const { goTo } = useNavigation();
  const refresh = useRefreshSources();
  const settings = useSettings(true).data;
  const pool = usePool(true);
  const { pool: confirmedFor, epoch, generating } = useStore(workflow.choices);
  const [question, setQuestion] = useState<Question>();
  const [answers, setAnswers] = useState<Answers>({});
  const [problem, setProblem] = useState<Problem>();
  const [busy, setBusy] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const ready = settings?.source_readiness.can_generate ? settings.source_readiness : undefined;
  // Any other file, profile source or history needs a new confirmation and new answers.
  const subject = settings ? JSON.stringify([settings.last_selected_files, settings.use_db_instructors, runHistory(state, settings), epoch]) : "";
  const open = question?.subject === subject ? question : undefined;
  const missing = open ? unanswered(open.existing, answers) : 0;
  const competing = open ? open.existing.filter(({ class_id }) => rivals(open.existing, answers, class_id).length).length : 0;
  const confirmed = !!subject && confirmedFor === subject;
  const result = report?.source_job ? report : undefined;
  const decided = !!result && (!!result.can_undo || result.slots.some(slot => slot.exported && slot.finalized));
  useDraft("slots", !!open && Object.keys(answers).length > 0);
  if (!settings || !ready) return null;

  async function show(job: string) {
    try {
      await workflow.reviewRun(job);
      announce("Matching finished.");
    } catch (caught) {
      setProblem({ text: `The slot was matched, but its results did not open. ${explain(caught)}`, job });
    }
  }
  async function finish(job: string) {
    setQuestion(undefined);
    setAnswers({});
    // One run used these history choices. The next run starts from saved history.
    source.resetRunHistory();
    workflow.confirmPool(undefined);
    void refresh();
    await show(job);
  }
  async function act(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem(undefined);
    try {
      await work();
    } catch (caught) {
      setProblem({ text: explain(caught) });
    } finally {
      setBusy(false);
    }
  }
  const match = () => act(async () => {
    if (!settings) return;
    const before = await latestRun();
    // The latest-result read can outlive the inputs that the operator confirmed.
    if (source.store.getState() !== state || workflow.choices.getState().pool !== subject) {
      workflow.confirmPool(undefined);
      throw new WorkflowError("outdated");
    }
    const body: api.GenerationRequest = {
      ...runHistory(state, settings),
      ...(open ? { assignment_choice: { ...answers }, assignment_fingerprint: open.fingerprint } : {}),
    };
    try {
      const reply = await workflow.generate(body, subject);
      if (reply.ok) {
        const job = jobOf(reply);
        if (!job) throw new WorkflowError("malformed");
        await finish(job);
        return;
      }
      setQuestion({ subject, fingerprint: reply.assignment_fingerprint, existing: reply.existing_assignments, again: !!open });
      setAnswers({});
      announce(`Choose Keep or Reassign for ${plural(reply.existing_assignments.length, "booking")}.`);
    } catch (caught) {
      const kind = caught instanceof WorkflowError ? caught.kind : "failed";
      if (!["failed", "malformed", "cancelled", "outdated"].includes(kind) || (caught instanceof WorkflowError && caught.detail)) throw caught;
      setProblem({
        text: kind === "cancelled" ? "Stopped waiting. The service can still finish this slot." : "The reply was lost. The service can still finish this slot.",
        lost: { before },
      });
    }
  });
  const find = (lost: NonNullable<Problem["lost"]>) => act(async () => {
    const run = await latestRun().catch((caught: unknown) => {
      setProblem({ text: explain(caught), lost });
      return null;
    });
    if (run === null) return;
    if (run && run !== lost.before) await finish(run);
    else setProblem({ text: "No new result yet. Wait a moment, or match the slot again.", lost });
  });

  const wait = generating || isRunning(report) ? "Wait for matching to finish." : busy ? "Wait for the current request." : undefined;
  const unavailable = wait ?? (!confirmed ? "Confirm the available instructors."
    : missing ? `Choose Keep or Reassign for ${plural(missing, "booking")}.`
      : competing ? `Change ${plural(competing, "booking")} kept for the same instructor.` : undefined);
  const staff = (pool.data?.selected_ids ?? []).map(id => ({ id }));

  return (
    <Page
      title="Match one slot"
      actions={
        <>
          {result && <Button unavailable={wait} onClick={() => goTo("review")}>Review results</Button>}
          <Button variant="primary" unavailable={unavailable} onClick={() => decided ? setReplacing(true) : void match()}>Match slot</Button>
        </>
      }
    >
      {problem && (
        <Notice tone={problem.lost ? "warning" : "danger"} action={
          problem.lost ? <Button unavailable={wait} onClick={() => void find(problem.lost!)}>Check for a result</Button>
            : problem.job ? <Button unavailable={wait} onClick={() => void act(() => show(problem.job!))}>Open results</Button>
              : <Button onClick={() => setProblem(undefined)}>Dismiss slot error</Button>
        }>{problem.text}</Notice>
      )}
      {result && !generating && result.slots.map(slot => slot.exported && (
        <Notice key={slot.index}>
          Last result: {slot.assigned_groups} of {plural(slot.bookings, "booking")} assigned{slot.shortage ? `, ${slot.shortage} short of staff` : ""}.
        </Notice>
      ))}
      {open?.again && <Notice tone="warning">The files or assignments changed. Answer for these bookings again.</Notice>}
      <div className={styles.columns}>
        <Card>
          <h2>Existing assignments</h2>
          {open ? (
            <ExistingAssignments title="This slot" existing={open.existing} answers={answers} locked={!!wait}
              onAnswer={(next) => setAnswers(now => ({ ...now, ...next }))} />
          ) : (
            <p>{ready.existing_assignment_count
              ? `${ready.existing_assignment_count} of ${plural(ready.group_count, "booking")} already named an instructor. Match slot lists them first and asks whether to keep each one.`
              : `None of the ${plural(ready.group_count, "booking")} has an instructor.`}</p>
          )}
        </Card>
        {pool.isError ? (
          <Notice tone="danger" action={<Button onClick={() => void pool.refetch()}>Check instructors again</Button>}>Could not check the available instructors.</Notice>
        ) : (
          <PoolCard staff={staff} scope="for this slot" confirmed={confirmed}
            unavailable={wait ?? (staff.length ? undefined : "Wait for the instructor check.")}
            onConfirm={(on) => workflow.confirmPool(on ? subject : undefined)} />
        )}
      </div>
      {replacing && (
        <ChangeDialog title="Match this slot again" confirm="Match again" changesImport={false}
          onConfirm={async () => { void match(); }} onClose={() => setReplacing(false)}>
          <p>The new result opens in place of the last one. Changes made while reviewing the last result will be lost.</p>
        </ChangeDialog>
      )}
    </Page>
  );
}
