import { useEffect, useRef, type ReactNode } from "react";
import { IconButton } from "../ui/Button";
import styles from "./review.module.css";

interface DetailsPanelProps {
  id: string;
  title: string;
  subtitle: string;
  onClose: () => void;
  children: ReactNode;
}

/** Key it by record id so each record starts at the top with its heading focused. */
export function DetailsPanel({ id, title, subtitle, onClose, children }: DetailsPanelProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus({ preventScroll: true }), []);
  return (
    <aside id={id} className={styles.details} aria-label="Booking details">
      <header>
        <div>
          <h2 ref={heading} tabIndex={-1}>{title}</h2>
          <p>{subtitle}</p>
        </div>
        <IconButton icon="close" label="Close booking details" onClick={onClose} />
      </header>
      <div className={styles.detailsBody}>{children}</div>
    </aside>
  );
}
