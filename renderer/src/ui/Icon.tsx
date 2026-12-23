import type { ReactNode } from "react";
import styles from "./ui.module.css";

const PATHS = {
  check: <path d="m3 8.6 3.2 3.2L13 4.6" />,
  close: <path d="m4 4 8 8M12 4l-8 8" />,
  filter: <path d="M2 4h12M4.5 8h7M6.5 12h3" />,
  info: <><circle cx="8" cy="8" r="6.3" /><path d="M8 7.3v3.6M8 4.9v.1" /></>,
  left: <path d="M10 3.5 5.5 8l4.5 4.5" />,
  lock: <><rect x="3" y="7" width="10" height="7" rx="1.5" /><path d="M5 7V5a3 3 0 0 1 6 0v2" /></>,
  moon: <path d="M13 9.5A5.6 5.6 0 0 1 6.5 3 5.6 5.6 0 1 0 13 9.5z" />,
  right: <path d="M6 3.5 10.5 8 6 12.5" />,
  search: <><circle cx="7" cy="7" r="4.3" /><path d="m10.3 10.3 3.5 3.5" /></>,
  sun: (
    <>
      <circle cx="8" cy="8" r="3" />
      <path d="M8 1.5v1.3M8 13.2v1.3M1.5 8h1.3M13.2 8h1.3M3.4 3.4l.9.9M11.7 11.7l.9.9M3.4 12.6l.9-.9M11.7 4.3l.9-.9" />
    </>
  ),
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof PATHS;

/** Always decorative. Put the meaning in the control's name or nearby text. */
export function Icon({ name }: { name: IconName }) {
  return <svg className={styles.icon} viewBox="0 0 16 16" aria-hidden="true">{PATHS[name]}</svg>;
}
