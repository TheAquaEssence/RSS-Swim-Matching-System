import { QueryClientProvider, skipToken, useQuery } from "@tanstack/react-query";
import { createContext, useContext, type ReactNode } from "react";
import { useStore } from "zustand";
import type { Proposal, Workspace } from "../api/generated";
import { proposalKey, workspaceKey, type Workflow } from "./workflow";

const Context = createContext<Workflow | null>(null);

export function WorkflowProvider({ workflow, children }: { workflow: Workflow; children: ReactNode }) {
  return (
    <Context.Provider value={workflow}>
      <QueryClientProvider client={workflow.client}>{children}</QueryClientProvider>
    </Context.Provider>
  );
}

export function useWorkflow() {
  const workflow = useContext(Context);
  if (!workflow) throw new Error("Missing workflow provider");
  return workflow;
}

export function useWorkspace() {
  const { choices } = useWorkflow();
  const scope = useStore(choices, state => state.scope);
  return useQuery<Workspace>({ queryKey: workspaceKey(scope), queryFn: skipToken }).data;
}

export function useProposal() {
  const { choices } = useWorkflow();
  const scope = useStore(choices, state => state.scope);
  return useQuery<Proposal | null>({ queryKey: proposalKey(scope), queryFn: skipToken }).data ?? undefined;
}
