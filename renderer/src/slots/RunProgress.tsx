import { useEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import type { Workspace } from "../api/generated";
import { WorkflowError } from "../api/transport";
import { plural } from "../import/issues";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { announce } from "../ui/LiveRegion";
import { failed, isRunning, number } from "./slots";
import styles from "./slots.module.css";

const NEXT = 1000;
const RETRY = 3000;

function outcome(report: Workspace, ran: readonly number[]) {
  const slots = report.slots.filter(({ index }) => ran.includes(index));
  const waiting = slots.filter(({ status }) => status === "ready").length;
  const parts = [plural(slots.filter(({ exported }) => exported).length, "slot") + " matched"];
  if (slots.some(failed)) parts.push(`${slots.filter(failed).length} failed`);
  if (waiting) parts.push(`${waiting} not started`);
  return `Matching ${waiting ? "stopped" : "finished"}. ${parts.join(", ")}.`;
}

/** Progress on every page. The only place that asks the service for a running job's state. */
export function RunProgress({ onReload }: { onReload: () => void }) {
  const workflow = useWorkflow();
  const report = useWorkspace();
  const generating = useStore(workflow.choices, state => state.generating);
  const [lost, setLost] = useState<"" | "retry" | "replaced">("");
  const [stopping, setStopping] = useState(false);
  const running = isRunning(report);
  const id = report?.id;
  const run = useRef<{ id: string; slots: number[] }>(undefined);

  // Any reply can end the run, including the one to a stop request.
  useEffect(() => {
    const now = workflow.snapshot();
    if (!now) return;
    const ready = now.slots.filter(({ status }) => status === "ready").map(({ index }) => index);
    if (running) {
      run.current = { id: now.id, slots: ready };
      return;
    }
    const ended = run.current;
    run.current = undefined;
    if (ended?.id !== now.id) return;
    // Slots that did not start stay selected for a new check.
    workflow.select(ready);
    announce(outcome(now, ended.slots));
  }, [workflow, running, id]);

  useEffect(() => {
    if (!running) return;
    let timer: number | undefined;
    let active = true;
    async function check() {
      let wait = NEXT;
      try {
        await workflow.refresh();
        if (active) setLost("");
      } catch (error) {
        if (!active) return;
        const kind = error instanceof WorkflowError ? error.kind : "failed";
        if (kind === "outdated") return setLost("replaced");
        // A stop request or another read took this one's place.
        if (kind !== "cancelled" && kind !== "busy") {
          setLost("retry");
          wait = RETRY;
        }
      }
      if (active) timer = window.setTimeout(check, wait);
    }
    timer = window.setTimeout(check, NEXT);
    return () => {
      active = false;
      window.clearTimeout(timer);
      setLost("");
      setStopping(false);
    };
  }, [workflow, running, id]);

  if (generating) {
    return (
      <div className={styles.progress}>
        <p role="status">Matching the slot from separate files…</p>
        <progress aria-label="Matching" />
        <Button variant="link" onClick={() => workflow.cancel()}>Stop waiting</Button>
      </div>
    );
  }
  if (!running || !report) return null;
  const left = report.slots.filter(({ status }) => status === "ready").length;
  const total = Math.max(report.totals?.selected ?? left, left);
  const current = report.slots[report.active ?? -1];
  const text = report.phase === "stopping" ? `Finishing ${current ? `slot ${number(current)}` : "the current slot"}, then stopping.`
    : `Matching ${current ? `slot ${number(current)}` : "selected slots"}. ${total - left} of ${total} done.`;
  const stop = () => {
    setStopping(true);
    // A lost reply is settled by the next progress check.
    void workflow.pause().catch(() => setStopping(false));
  };
  return (
    <div className={styles.progress}>
      <p>{text}</p>
      <progress aria-label="Matching" max={total} value={total - left} />
      {report.phase === "running" && (
        <Button variant="link" unavailable={stopping ? "Stopping after this slot." : undefined} onClick={stop}>Stop after this slot</Button>
      )}
      {lost === "retry" && <p role="status" className={styles.warning}>Could not update the progress. Trying again.</p>}
      {lost === "replaced" && (
        <p role="status" className={styles.warning}>Another import is open. <Button variant="link" onClick={onReload}>Load it</Button></p>
      )}
    </div>
  );
}
