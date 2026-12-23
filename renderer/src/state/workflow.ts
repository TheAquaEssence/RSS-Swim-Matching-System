import { QueryClient } from "@tanstack/react-query";
import { createStore } from "zustand/vanilla";
import * as api from "../api/generated";
import { safeError, validated, WorkflowError } from "../api/transport";

export type Scope = {
  source: number;
  run?: string;
  version?: string;
  revision?: string | undefined;
};

type Choices = {
  scope: Scope;
  selected: readonly number[];
  bulk: "selected" | "visible" | "all";
  reviewed: boolean;
};

const key = (scope: Scope) => ["matching", scope] as const;
export const workspaceKey = (scope: Scope) => [...key(scope), "workspace"] as const;
export const proposalKey = (scope: Scope) => [...key(scope), "proposal"] as const;
/** Reads that belong to one reviewed version. They are discarded with it. */
export const readKey = (scope: Scope, name: "import-summary" | "history") => [...key(scope), name] as const;

function checkSlot(slot: api.PendingSlot | api.ReviewedSlot) {
  if (!slot.exported) return;
  const booked = new Set([
    ...Object.keys(slot.held_rosters ?? {}),
    ...Object.keys(slot.membership).filter(id => slot.membership[id]?.length),
  ]);
  if (Object.keys(slot.results).length !== booked.size ||
      [...booked].some(id => !Object.hasOwn(slot.results, id))) {
    throw new WorkflowError("malformed");
  }
}

function shared(value: unknown) {
  const workspace = validated(api.Workspace, value);
  workspace.slots.forEach((slot, i) => {
    if (slot.index !== i) throw new WorkflowError("malformed");
    checkSlot(slot);
  });
  return workspace;
}

export function createWorkflow() {
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false, retryOnMount: false, refetchOnMount: false,
        refetchOnWindowFocus: false, refetchOnReconnect: false, refetchInterval: false,
        staleTime: Infinity, gcTime: Infinity, networkMode: "always",
      },
      mutations: { retry: false, networkMode: "always", gcTime: 0 },
    },
  });
  const choices = createStore<Choices>(() => ({
    scope: { source: 0 }, selected: [], bulk: "selected", reviewed: false,
  }));
  const scope = () => choices.getState().scope;
  const snapshot = () => client.getQueryData<api.Workspace>(workspaceKey(scope()));
  const proposal = () => client.getQueryData<api.Proposal | null>(proposalKey(scope())) ?? undefined;
  function clearProposal() {
    if (proposal()) client.setQueryData(proposalKey(scope()), null);
  }
  let pending: AbortController | undefined;
  let writing = false;

  function cancel() {
    pending?.abort();
    pending = undefined;
  }

  function reset() {
    cancel();
    client.removeQueries({ queryKey: ["matching"] });
    choices.setState({ scope: { source: scope().source + 1 }, selected: [], bulk: "selected", reviewed: false });
  }

  function select(indices: readonly number[]) {
    cancel();
    choices.setState({ selected: [...new Set(indices)], reviewed: false });
    clearProposal();
  }

  function current() {
    const value = snapshot();
    if (!value) throw new WorkflowError("outdated");
    return value;
  }

  // One writer per review. A read can be superseded even if fetch ignores abort.
  // Only this synchronous publish step may change the visible cache.
  async function request<T, R>(
    write: boolean, load: (signal: AbortSignal) => Promise<T>, publish: (data: T) => R,
  ): Promise<R> {
    if (writing) throw new WorkflowError("busy");
    cancel();
    const controller = new AbortController();
    const captured = scope();
    pending = controller;
    writing = write;
    try {
      const value = await load(controller.signal);
      if (controller.signal.aborted || pending !== controller || captured !== scope()) {
        throw new WorkflowError("outdated");
      }
      return publish(value);
    } catch (error) {
      throw safeError(error, controller.signal);
    } finally {
      if (pending === controller) pending = undefined;
      if (write) writing = false;
    }
  }

  function publish(value: unknown, mode: "replace" | "same" | "choices" = "same") {
    const next = shared(value);
    const previous = scope();
    const replace = mode === "replace";
    if (!replace && previous.run !== next.id) throw new WorkflowError("outdated");
    if (mode === "choices" && (!next.revision || !next.totals)) throw new WorkflowError("malformed");
    const target = {
      source: previous.source + Number(replace), run: next.id, version: next.version, revision: next.revision,
    };
    client.setQueryData(workspaceKey(target), next);
    if (replace || previous.version !== next.version || previous.revision !== next.revision) {
      client.removeQueries({ queryKey: key(previous) });
    } else {
      clearProposal();
    }
    choices.setState({
      scope: target, reviewed: mode === "choices",
      ...(replace ? { selected: [], bulk: "selected" as const } : {}),
    });
    return next;
  }

  function path(version?: string) {
    const report = current();
    if (version !== undefined && version !== report.version) throw new WorkflowError("outdated");
    return { batch_id: report.id };
  }

  return {
    client, choices, snapshot, proposal, select, reset, cancel,
    setBulk: (bulk: Choices["bulk"]) => choices.setState({ bulk }),
    // Explicit launch/recovery only. An empty or dated workspace has its own view.
    restore: () => request(false, signal => api.weekStatus({}, signal), value => {
      if ("shared" in value && value.shared) return publish(value, "replace");
      reset();
      return value;
    }),
    refresh: () => request(false, signal => api.weekStatus({}, signal), value => publish(value)),
    preview: (body: api.WeeklyUpload & { mode: "shared"; profiles: File }) =>
      request(true, signal => api.previewWeek({ body }, signal), value => publish(value, "replace")),
    reviewRun: (job_id: string) =>
      request(true, signal => api.reviewRun({ path: { job_id } }, signal), value => {
        if (value.source_job !== job_id) throw new WorkflowError("outdated");
        return publish(value, "replace");
      }),
    adjust: (body: api.Adjustment) =>
      request(true, signal => api.adjustImport({ path: path(body.version), body }, signal), value => publish(value, "replace")),
    reviewChoices: (version: string, slots: api.Selection["slots"]) => request(true, async signal => {
      const { selected } = choices.getState();
      if (!selected.length || selected.length !== Object.keys(slots).length ||
          selected.some(i => !Object.hasOwn(slots, i))) throw new WorkflowError("invalid");
      const target = path(version);
      choices.setState({ reviewed: false });
      return api.reviewChoices({ path: target, body: { slots, version } }, signal);
    }, value => publish(value, "choices")),
    run: (confirmedRevision: string) => request(true, async signal => {
      const { revision, totals } = current();
      if (revision !== confirmedRevision) throw new WorkflowError("outdated");
      if (!choices.getState().reviewed || !revision || !totals || totals.blocked) throw new WorkflowError("blocked");
      return api.runWeek({ path: path(), body: { revision, confirmed: true } }, signal);
    }, value => publish(value)),
    pause: () => request(true, signal => api.pauseWeek({ path: path() }, signal), value => publish(value)),
    propose: (edit: api.Action) =>
      request(true, signal => {
        const target = path(edit.version);
        clearProposal();
        return api.proposeReview({ path: target, body: edit }, signal);
      }, value => {
        if (value.action !== edit.action) throw new WorkflowError("outdated");
        for (const slot of value.slots) {
          if (slot.index !== slot.proposed.index || (slot.alternative && slot.index !== slot.alternative.index)) {
            throw new WorkflowError("malformed");
          }
          checkSlot(slot.proposed);
          if (slot.alternative) checkSlot(slot.alternative);
        }
        client.setQueryData(proposalKey(scope()), value);
        return value;
      }),
    confirm: (token: string, apply: boolean) => request(true, async signal => {
      const plan = proposal();
      if (!plan || plan.token !== token) throw new WorkflowError("outdated");
      clearProposal();
      return api.confirmReview({ path: path(), body: { token, apply } }, signal);
    }, value => publish(value)),
  };
}

export type Workflow = ReturnType<typeof createWorkflow>;
