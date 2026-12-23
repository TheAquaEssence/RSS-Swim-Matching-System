import { useId, type ReactNode } from "react";
import styles from "./ui.module.css";

interface FieldProps {
  label: string;
  error?: string | undefined;
  children: (control: { id: string; "aria-invalid"?: true; "aria-describedby"?: string }) => ReactNode;
}

/** One visible label. Extra text appears only for an error. */
export function Field({ label, error, children }: FieldProps) {
  const id = useId();
  const errorId = `${id}-error`;
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      {children({ id, ...(error ? { "aria-invalid": true, "aria-describedby": errorId } : {}) })}
      {error && <p id={errorId} className={styles.fieldError}>{error}</p>}
    </div>
  );
}
