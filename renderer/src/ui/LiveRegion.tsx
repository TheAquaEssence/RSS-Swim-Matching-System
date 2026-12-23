import { useEffect, useRef } from "react";
import styles from "./ui.module.css";

// An open dialog makes the page inert, so its region is the one in use.
const regions: HTMLElement[] = [];
let pending: number | undefined;

/** Speak a status or count change without moving focus. */
export function announce(message: string) {
  const region = regions.at(-1);
  if (!region) return;
  window.clearTimeout(pending);
  region.textContent = "";
  // A separate change lets screen readers repeat an identical message.
  pending = window.setTimeout(() => { region.textContent = message; }, 100);
}

export function LiveRegion() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const region = ref.current;
    if (!region) return;
    regions.push(region);
    return () => { regions.splice(regions.indexOf(region), 1); };
  }, []);
  return <div ref={ref} className={styles.visuallyHidden} role="status" data-announcer="" />;
}
