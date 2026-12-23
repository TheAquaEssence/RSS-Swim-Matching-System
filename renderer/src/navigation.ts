import { createContext, useCallback, useContext, useEffect, useState } from "react";

export const STEPS = [
  { id: "import", label: "Import" },
  { id: "slots", label: "Select slots" },
  { id: "review", label: "Review" },
  { id: "finalize", label: "Finalize & export" },
] as const;

export type StepId = (typeof STEPS)[number]["id"];

/** The complete set of filter values allowed in the address. The first is the default. */
export const FILTER_VALUES = {
  show: ["all", "attention", "unassigned"],
  type: ["any", "private", "semi-private", "unknown"],
  lock: ["any", "locked", "unlocked", "kept", "manual", "staff", "confirmed"],
} as const;

type FilterName = keyof typeof FILTER_VALUES;
export type Filters = { [Name in FilterName]: (typeof FILTER_VALUES)[Name][number] };

const FILTER_NAMES = Object.keys(FILTER_VALUES) as FilterName[];
export const DEFAULT_FILTERS: Filters = { show: "all", type: "any", lock: "any" };

export interface Route {
  /** A step or maintenance view id. */
  view: string;
  filters: Filters;
}

/** Read only known views and filter values. Anything else is dropped. */
export function parseRoute(hash: string, views: readonly string[], previous = DEFAULT_FILTERS): Route {
  const [name = "", query = ""] = hash.replace(/^#/, "").split("?");
  const view = views.includes(name) ? name : "import";
  if (view !== "review") return { view, filters: previous };
  const params = new URLSearchParams(query);
  const entries = FILTER_NAMES.map((filter) => {
    const value = params.get(filter);
    const known = (FILTER_VALUES[filter] as readonly string[]).includes(value ?? "");
    return [filter, known ? value : DEFAULT_FILTERS[filter]];
  });
  return { view, filters: Object.fromEntries(entries) as Filters };
}

/** Never add names, IDs, search text or record values here. */
export function formatRoute({ view, filters }: Route): string {
  if (view === "import") return "";
  if (view !== "review") return `#${view}`;
  const params = new URLSearchParams();
  for (const name of FILTER_NAMES) {
    if (filters[name] !== DEFAULT_FILTERS[name]) params.set(name, filters[name]);
  }
  return params.size ? `#review?${params}` : "#review";
}

export interface Navigation extends Route {
  goTo: (view: string) => void;
  setFilters: (change: Partial<Filters>) => void;
}

export const NavigationContext = createContext<Navigation | null>(null);

/** For step and maintenance views rendered inside App. */
export function useNavigation(): Navigation {
  const navigation = useContext(NavigationContext);
  if (!navigation) throw new Error("useNavigation needs App");
  return navigation;
}

export function useRoute(views: readonly string[]): Navigation {
  const known = views.join(" ");
  const [route, setRoute] = useState(() => parseRoute(location.hash, views));

  useEffect(() => {
    const follow = () => setRoute(({ filters }) => parseRoute(location.hash, known.split(" "), filters));
    window.addEventListener("popstate", follow);
    return () => window.removeEventListener("popstate", follow);
  }, [known]);

  useEffect(() => {
    const address = location.pathname + formatRoute(route);
    if (location.pathname + location.search + location.hash !== address) {
      history.replaceState(history.state, "", address);
    }
  }, [route]);

  const goTo = useCallback((view: string) => {
    if (view === route.view || !known.split(" ").includes(view)) return;
    const next = { ...route, view };
    history.pushState(history.state, "", location.pathname + formatRoute(next));
    setRoute(next);
  }, [route, known]);

  const setFilters = useCallback((change: Partial<Filters>) => {
    setRoute((now) => ({ ...now, filters: { ...now.filters, ...change } }));
  }, []);

  return { ...route, goTo, setFilters };
}
