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

export type Choice = api.Decisions["default"];
/** One explicit answer for each booking with an existing instructor. */
export type Answers = Readonly<Record<string, Choice>>;

export interface Delivery { token: string; version: string; bookings: Readonly<Record<number, readonly string[]>> }

type Choices = {
  scope: Scope;
  selected: readonly number[];
  /** Which bookings a bulk action starts from. The operator sees the count before anything is proposed. */
  bulk: "selected" | "visible" | "filtered" | "slots" | "all";
  /** Bookings confirmed for a report. They belong to one version and are never widened. */
  delivery: Delivery | undefined;
  /** A booking to open in Review, asked for from another step. Never in the address. */
  target: string | undefined;
  reviewed: boolean;
  /** Keep or Reassign by slot index, until a check stores them with the import. */
  answers: Readonly<Record<number, Answers>>;
  /** What the operator confirmed the instructors for. Any other revision needs its own confirmation. */
  pool: string | undefined;
  /** Counts changes to files or saved data. An earlier confirmation or check no longer counts. */
  epoch: number;
  /** Saved data changed after this import was checked. */
  outdated: boolean;
  /** Separate files are being matched. */
  generating: boolean;
};

const unanswered = { selected: [], bulk: "selected", reviewed: false, answers: {}, pool: undefined, outdated: false,
  delivery: undefined, target: undefined } as const;

const key = (scope: Scope) => ["matching", scope] as const;
export const workspaceKey = (scope: Scope) => [...key(scope), "workspace"] as const;
export const proposalKey = (scope: Scope) => [...key(scope), "proposal"] as const;
/** Reads that belong to one reviewed version. They are discarded with it. */
export const readKey = (scope: Scope, name: "import-summary" | "history" | "evidence" | "alternatives" | "report") => [...key(scope), name] as const;
const finished = (report: api.Workspace) => report.slots.filter(({ exported }) => exported).map(({ index }) => index);
/** The version stays the same while slots finish, so the finished slots are part of the key. */
export const evidenceKey = (scope: Scope, report: api.Workspace | undefined) =>
  [...readKey(scope, "evidence"), report ? finished(report) : []] as const;

/** Names and details for a new version. Without them the review still opens, by ID. */
async function readEvidence(report: api.Workspace, signal: AbortSignal) {
  if (!finished(report).length) return undefined;
  try {
    const value = await api.reviewEvidence({ path: { batch_id: report.id }, query: { version: report.version } }, signal);
    return value.version === report.version ? value : undefined;
  } catch {
    return undefined;
  }
}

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
    scope: { source: 0 }, ...unanswered, epoch: 0, generating: false,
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
    choices.setState({ scope: { source: scope().source + 1 }, ...unanswered });
  }

  function select(indices: readonly number[]) {
    cancel();
    choices.setState({ selected: [...new Set(indices)], reviewed: false, pool: undefined });
    clearProposal();
  }

  function answer(index: number, bookings: Answers) {
    choices.setState(({ answers }) => ({
      answers: { ...answers, [index]: { ...answers[index], ...bookings } }, reviewed: false, pool: undefined,
    }));
  }

  /** Files or saved data changed. `outdated` also says that the open import was checked before that change. */
  function invalidate(outdated = false) {
    choices.setState(state => ({
      epoch: state.epoch + 1, reviewed: false, pool: undefined, outdated: state.outdated || (outdated && !!snapshot()),
    }));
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

  function publish(value: unknown, mode: "replace" | "same" | "choices" = "same", evidence?: api.ReviewEvidence) {
    const next = shared(value);
    const previous = scope();
    const replace = mode === "replace";
    if (!replace && previous.run !== next.id) throw new WorkflowError("outdated");
    if (mode === "choices" && (!next.revision || !next.totals)) throw new WorkflowError("malformed");
    const target = {
      source: previous.source + Number(replace), run: next.id, version: next.version, revision: next.revision,
    };
    client.setQueryData(workspaceKey(target), next);
    if (evidence) client.setQueryData(evidenceKey(target, next), evidence);
    if (replace || previous.version !== next.version || previous.revision !== next.revision) {
      client.removeQueries({ queryKey: key(previous) });
    } else {
      clearProposal();
    }
    choices.setState({
      scope: target, reviewed: mode === "choices",
      ...(mode === "choices" ? { answers: {}, pool: undefined } : {}),
      ...(previous.version !== next.version ? { delivery: undefined } : {}),
      ...(replace ? unanswered : {}),
    });
    return next;
  }

  function path(version?: string) {
    const report = current();
    if (version !== undefined && version !== report.version) throw new WorkflowError("outdated");
    return { batch_id: report.id };
  }

  return {
    client, choices, snapshot, proposal, select, answer, invalidate, reset, cancel,
    confirmPool: (subject: string | undefined) => choices.setState({ pool: subject }),
    setBulk: (bulk: Choices["bulk"]) => choices.setState({ bulk }),
    openBooking: (target: string | undefined) => choices.setState({ target }),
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
      request(true, signal => api.adjustImport({ path: path(body.version), body }, signal), value => {
        // An answer about the import does not load data saved since the files were checked.
        const { outdated } = choices.getState();
        const next = publish(value, "replace");
        choices.setState({ outdated });
        return next;
      }),
    reviewChoices: (version: string, slots: api.Selection["slots"], epoch = choices.getState().epoch) => request(true, async signal => {
      const { selected } = choices.getState();
      if (!selected.length || selected.length !== Object.keys(slots).length ||
          selected.some(i => !Object.hasOwn(slots, i))) throw new WorkflowError("invalid");
      const target = path(version);
      choices.setState({ reviewed: false });
      return api.reviewChoices({ path: target, body: { slots, version } }, signal);
    // A save during the check leaves its result visible, but it must be checked again.
    }, value => publish(value, epoch === choices.getState().epoch ? "choices" : "same")),
    /** Leave checked or unstarted slots unmatched. Completed results return to review. */
    release: () => request(true, signal => api.reviewChoices({ path: path(), body: { slots: {}, version: current().version } }, signal),
      value => {
        const next = publish(value);
        choices.setState({ selected: [], pool: undefined });
        return next;
      }),
    /** Match separate files. The reply is a result or a Keep question, and changes no open review. */
    generate: async (body: api.GenerationRequest, subject: string) => {
      if (!subject || choices.getState().pool !== subject) throw new WorkflowError("outdated");
      if (writing) throw new WorkflowError("busy");
      choices.setState({ generating: true });
      try {
        return await request(true, signal => api.generate({ body }, signal), value => {
          if (choices.getState().pool !== subject) throw new WorkflowError("outdated");
          return value;
        });
      } finally {
        choices.setState({ generating: false });
      }
    },
    run: (confirmedRevision: string) => request(true, async signal => {
      const { revision, totals } = current();
      if (revision !== confirmedRevision) throw new WorkflowError("outdated");
      if (!choices.getState().reviewed || !revision || choices.getState().pool !== revision || !totals || totals.blocked) throw new WorkflowError("blocked");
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
      const { version } = current();
      const next = await api.confirmReview({ path: path(), body: { token, apply } }, signal);
      // Read the details first, so an applied change never shows an unnamed list.
      return { plan, next, evidence: next.version === version ? undefined : await readEvidence(next, signal) };
    }, ({ plan, next, evidence }) => {
      const published = publish(next, "same", evidence);
      // Confirming a report selection changes no result, so the version stays the same.
      if (apply && plan.action === "export") {
        choices.setState({ delivery: { token, version: next.version, bookings: Object.fromEntries(plan.slots.map(({ index, affected }) => [index, affected])) } });
      }
      return published;
    }),
  };
}

export type Workflow = ReturnType<typeof createWorkflow>;
