import type { ReactNode } from "react";
import styles from "./ui.module.css";

interface PageProps {
  title: string;
  /** Short facts beside the title, such as assigned counts. */
  summary?: ReactNode;
  /** Page actions, with the single primary button last. */
  actions?: ReactNode;
  /** Let children own scrolling, as the booking workspace does. */
  fill?: boolean;
  children: ReactNode;
}

/** Shared container for every step and maintenance view. Its h1 receives focus on navigation. */
export function Page({ title, summary, actions, fill = false, children }: PageProps) {
  return (
    <div className={styles.page}>
      <header className={styles.pageHeader}>
        <h1 tabIndex={-1}>{title}</h1>
        {summary}
        {actions && <div className={styles.pageActions}>{actions}</div>}
      </header>
      <div className={fill ? styles.pageFill : styles.pageBody}>{children}</div>
    </div>
  );
}

export function Summary({ items }: { items: readonly { label: string; value: string }[] }) {
  return (
    <dl className={styles.summary}>
      {items.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  );
}

export function Card({ children }: { children: ReactNode }) {
  return <div className={styles.card}>{children}</div>;
}

interface NoticeProps {
  tone?: "neutral" | "warning" | "danger";
  /** Next step, such as a retry button. */
  action?: ReactNode;
  children: ReactNode;
}

/** For partial, failed, cancelled or outdated work. Keep the last valid content visible below it. */
export function Notice({ tone = "neutral", action, children }: NoticeProps) {
  return (
    <div className={`${styles.notice} ${styles[tone]}`} role={tone === "danger" ? "alert" : "status"}>
      <div>{children}</div>
      {action}
    </div>
  );
}

/** For empty or blocked content. Add an action only when the operator can fix it here. */
export function EmptyState({ title, action, children }: { title: string; action?: ReactNode; children?: ReactNode }) {
  return (
    <div className={styles.empty}>
      <h2>{title}</h2>
      {children}
      {action}
    </div>
  );
}
