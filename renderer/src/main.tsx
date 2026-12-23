import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MatchingApp } from "./MatchingApp";
import { useMaintenance } from "./maintenance";
import { ReviewStep } from "./review/ReviewStep";
import { createWorkflow } from "./state/workflow";
import { WorkflowProvider } from "./state/WorkflowProvider";

const root = document.getElementById("root");
if (!root) throw new Error("Missing renderer root");

function Renderer() {
  return <MatchingApp {...useMaintenance()} steps={{ review: { view: <ReviewStep /> } }} />;
}

const workflow = createWorkflow();
createRoot(root).render(
  <StrictMode>
    <WorkflowProvider workflow={workflow}>
      <Renderer />
    </WorkflowProvider>
  </StrictMode>,
);
