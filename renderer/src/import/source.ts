import { createStore } from "zustand/vanilla";
import type { Edit, GenerationRequest, Settings, WeeklyUpload } from "../api/generated";

export type HistorySource = "database" | "csv" | "none";

interface SourceState {
  /** One bundle with a shared instructor pool, or separate files for one slot. */
  mode: "bundle" | "files";
  bundle?: File | undefined;
  pool?: File | undefined;
  savedProfiles: boolean;
  /** Unset means the default, which is saved history except for the bundled demo. */
  history?: HistorySource | undefined;
  historyFile?: File | undefined;
  /** Database session numbers. Null uses every saved term. */
  terms: readonly number[] | null;
  /** The chosen files or history differ from the checked import. */
  changed: boolean;
  /** Relationship changes for the next run from separate files. A checked bundle keeps its own on the server. */
  edits: readonly Edit[];
  /** Views with choices that are not applied or saved yet. */
  drafts: readonly string[];
}

const initial: SourceState = {
  mode: "bundle", bundle: undefined, pool: undefined, savedProfiles: true, history: undefined, historyFile: undefined,
  terms: null, changed: false, edits: [], drafts: [],
};

const choicesOf = ({ bundle, pool, savedProfiles, history, historyFile, terms }: SourceState) =>
  ({ bundle, pool, savedProfiles, history, historyFile, terms });

/** Import choices in memory only. File contents, paths and results are never copied here. */
export function createImportSource() {
  const store = createStore<SourceState>(() => initial);
  const { getState, setState } = store;
  let last = choicesOf(initial);
  return {
    store,
    setMode: (mode: SourceState["mode"]) => setState({ mode }),
    change: (next: Partial<Pick<SourceState, "pool" | "savedProfiles" | "history" | "historyFile" | "terms">>) =>
      setState({ ...next, changed: true }),
    /** A history file covers one run, so another bundle starts from saved history again. */
    chooseBundle: (bundle: File) => setState(({ history, changed }) => ({
      bundle, changed: true,
      ...(history === "csv" && !changed ? { history: undefined, historyFile: undefined } : {}),
    })),
    /** The open import now uses these choices. Anything chosen while they were checked still needs a check. */
    checked: (used: SourceState) => {
      last = choicesOf(used);
      const now = choicesOf(getState());
      setState({ changed: (Object.keys(last) as (keyof typeof last)[]).some(key => now[key] !== last[key]) });
    },
    /** Saved data changed, so the same files need another check. */
    recheck: () => setState({ changed: true }),
    /** Return to the choices of the open import, for example after a rejected replacement. */
    revert: () => setState({ ...last, changed: false }),
    setEdits: (edits: readonly Edit[]) => setState({ edits }),
    /** Choosing classes or a history file starts that run's history again. */
    resetRunHistory: (history?: HistorySource) => setState({ history, historyFile: undefined, terms: null, edits: [] }),
    setDraft: (name: string, open: boolean) => {
      const { drafts } = getState();
      if (drafts.includes(name) !== open) setState({ drafts: open ? [...drafts, name] : drafts.filter(item => item !== name) });
    },
  };
}

export type ImportSource = ReturnType<typeof createImportSource>;

export const unsaved = ({ changed, edits, drafts }: SourceState) => changed || edits.length > 0 || drafts.length > 0;

/** Explain what the bundle check still needs. */
export function missingForBundle({ bundle, pool, history, historyFile, terms }: SourceState) {
  if (!bundle) return "Choose a Jackrabbit bundle first.";
  if (!pool) return "Choose the available instructors first.";
  if (history === "csv" && !historyFile) return "Choose a history file, or use saved history.";
  if (history !== "csv" && history !== "none" && terms?.length === 0) return "Choose at least one term, or use no history.";
  return undefined;
}

/** Existing assignments default to Keep here. Select slots must still ask about each slot before matching. */
export function bundleUpload(state: SourceState): WeeklyUpload & { mode: "shared"; profiles: File } {
  const { bundle, pool, savedProfiles, history = "database", historyFile, terms } = state;
  if (!bundle || !pool) throw new Error(missingForBundle(state));
  return {
    mode: "shared", choice: "keep", bundle, profiles: pool, profileSource: savedProfiles ? "saved" : "file",
    history_source: history,
    ...(history === "csv" && historyFile ? { history: historyFile } : {}),
    ...(history === "database" && terms ? { selected_session_ids: JSON.stringify(terms) } : {}),
  };
}

export function fileHistory(state: SourceState, settings: Settings): HistorySource {
  if (state.history) return state.history;
  if (settings.last_selected_files.historical_pairings) return "csv";
  return settings.source_readiness.sources?.classes?.synthetic ? "none" : "database";
}

/** The history part of a single-slot generation request. Add the Keep or Reassign choice before sending. */
export function runHistory(state: SourceState, settings: Settings) {
  const history_source = fileHistory(state, settings);
  return {
    history_source, history_edits: [...state.edits],
    ...(history_source === "database" && state.terms ? { selected_session_ids: [...state.terms] } : {}),
  } satisfies GenerationRequest;
}

export function fileBlocked(state: SourceState, settings: Settings | undefined) {
  if (!settings) return "Wait for the file check.";
  const { source_readiness: found, last_selected_files: files } = settings;
  if (!found.can_generate) return found.error || "Check the selected files before matching.";
  const history = fileHistory(state, settings);
  if (history === "csv" && !files.historical_pairings) return "Choose a history file, or use saved history.";
  if (history === "database" && state.terms?.length === 0) return "Choose at least one term, or use no history.";
  return undefined;
}
