import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useStore } from "zustand";
import type { Proposal, ReviewEvidence, Workspace } from "../api/generated";
import { safeError, WorkflowError } from "../api/transport";
import { useAction, useDraft } from "../import/context";
import { useNavigation } from "../navigation";
import { ChangePreview } from "../review/ChangePreview";
import { namesFor, type Names } from "../review/compare";
import { useReviewEvidence } from "../review/evidence";
import { LostReply, useProposals } from "../review/proposals";
import { changesBlocked, instructorNames } from "../review/reviewData";
import { byDay, failed, isRunning, number, slotList, slotName, time } from "../slots/slots";
import { slotStatus } from "../slots/SlotPicker";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { announce } from "../ui/LiveRegion";
import { Card, Notice, Page } from "../ui/Page";
import styles from "./finish.module.css";
import { finishWork, type WorkGroup, type WorkItem } from "./finishData";
import { ReportOptions, useReports } from "./Reports";

const GROUPS: readonly (readonly [WorkGroup, string])[] = [["resolve", "Resolve"], ["acknowledge", "Acknowledge"], ["optional", "Optional"]];
const LIMIT = 8;

/** One kind of open work. Each line opens its booking in Review, where it can be answered. */
function Work({ title, items, names, onOpen }: { title: string; items: readonly WorkItem[]; names: Names; onOpen: (id: string) => void }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  return (
    <section aria-label={title} className={styles.group}>
      <h2>{title} <span className={styles.muted}>{items.length}</span></h2>
      <ul className={styles.work}>
        {(all ? items : items.slice(0, LIMIT)).map(({ key, record: { slot, id }, title: text }) => (
          <li key={key}>
            <button type="button" onClick={() => onOpen(id)}>
              <span>{names.booking(slot.index, id)}<span className={styles.note}>Slot {slot.index + 1}</span></span>
              <span>{text}</span>
              <Icon name="right" />
            </button>
          </li>
        ))}
      </ul>
      {!all && items.length > LIMIT && <Button variant="link" onClick={() => setAll(true)}>Show {items.length - LIMIT} more</Button>}
    </section>
  );
}

function Finish({ report }: { report: Workspace }) {
  const workflow = useWorkflow();
  const { goTo } = useNavigation();
  const { data } = useReviewEvidence();
  const { propose, discard, confirm, reread } = useProposals();
  const { busy, error, run: act, clear } = useAction();
  const outdated = useStore(workflow.choices, (state) => state.outdated);
  const delivery = useStore(workflow.choices, (state) => state.delivery?.token);
  const [tab, setTab] = useState<"finalize" | "reports">("finalize");
  /** Null follows the slots that are ready. A choice stays until the results change. */
  const [picked, setPicked] = useState<{ version: string; slots: readonly number[] } | null>(null);
  const [step, setStep] = useState<{ plan: Proposal; report: Workspace; evidence: ReviewEvidence | undefined } | null>(null);
  const [reloads, setReloads] = useState(true);
  const spoken = useRef("");
  useDraft("finalize", !!step);

  // Bookings chosen in Review open the reports with that choice.
  useEffect(() => { if (delivery) setTab("reports"); }, [delivery]);
  useEffect(() => {
    if (step || !spoken.current) return;
    announce(spoken.current);
    spoken.current = "";
  }, [step]);

  const names = useMemo(() => namesFor(report, data, instructorNames(report, data)), [report, data]);
  const { groups, slots, ready } = useMemo(() => finishWork(report, data), [report, data]);
  const open = slots.filter(({ slot }) => !slot.finalized).map(({ slot }) => slot.index);
  const chosen = (picked?.version === report.version ? picked.slots : ready).filter((index) => open.includes(index));
  const stale = slots.filter(({ slot }) => slot.stale).map(({ slot }) => slot);
  const blocked = changesBlocked(report);
  const locked = !!report.readonly;
  const waiting = busy ? "Wait for the current change." : undefined;
  const reports = useReports(report, names, tab === "reports");

  const show = (id: string) => {
    workflow.openBooking(id);
    goTo("review");
  };
  const pick = (index: number, on: boolean) =>
    setPicked({ version: report.version, slots: on ? [...chosen, index] : chosen.filter((item) => item !== index) });

  const run = useCallback((work: () => Promise<void>) => act(async () => {
    try {
      await work();
    } catch (caught) {
      setReloads(!["invalid", "busy"].includes(safeError(caught).kind));
      throw caught;
    }
  }), [act]);

  const preview = () => run(async () => {
    const scope = Object.fromEntries(slots.filter(({ slot }) => chosen.includes(slot.index)).map(({ slot }) => [String(slot.index), Object.keys(slot.results)]));
    if (!Object.keys(scope).length) throw new WorkflowError("invalid", "Select a slot.");
    setStep({ plan: await propose({ action: "finalize", scope }, report.version), report, evidence: data });
  });
  const apply = (plan: Proposal) => run(async () => {
    try {
      await confirm(plan.token);
    } catch (caught) {
      // Used up either way. A new preview is needed, unless the change may already be saved.
      setStep(null);
      if (!(caught instanceof LostReply)) setPicked({ version: report.version, slots: chosen });
      throw caught;
    }
    const done = slotList(plan.slots.map(({ index }) => index)).replace(/^s/, "S");
    spoken.current = `${done} finalized.`;
    setStep(null);
  });
  const close = () => {
    if (step) discard(step.plan);
    clear();
    setStep(null);
  };

  const failure = error && (
    <Notice key="failure" tone="danger" action={!busy && reloads && <Button onClick={() => void run(reread)}>Reload results</Button>}>{error}</Notice>
  );
  const rows = byDay(report.slots.filter(({ status }) => status !== "unsupported"));
  const work = new Map(slots.map((item) => [item.slot.index, item]));

  const action = tab === "reports" ? reports.action
    : !open.length || locked ? <Button variant="primary" onClick={() => setTab("reports")}>View reports</Button>
      : (
        <>
          {chosen.length !== ready.length && ready.length > 0 && !blocked && (
            <Button onClick={() => setPicked(null)}>Select {ready.length === 1 ? "1 ready slot" : `${ready.length} ready slots`}</Button>
          )}
          <Button variant="primary" unavailable={blocked ?? waiting ?? (chosen.length ? undefined : ready.length ? "Select a slot." : "No slot is ready. Answer the open work first.")} onClick={() => void preview()}>
            {busy ? "Checking…" : chosen.length ? `Finalize ${slotList(chosen)}…` : "Finalize slots…"}
          </Button>
        </>
      );

  return (
    <Page title="Finalize & export" actions={action}>
      <div className={styles.tabs} role="group" aria-label="Finalize and export">
        {([["finalize", "Finalize"], ["reports", "Reports"]] as const).map(([id, label]) => (
          <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>
      {locked && (
        <Notice action={<Button onClick={() => goTo("import")}>Go to Import</Button>}>
          These are the results from the last session. They can be downloaded, not changed.
        </Notice>
      )}
      {!locked && blocked && (
        <Notice tone={isRunning(report) ? "neutral" : "warning"} action={!isRunning(report) && <Button onClick={() => goTo("review")}>Go to Review</Button>}>{blocked}</Notice>
      )}
      {outdated && !locked && (
        <Notice tone="warning" action={<Button onClick={() => goTo("import")}>Go to Import</Button>}>
          Saved data changed after these files were checked. These results use the earlier data.
        </Notice>
      )}
      {!step && failure}
      {tab === "reports" ? <ReportOptions {...reports} onOpen={show} /> : (
        <>
          {stale.length > 0 && (
            <Notice tone="warning" action={<Button onClick={() => show(Object.keys(stale[0]!.results)[0]!)}>Open slot {stale[0]!.index + 1} in Review</Button>}>
              {slotList(stale.map(({ index }) => index)).replace(/^s/, "S")} {stale.length > 1 ? "are" : "is"} outdated. Match again before finalizing.
            </Notice>
          )}
          <div className={styles.columns}>
            <Card>
              {rows.map(({ key, days, dates, term, slots: items }) => (
                <section key={key} className={styles.day} aria-label={`${days}, ${dates || term}`}>
                  <h2>{days || "Unknown day"} <span className={styles.note}>{dates || term}</span></h2>
                  <ul className={styles.slots}>
                    {items.map((slot) => {
                      const item = work.get(slot.index);
                      const free = !!item && !item.slot.finalized && !locked;
                      const id = `finalize-${slot.index}`;
                      return (
                        <li key={slot.index}>
                          <label data-off={free ? undefined : ""}>
                            <span>{free && (
                              <input type="checkbox" aria-label={slotName(slot)} aria-describedby={id} checked={chosen.includes(slot.index)}
                                disabled={!!blocked || busy} onChange={(event) => pick(slot.index, event.target.checked)} />
                            )}</span>
                            <strong>{number(slot)}</strong>
                            <span>{time(slot)}</span>
                            <span id={id}>
                              {!item ? <span className={failed(slot) ? styles.danger : styles.muted}>{slotStatus(slot)}</span>
                                : item.slot.finalized ? <><Icon name="lock" /> Finalized</>
                                  : item.blockers.length ? <span className={styles.warning}>{item.blockers.join(", ")}</span> : "Ready"}
                              {!!item?.unassigned && <span className={styles.note}>{item.unassigned} unassigned</span>}
                            </span>
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ))}
            </Card>
            <Card>
              {GROUPS.map(([group, title]) => <Work key={group} title={title} items={groups[group]} names={names} onOpen={show} />)}
              {!groups.resolve.length && !groups.acknowledge.length && !groups.optional.length && <p>{stale.length ? "Match the outdated slots again to see their warnings." : "Nothing is left to check."}</p>}
            </Card>
          </div>
        </>
      )}
      {step && (
        <ChangePreview plan={step.plan} report={step.report} evidence={step.evidence} names={names} busy={busy} problem={failure}
          onCancel={close} onApply={() => void apply(step.plan)} />
      )}
    </Page>
  );
}

/** The last step. Finalizing and downloading are separate, and neither one happens without its own button. */
export function FinalizeStep() {
  const report = useWorkspace();
  return report ? <Finish key={report.id} report={report} /> : null;
}

/** Beside the heading in Review. */
export function ToFinalize() {
  const { goTo } = useNavigation();
  return <Button variant="primary" onClick={() => goTo("finalize")}>Finalize & export</Button>;
}
