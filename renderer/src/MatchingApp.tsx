import { useCallback, useEffect, useState, type ReactNode } from "react";
import { App, type StepView, type ToolView } from "./App";
import type { StepId } from "./navigation";
import { WorkflowError } from "./api/transport";
import { SourceContext, useSettings, useSourceState } from "./import/context";
import { ImportStep } from "./import/ImportStep";
import { createImportSource, fileBlocked, missingForBundle, unsaved, type ImportSource } from "./import/source";
import { useWorkflow, useWorkspace } from "./state/WorkflowProvider";

interface MatchingAppProps {
  /** Maintenance and prior results from their own modules. */
  tools?: readonly ToolView[];
  /** Later matching steps. A missing step explains that it is not connected. */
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
      setOpening("ready");
    } catch (error) {
      if (!(error instanceof WorkflowError && error.kind === "cancelled")) setOpening("failed");
    }
  }, [workflow]);
  useEffect(() => {
    void restore();
    return () => workflow.cancel();
  }, [restore, workflow]);

  const blocked = source.mode === "files" ? fileBlocked(source, settings)
    : source.changed ? missingForBundle(source) ?? "Check the import files first."
      : report ? undefined : "Check the import files first.";
  const slots: StepView | undefined = blocked ? { view: null, ...steps.slots, blocked } : steps.slots;

  return (
    <App
      steps={{
        ...steps,
        import: {
          view: <ImportStep opening={{ state: opening, dated: dated && !report, retry: () => void restore() }} />,
          done: !blocked,
        },
        ...(slots ? { slots } : {}),
      }}
      tools={tools}
      status={status}
      unsavedChanges={unsavedChanges || unsaved(source)}
    />
  );
}

/** Compose the matching workflow. The source can be shared with later steps and tests. */
export function MatchingApp({ source, ...props }: MatchingAppProps & { source?: ImportSource }) {
  const [own] = useState(createImportSource);
  return <SourceContext value={source ?? own}><Matching {...props} /></SourceContext>;
}
