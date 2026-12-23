import type { ReactNode } from "react";
import { Notice } from "../ui/Page";
import styles from "./import.module.css";

/** One source per row: its name, the control that changes it, then its current state. */
export function FileRow({ title, control, children }: { title: string; control: ReactNode; children?: ReactNode }) {
  return <li><h2>{title}</h2><div className={styles.control}>{control}</div><div className={styles.state}>{children}</div></li>;
}

/** The exporter's own grouped retry text and conversion notes for files imported one at a time. */
export function SourceNotes({ summary, warnings, reviewOnly }: {
  summary: string | null | undefined; warnings: readonly string[]; reviewOnly: boolean;
}) {
  const [totals, ...groups] = summary?.split("\n") ?? [];
  if (!totals && !warnings.length && !reviewOnly) return null;
  return (
    <Notice tone={reviewOnly ? "warning" : "neutral"}>
      {reviewOnly && <p><strong>No class slot could be verified. The selected files did not change.</strong></p>}
      {totals && <p>{totals}</p>}
      {!!groups.length && <ul className={styles.notes}>{groups.map(text => <li key={text}>{text}</li>)}</ul>}
      {!!warnings.length && (
        <details open={reviewOnly}>
          <summary>{warnings.length} notes from the files</summary>
          <ul className={styles.notes}>{warnings.map((text, index) => <li key={index}>{text}</li>)}</ul>
        </details>
      )}
    </Notice>
  );
}
