import { useEffect, useRef, type ReactNode } from "react";
import { Button, IconButton } from "../ui/Button";
import { Icon } from "../ui/Icon";
import styles from "./review.module.css";

interface DetailsPanelProps {
  id: string;
  title: string;
  subtitle: string;
  onClose: () => void;
  /** The booking this one was reached from. */
  back?: { name: string; go: () => void } | undefined;
  children: ReactNode;
}

/** Key it by record id so each record starts at the top with its heading focused. */
export function DetailsPanel({ id, title, subtitle, onClose, back, children }: DetailsPanelProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus({ preventScroll: true }), []);
  return (
    <aside id={id} className={styles.details} aria-label="Booking details">
      <header>
        <div>
          {back && <Button variant="link" className={styles.back} onClick={back.go}><Icon name="left" />Back to {back.name}</Button>}
          <h2 ref={heading} tabIndex={-1}>{title}</h2>
          <p>{subtitle}</p>
        </div>
        <IconButton icon="close" label="Close booking details" onClick={onClose} />
      </header>
      <div className={styles.detailsBody}>{children}</div>
    </aside>
  );
}
