import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { App } from "../src/App";
import { useNavigation } from "../src/navigation";
import { BookingWorkspace } from "../src/review/BookingWorkspace";
import { bookingName, type BookingItem } from "../src/review/models";
import { Button } from "../src/ui/Button";
import { Dialog } from "../src/ui/Dialog";
import { Field } from "../src/ui/Field";
import { announce } from "../src/ui/LiveRegion";
import { Card, EmptyState, Notice, Page, Summary } from "../src/ui/Page";
import { Help } from "../src/ui/Tooltip";
import { bookings, slots } from "./data";

function ImportView() {
  const { goTo } = useNavigation();
  return (
    <Page title="Import files" actions={<Button variant="primary" onClick={() => goTo("slots")}>Select slots</Button>}>
      <Card><h2>Class list</h2><p>example-classes.csv</p></Card>
    </Page>
  );
}

function SlotsView() {
  return (
    <Page title="Select slots" actions={<Button variant="primary" unavailable="Select at least one slot.">Match slots</Button>}>
      <Card><Field label="Term">{(control) => <select {...control}><option>Summer 2026</option></select>}</Field></Card>
    </Page>
  );
}

type Step = "choose" | "compare";

function InstructorDialog({ step, booking, onStep, onClose }: {
  step: Step;
  booking: BookingItem;
  onStep: (step: Step | null) => void;
  onClose: () => void;
}) {
  if (step === "compare") {
    return (
      <Dialog
        key="compare"
        title="Compare change"
        onClose={onClose}
        footer={<><Button onClick={() => onStep("choose")}>Back</Button><Button variant="primary" onClick={onClose}>Change instructor</Button></>}
      >
        <p>No other booking changes.</p>
      </Dialog>
    );
  }
  return (
    <Dialog
      key="choose"
      title={`Choose instructor for ${bookingName(booking)}`}
      onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={() => onStep("compare")}>Compare change</Button></>}
    >
      <p>Qualified and free <Help about="qualified and free" text="Free instructors have no other booking in this slot." /></p>
    </Dialog>
  );
}

function BookingDetails({ booking }: { booking: BookingItem }) {
  const [step, setStep] = useState<Step | null>(null);
  return (
    <>
      <div>
        <h3>{booking.instructor?.name ?? "Unassigned"}</h3>
        <p>Compatibility <Help about="compatibility" text="Unknown personality does not count for or against an instructor." /></p>
      </div>
      <div><Button onClick={() => setStep("choose")}>Choose instructor…</Button></div>
      {step && <InstructorDialog step={step} booking={booking} onStep={setStep} onClose={() => setStep(null)} />}
      {Array.from({ length: 12 }, (_, index) => <p key={index}>Example detail {index + 1}</p>)}
    </>
  );
}

function ReviewView() {
  const { goTo } = useNavigation();
  const [slot, setSlot] = useState("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  return (
    <Page
      title="Review"
      fill
      summary={<Summary items={[
        { label: "Bookings assigned", value: "34 of 36" },
        { label: "Swimmers assigned", value: "36 of 39" },
        { label: "Assessed", value: "35 of 36" },
        { label: "Compatibility", value: "64%" },
      ]} />}
      actions={<Button variant="primary" onClick={() => goTo("finalize")}>Finalize & export</Button>}
    >
      <BookingWorkspace
        slots={slots}
        bookings={bookings}
        slot={slot}
        onSlotChange={setSlot}
        openId={openId}
        onOpenChange={setOpenId}
        selected={selected}
        onSelectedChange={setSelected}
        onBulkAction={({ selected: ids }) => announce(`${ids.length} bookings passed to the bulk action`)}
        renderDetails={(booking) => <BookingDetails booking={booking} />}
        notices={slot === "slot-c" && <Notice tone="warning" action={<Button>Regenerate slot C…</Button>}>Slot C is outdated.</Notice>}
        empty={<EmptyState title="Slot D is blocked" action={<Button onClick={() => goTo("import")}>Import a new class list</Button>}><p>Its class group could not be verified.</p></EmptyState>}
      />
    </Page>
  );
}

function LoadingView() {
  return (
    <Page title="Prior results" fill>
      <BookingWorkspace
        slots={slots}
        bookings={[]}
        slot="all"
        onSlotChange={() => {}}
        openId={null}
        onOpenChange={() => {}}
        selected={new Set()}
        onSelectedChange={() => {}}
        renderDetails={() => null}
        loading
      />
    </Page>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing renderer root");

createRoot(root).render(
  <StrictMode>
    <App
      steps={{
        import: { view: <ImportView />, done: true },
        slots: { view: <SlotsView /> },
        review: { view: <ReviewView /> },
        finalize: { view: null, blocked: "Resolve 2 unassigned bookings first." },
      }}
      tools={[{ id: "results", label: "Prior results", view: <LoadingView /> }]}
      unsavedChanges
    />
  </StrictMode>,
);
