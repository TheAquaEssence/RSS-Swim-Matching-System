import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import * as api from "../api/generated";
import { WorkflowError } from "../api/transport";
import { readKey } from "../state/workflow";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import type { ImportSource } from "./source";

export const SourceContext = createContext<ImportSource | null>(null);

export function useSource() {
  const source = useContext(SourceContext);
  if (!source) throw new Error("Missing import source");
  return source;
}

export function useSourceState() {
  return useStore(useSource().store);
}

/** Record that a view holds choices a reload or replacement would lose. */
export function useDraft(name: string, open: boolean) {
  const { setDraft } = useSource();
  useEffect(() => {
    setDraft(name, open);
    return () => setDraft(name, false);
  }, [setDraft, name, open]);
}

const settingsKey = ["import", "settings"] as const;
const sessionsKey = ["import", "sessions"] as const;
const assessmentsKey = ["import", "assessments"] as const;
const poolKey = ["import", "pool"] as const;

export const useSettings = (enabled: boolean) =>
  useQuery({ queryKey: settingsKey, queryFn: ({ signal }) => api.settings({}, signal), enabled });
export const usePool = (enabled: boolean) =>
  useQuery({ queryKey: poolKey, queryFn: ({ signal }) => api.poolReadiness({}, signal), enabled });
export const useSessions = () =>
  useQuery({ queryKey: sessionsKey, queryFn: ({ signal }) => api.sessions({}, signal) });
export const useAssessments = () =>
  useQuery({ queryKey: assessmentsKey, queryFn: ({ signal }) => api.assessments({}, signal) });

/** Refresh facts that an import or a save can change. The shown values stay until a valid reply arrives. */
export function useRefreshSources() {
  const client = useQueryClient();
  return useCallback(() => client.invalidateQueries({ queryKey: ["import"] }), [client]);
}

function useVersionRead<T>(name: Parameters<typeof readKey>[1],
  load: (args: { path: { batch_id: string } }, signal: AbortSignal) => Promise<T>) {
  const { choices } = useWorkflow();
  const scope = useStore(choices, state => state.scope);
  const run = useWorkspace()?.id;
  return useQuery({
    queryKey: readKey(scope, name),
    queryFn: run ? ({ signal }) => load({ path: { batch_id: run } }, signal) : skipToken,
  });
}
export const useImportSummary = () => useVersionRead("import-summary", api.importSummary);
export const useRunRelationships = () => useVersionRead("history", api.weekHistory);

export function explain(error: unknown) {
  return error instanceof WorkflowError ? error.detail ?? error.message : "Could not complete the request. Try again.";
}

/** One action at a time, with its own failure text. Cancelled work is not a failure. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const running = useRef(false);
  const run = useCallback(async (work: () => Promise<void>) => {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await work();
      return true;
    } catch (caught) {
      if (!(caught instanceof WorkflowError && caught.kind === "cancelled")) setError(explain(caught));
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);
  const clear = useCallback(() => setError(undefined), []);
  return { busy, error, run, clear };
}

/** The optional staff name that the original app already keeps on this computer. */
export function operator() {
  try {
    const name = localStorage.getItem("aqua_operator_name")?.trim();
    return name ? { operator: name } : {};
  } catch {
    return {};
  }
}
