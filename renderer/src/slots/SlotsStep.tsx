import { useState } from "react";
import { useStore } from "zustand";
import { WorkflowError } from "../api/transport";
import { hasResults } from "../import/ChangeDialog";
import { explain, useDraft, useSource, useSourceState } from "../import/context";
import { plural, type Slot } from "../import/issues";
import { useNavigation } from "../navigation";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import type { Answers } from "../state/workflow";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page } from "../ui/Page";
import { ExistingAssignments } from "./Existing";
import { FileSlot } from "./FileSlot";
import { PoolCard } from "./Pool";
import { HeldSlots, SlotList } from "./SlotList";
import { answersFor, failed, independent, isRunning, retryable, rivals, runnable, selectionOf, slotList, slotName, staffName, unanswered } from "./slots";
import styles from "./slots.module.css";

function SlotAnswers({ slot, staff, given, locked, onAnswer }: {
  slot: Slot; staff: (id: string) => string; given: Answers | undefined; locked: boolean; onAnswer: (answers: Answers) => void;
}) {
  const existing = slot.existing ?? [];
  const checked = slot.choices ?? {};
  const own = (id: string) => existing.find(({ class_id }) => class_id === id)?.instructors.map(([iid]) => iid) ?? [];
  return (
    <ExistingAssignments
      title={slotName(slot)} existing={existing} staff={staff} answers={answersFor(slot, given)} locked={locked} onAnswer={onAnswer} names={slot.names ?? {}}
      // Two bookings that competed at the last check are compared again as the answers change.
      conflicts={Object.fromEntries(Object.entries(slot.conflicts ?? {}).filter(([id]) => !rivals(existing, checked, id).length))}
      linked={Object.fromEntries(Object.entries(slot.linked_instructors ?? {}).filter(([id, ids]) => ids.some(iid => !own(id).includes(iid))))}
      pairs={Object.entries(slot.membership ?? {}).filter(([, ids]) => ids.length === 2).map(([id]) => id)}
    />
  );
}

/** Slots of a checked bundle: select, answer, check, confirm the instructors, then match. */
function BundleSlots() {
  const workflow = useWorkflow();
  const report = useWorkspace();
  const source = useSource();
  const { goTo } = useNavigation();
  const { selected, answers, reviewed, pool, outdated } = useStore(workflow.choices);
  const [busy, setBusy] = useState<"" | "check" | "run" | "release">("");
  const [error, setError] = useState<{ text: string; recheck: boolean }>();
  const running = isRunning(report);
  useDraft("slots", !running && (selected.length > 0 || Object.keys(answers).length > 0));
  if (!report) return null;

  const { slots, phase, totals } = report;
  const chosen = selected.flatMap(index => slots[index] ?? []);
  const asked = chosen.filter(({ existing }) => existing?.length);
  const missing = asked.reduce((sum, slot) => sum + unanswered(slot.existing ?? [], answersFor(slot, answers[slot.index])), 0);
  const locked = running || !!busy || !!report.readonly;
  const results = hasResults(report);
  const checked = reviewed && !!report.revision && !!totals;
  const clean = checked && !totals.blocked;
  const confirmed = clean && pool === report.revision;
  const failures = retryable(slots).filter(index => !selected.includes(index));
  const waiting = slots.filter(({ status }) => status === "ready");
  const ideal = independent(slots);
  const details = !running && chosen.length > 0;

  async function act(kind: "check" | "run" | "release", work: () => Promise<unknown>) {
    if (busy) return;
    setBusy(kind);
    setError(undefined);
    try {
      await work();
    } catch (caught) {
      const reason = caught instanceof WorkflowError ? caught.kind : "failed";
      setError({ text: explain(caught), recheck: reason === "outdated" });
      // A lost reply can follow a started run. Read what the service holds and never send the request again.
      if (reason !== "busy") await workflow.refresh().catch(() => undefined);
    } finally {
      setBusy("");
    }
  }
  const check = () => act("check", async () => {
    const next = await workflow.reviewChoices(report.version, selectionOf(slots, selected, answers));
    const { locked: kept = 0, existing = 0, blocked = 0 } = next.totals ?? {};
    announce(blocked ? `${plural(blocked, "booking")} cannot be kept.` : `Selection checked. ${kept} kept, ${existing - kept} to reassign.`);
  });
  const match = () => act("run", async () => {
    if (!pool) throw new WorkflowError("blocked");
    await workflow.run(pool);
    announce("Matching started.");
  });
  const clear = () => waiting.length ? act("release", workflow.release) : workflow.select([]);
  const review = () => act("release", async () => {
    if (phase !== "finished") await workflow.release();
    goTo("review");
  });
  const recheck = () => {
    source.recheck();
    goTo("import");
  };
  const choose = (indices: readonly number[]) => {
    setError(undefined);
    workflow.select(indices);
  };

  const wait = busy ? "Wait for the current request." : undefined;
  const primary = running || report.readonly || (!selected.length && results) ? null
    : clean ? <Button variant="primary" unavailable={wait ?? (confirmed ? undefined : "Confirm the available instructors.")} onClick={() => void match()}>
      Match {slotList(selected)}
    </Button>
      : <Button variant="primary" onClick={() => void check()} unavailable={wait ?? (!selected.length ? "Select at least one slot."
        : missing ? `Choose Keep or Reassign for ${plural(missing, "booking")}.`
          : checked ? `Change ${plural(totals.blocked, "booking")} that cannot be kept.` : undefined)}>
        {busy === "check" ? "Checking…" : "Check selection"}
      </Button>;

  return (
    <Page
      title="Select slots"
      actions={
        <>
          {!locked && (selected.length > 0 || waiting.length > 0) && <Button variant="link" onClick={() => void clear()}>Clear selection</Button>}
          {results && !running && <Button variant={primary ? "secondary" : "primary"} unavailable={wait} onClick={() => void review()}>Review results</Button>}
          {primary}
        </>
      }
    >
      {report.readonly && (
        <Notice action={<Button onClick={() => goTo("import")}>Go to Import</Button>}>
          These are the results from the last session. Choose the files again to match more slots.
        </Notice>
      )}
      {error && (
        <Notice tone="danger" action={error.recheck
          ? <Button onClick={recheck}>Check the files again</Button> : <Button onClick={() => setError(undefined)}>Dismiss slot error</Button>}>
          {error.text}
        </Notice>
      )}
      {report.error && <Notice tone="danger">Matching stopped because of a storage problem. Check local storage, then match the remaining slots.</Notice>}
      {outdated && !running && (
        <Notice tone="warning" action={<Button onClick={recheck}>Check the files again</Button>}>
          Saved data changed after these files were checked. This import still uses the earlier data.
        </Notice>
      )}
      {phase === "paused" && waiting.length > 0 && (
        <Notice>{plural(waiting.length, "slot")} not started. Finished results are kept. Check the selection to continue.</Notice>
      )}
      {!locked && failures.length > 0 && (
        <Notice tone="warning" action={<Button onClick={() => choose(failures)}>Select {plural(failures.length, "failed slot")}</Button>}>
          Matching failed for {slotList(slots.filter(failed).map(({ index }) => index))}. Other results are kept.
        </Notice>
      )}
      <div className={`${styles.columns} ${details ? "" : styles.single}`}>
        <div className={styles.stack}>
          <Card>
            <div className={styles.header}>
              <p>{selected.length ? `${plural(selected.length, "slot")} selected`
                : ideal.length || failures.length || running ? "Select the slots to match together." : "No other slot can be matched now."}</p>
              {!locked && ideal.length > 1 && <Button onClick={() => choose(ideal)}>Select {ideal.length} slots that do not overlap</Button>}
            </div>
            <SlotList report={report} selected={selected} locked={locked} onSelect={choose} />
          </Card>
          <HeldSlots slots={slots.filter(({ status }) => status === "blocked")} onImport={() => goTo("import")} />
        </div>
        {details && (
          <div className={styles.stack}>
            <Card>
              <h2>Existing assignments</h2>
              {checked && (
                <p>{totals.locked} kept, {totals.existing - totals.locked - totals.blocked} to reassign{totals.blocked ? `, ${totals.blocked} cannot be kept` : ""}.</p>
              )}
              {asked.length ? asked.map(slot => (
                <SlotAnswers key={slot.index} slot={slot} staff={(id) => staffName(report, id)} given={answers[slot.index]} locked={locked || !runnable(slot)}
                  onAnswer={(next) => workflow.answer(slot.index, next)} />
              )) : <p>No booking in this selection has an instructor.</p>}
            </Card>
            {!report.readonly && (
              <PoolCard staff={report.pool.map(id => ({ id, name: staffName(report, id) }))} scope={`for ${slotList(selected)}`} confirmed={confirmed}
                unavailable={locked || !clean ? "Check the selection first." : undefined}
                onConfirm={(on) => workflow.confirmPool(on ? report.revision : undefined)} />
            )}
          </div>
        )}
      </div>
    </Page>
  );
}

export function SlotsStep() {
  return useSourceState().mode === "files" ? <FileSlot /> : <BundleSlots />;
}
