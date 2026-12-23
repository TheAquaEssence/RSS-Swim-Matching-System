import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { FinalizeStep, ToFinalize } from "./finish/FinalizeStep";
import { MatchingApp } from "./MatchingApp";
import { useMaintenance } from "./maintenance";
import { EditableReviewStep } from "./review/ReviewChanges";
import { createWorkflow } from "./state/workflow";
import { WorkflowProvider } from "./state/WorkflowProvider";

const root = document.getElementById("root");
if (!root) throw new Error("Missing renderer root");

function Renderer() {
  return <MatchingApp {...useMaintenance()} steps={{
    review: { view: <EditableReviewStep actions={{ page: () => <ToFinalize /> }} /> },
    finalize: { view: <FinalizeStep /> },
  }} />;
}

const workflow = createWorkflow();
createRoot(root).render(
  <StrictMode>
    <WorkflowProvider workflow={workflow}>
      <Renderer />
    </WorkflowProvider>
  </StrictMode>,
);
