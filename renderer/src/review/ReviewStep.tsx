import { useMemo, useState } from "react";
import { useStore } from "zustand";
import type { ReviewedSlot, Workspace } from "../api/generated";
import { useAction } from "../import/context";
import { plural } from "../import/issues";
import { useNavigation } from "../navigation";
import { failed, isRunning, slotList } from "../slots/slots";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { EmptyState, Notice, Page, Summary } from "../ui/Page";
import { BookingDetails, type ReviewActions } from "./BookingDetails";
import { BookingWorkspace, type BulkIds } from "./BookingWorkspace";
import type { BulkScopes } from "./BulkForm";
import { useReviewEvidence } from "./evidence";
import { changesBlocked, coverage, instructorNames, percent, records, toBooking, toSlots, type ReviewRecord } from "./reviewData";

export interface ReviewStepProps {
  /** Changes added to the evidence. Each control must respect the reason in `unavailable`. */
  actions?: ReviewActions & {
    /** Beside the page heading. Receives "all" or the slot in view. */
    page?: (scope: string) => React.ReactNode;
    /** Beside the notice for the outdated slots in view. */
    stale?: (slots: readonly ReviewedSlot[], unavailable: string | undefined) => React.ReactNode;
    /** The selected, visible and filtered bookings, and the slot in view. Without it the list has no checkboxes. */
    bulk?: ((scopes: BulkScopes, clear: () => void, slot: string) => void) | undefined;
    /** Why nothing can change now, in addition to the state of the review. */
    busy?: string | undefined;
    /** The outcome of a change that has no dialog. */
    notice?: React.ReactNode;
  };
}

function Notices({ report, scope, actions }: { report: Workspace; scope: string; actions: NonNullable<ReviewStepProps["actions"]> }) {
  const workflow = useWorkflow();
  const { goTo } = useNavigation();
  const { busy, error, run } = useAction();
  const outdated = useStore(workflow.choices, state => state.outdated);
  const running = isRunning(report);
  const inScope = report.slots.filter(({ index }) => scope === "all" || String(index) === scope);
  const stale = inScope.flatMap(slot => (slot.exported && slot.stale ? [slot] : []));
  const failures = inScope.filter(failed);
  const waiting = report.slots.filter(({ status }) => status === "ready").length;
  const leave = () => run(async () => {
    try {
      await workflow.release();
    } catch (caught) {
      // A lost reply can follow a change. Read what the service holds and never send it again.
      await workflow.refresh().catch(() => undefined);
      throw caught;
    }
  });
  return [
    report.readonly && (
      <Notice key="readonly" action={<Button onClick={() => goTo("import")}>Go to Import</Button>}>
        These are the results from the last session. Choose the files again to change them.
      </Notice>
    ),
    report.error && (
      <Notice key="stopped" tone="danger">Matching stopped because of a storage problem. The results listed here were saved.</Notice>
    ),
    error && <Notice key="error" tone="danger">{error}</Notice>,
    running && <Notice key="running">Matching continues. Finished slots appear here as they are done.</Notice>,
    !running && !report.readonly && report.phase !== "finished" && (
      <Notice key="waiting" tone="warning" action={
        <>
          <Button onClick={() => goTo("slots")}>Go to Select slots</Button>
          <Button unavailable={busy ? "Wait for the current request." : undefined} onClick={() => void leave()}>
            {waiting ? `Leave ${plural(waiting, "slot")} unmatched` : "Close slot selection"}
          </Button>
        </>
      }>
        {waiting ? `${plural(waiting, "selected slot")} not matched yet.` : "Slot selection is still open."}
      </Notice>
    ),
    failures.length > 0 && !running && (
      <Notice key="failed" tone="warning" action={<Button onClick={() => goTo("slots")}>Go to Select slots</Button>}>
        Matching failed for {slotList(failures.map(({ index }) => index))}. Other results are kept.
      </Notice>
    ),
    outdated && !running && (
      <Notice key="outdated" tone="warning" action={<Button onClick={() => goTo("import")}>Go to Import</Button>}>
        Saved data changed after these files were checked. These results use the earlier data.
      </Notice>
    ),
    stale.length > 0 && (
      <Notice key="stale" tone="warning" action={actions.stale?.(stale, changesBlocked(report) ?? actions.busy)}>
        A correction made {slotList(stale.map(({ index }) => index))} outdated. {stale.length > 1 ? "Their" : "Its"} scores are not in the average.
      </Notice>
    ),
  ].filter(item => !!item);
}

function NoResult({ report, scope }: { report: Workspace; scope: string }) {
  const { goTo } = useNavigation();
  const slot = report.slots[Number(scope)];
  if (scope === "all" || !slot || slot.exported) return <EmptyState title="No bookings in this slot" />;
  const running = isRunning(report);
  const title = failed(slot) ? "Matching failed for this slot" : slot.status === "blocked" ? "This slot is blocked"
    : running && slot.status === "ready" ? "This slot is not finished" : "This slot is not matched";
  return (
    <EmptyState title={title} action={!running && !report.readonly && <Button onClick={() => goTo("slots")}>Go to Select slots</Button>}>
      {slot.messages.map((message) => <p key={message}>{message}</p>)}
    </EmptyState>
  );
}

function Review({ report, actions = {} }: ReviewStepProps & { report: Workspace }) {
  const workflow = useWorkflow();
  const evidence = useReviewEvidence();
  const { goTo } = useNavigation();
  const target = useStore(workflow.choices, state => state.target);
  const [slot, setSlot] = useState("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const { data } = evidence;
  const { list, bookings, slots, instructor } = useMemo(() => {
    const names = instructorNames(report, data);
    const order = toSlots(report);
    const place = new Map(order.map(({ id }, index) => [id, index]));
    const found = records(report, data).sort((a, b) => (place.get(String(a.slot.index)) ?? 0) - (place.get(String(b.slot.index)) ?? 0));
    return { list: found, bookings: found.map(record => toBooking(record, names)), slots: order, instructor: names };
  }, [report, data]);
  const scoped = list.filter(({ slot: { index } }) => slot === "all" || String(index) === slot);
  const counts = coverage(scoped);
  const running = isRunning(report);

  async function retry() {
    const { version } = report;
    // While slots are matching, progress already refreshes the results. Separate files have no other state to read.
    if (!running && !report.source_job) await workflow.refresh().catch(() => undefined);
    if (workflow.snapshot()?.version === version) await evidence.refetch();
  }

  return (
    <Page
      title="Review"
      fill
      actions={actions.page?.(slot)}
      summary={<Summary items={[
        { label: "Bookings assigned", value: `${counts.assignedBookings} of ${counts.bookings}` },
        { label: "Swimmers assigned", value: `${counts.assignedSwimmers} of ${counts.swimmers}` },
        { label: "Assessed", value: `${counts.assessed} of ${counts.scored}` },
        { label: "Compatibility", value: counts.compatibility === null ? "Insufficient information" : percent(counts.compatibility) },
      ]} />}
    >
      <BookingWorkspace
        slots={slots}
        bookings={bookings}
        slot={slot}
        onSlotChange={setSlot}
        openId={openId}
        onOpenChange={setOpenId}
        arrival={target}
        onArrive={() => workflow.openBooking(undefined)}
        arrivedFrom={{ name: "Finalize & export", go: () => goTo("finalize") }}
        selected={selected}
        onSelectedChange={setSelected}
        {...(actions.bulk ? {
          onBulkAction: (ids: BulkIds) => {
            const of = (chosen: readonly string[]) => list.filter(({ id }) => chosen.includes(id));
            actions.bulk?.({ selected: of(ids.selected), visible: of(ids.visible), filtered: of(ids.filtered) }, () => setSelected(new Set()), slot);
          },
          bulkUnavailable: changesBlocked(report) ?? actions.busy,
        } : {})}
        loading={evidence.isLoading}
        empty={<NoResult report={report} scope={slot} />}
        notices={[
          evidence.isError && !evidence.isFetching && !running && (
            <Notice key="evidence" tone="warning" action={<Button onClick={() => void retry()}>Load details again</Button>}>
              Could not load names and teaching history. Swimmers are listed by ID.
            </Notice>
          ),
          actions.notice,
          <Notices key="notices" report={report} scope={slot} actions={actions} />,
        ]}
        renderDetails={(item, follow) => {
          const record = list.find(({ id }) => id === item.id);
          return record && (
            <BookingDetails
              context={{ report, record, instructor, selected, unavailable: changesBlocked(report, record.slot) ?? actions.busy }}
              item={item} bookings={bookings} evidence={data} follow={follow} actions={actions}
            />
          );
        }}
      />
    </Page>
  );
}

/** The booking list of the current results. Another import starts with a fresh list. */
export function ReviewStep(props: ReviewStepProps) {
  const report = useWorkspace();
  return report ? <Review key={report.id} report={report} {...props} /> : null;
}
