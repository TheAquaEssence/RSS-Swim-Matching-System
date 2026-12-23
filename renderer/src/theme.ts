import { useEffect, useState, useSyncExternalStore } from "react";

export type Theme = "light" | "dark";

// Shared with the original app and the explanation dashboard on this origin.
const THEME_KEY = "aqua_theme";
const darkScheme = () => window.matchMedia?.("(prefers-color-scheme: dark)");

function subscribe(notify: () => void) {
  const query = darkScheme();
  query?.addEventListener("change", notify);
  return () => query?.removeEventListener("change", notify);
}

function savedTheme(): Theme | null {
  const saved = localStorage.getItem(THEME_KEY);
  return saved === "light" || saved === "dark" ? saved : null;
}

/** Follow Windows until the operator chooses a theme. */
export function useTheme(): [Theme, () => void] {
  const [chosen, setChosen] = useState(savedTheme);
  const system = useSyncExternalStore(subscribe, () => (darkScheme()?.matches ? "dark" : "light"));
  const theme = chosen ?? system;

  useEffect(() => {
    if (chosen) document.documentElement.dataset.theme = chosen;
  }, [chosen]);

  return [theme, () => {
    const next = theme === "dark" ? "light" : "dark";
    localStorage.setItem(THEME_KEY, next);
    setChosen(next);
  }];
}
