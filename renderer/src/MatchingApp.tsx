import { useCallback, useEffect, useState, type ReactNode } from "react";
import { App, type StepView, type ToolView } from "./App";
import type { StepId } from "./navigation";
import { WorkflowError } from "./api/transport";
import { SourceContext, useSettings, useSourceState } from "./import/context";
import { hasResults } from "./import/ChangeDialog";
import { ImportStep } from "./import/ImportStep";
import { createImportSource, fileBlocked, missingForBundle, unsaved, type ImportSource } from "./import/source";
import { RunProgress } from "./slots/RunProgress";
import { SlotsStep } from "./slots/SlotsStep";
import { useWorkflow, useWorkspace } from "./state/WorkflowProvider";

interface MatchingAppProps {
  /** Maintenance and prior results from their own modules. */
  tools?: readonly ToolView[];
  /** Later matching steps, or a replacement for Select slots. A missing step explains that it is not connected. */
  steps?: Partial<Record<Exclude<StepId, "import">, StepView>>;
  status?: ReactNode;
  unsavedChanges?: boolean;
}

function Matching({ tools = [], steps = {}, status, unsavedChanges }: MatchingAppProps) {
  const workflow = useWorkflow();
  const report = useWorkspace();
  const source = useSourceState();
  const settings = useSettings(source.mode === "files").data;
  const [opening, setOpening] = useState<"loading" | "ready" | "failed">("loading");
  const [dated, setDated] = useState(false);

  // One explicit read at launch. Nothing here polls or refetches a reviewed import.
  const restore = useCallback(async () => {
    setOpening("loading");
    try {
      const found = await workflow.restore();
      setDated("shared" in found && !found.shared);
      // A checked or stopped selection from before a reload stays selected, but needs a new check and confirmation.
      if ("shared" in found && found.shared) {
        workflow.select(found.slots.filter(({ status: state }) => state === "ready").map(({ index }) => index));
      }
      setOpening("ready");
    } catch (error) {
      if (!(error instanceof WorkflowError && error.kind === "cancelled")) setOpening("failed");
    }
  }, [workflow]);
  useEffect(() => {
    void restore();
    return () => workflow.cancel();
  }, [restore, workflow]);
  // Results from separate files are not part of a bundle import, so bring the open bundle back.
  const foreign = source.mode === "bundle" && !!report?.source_job;
  useEffect(() => { if (foreign) void restore(); }, [foreign, restore]);

  const blocked = source.mode === "files" ? fileBlocked(source, settings)
    : source.changed ? missingForBundle(source) ?? "Check the import files first."
      : report && !foreign ? undefined : "Check the import files first.";
  // Finished results stay open for review while other files are being chosen.
  const matched = !foreign && hasResults(report) && (source.mode === "files") === !!report?.source_job;
  const slots: StepView = { view: <SlotsStep />, done: matched, ...steps.slots, ...(blocked ? { blocked } : {}) };
  const review: StepView | undefined = steps.review &&
    (matched ? steps.review : { ...steps.review, blocked: steps.review.blocked ?? "Match at least one slot first." });

  const finalize: StepView | undefined = steps.finalize && (matched
    ? { ...steps.finalize, done: !!report?.slots.every((slot) => !slot.exported || slot.finalized) }
    : { ...steps.finalize, blocked: steps.finalize.blocked ?? "Match at least one slot first." });

  return (
    <App
      steps={{
        ...steps,
        import: {
          view: <ImportStep opening={{ state: opening, dated: dated && !report, retry: () => void restore() }} />,
          done: !blocked,
        },
        slots,
        ...(review ? { review } : {}),
        ...(finalize ? { finalize } : {}),
      }}
      tools={tools}
      status={<><RunProgress onReload={() => void restore()} />{status}</>}
      unsavedChanges={unsavedChanges || unsaved(source)}
    />
  );
}

/** Compose the matching workflow. The source can be shared with later steps and tests. */
export function MatchingApp({ source, ...props }: MatchingAppProps & { source?: ImportSource }) {
  const [own] = useState(createImportSource);
  return <SourceContext value={source ?? own}><Matching {...props} /></SourceContext>;
}
