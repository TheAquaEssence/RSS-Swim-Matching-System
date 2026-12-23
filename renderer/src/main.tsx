import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { createWorkflow } from "./state/workflow";
import { WorkflowProvider } from "./state/WorkflowProvider";

const root = document.getElementById("root");
if (!root) throw new Error("Missing renderer root");

const workflow = createWorkflow();
createRoot(root).render(
  <StrictMode>
    <WorkflowProvider workflow={workflow}>
      <App />
    </WorkflowProvider>
  </StrictMode>,
);
