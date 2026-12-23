import type { ReactNode } from "react";
import type { Workspace } from "../api/generated";
import { useWorkflow, useWorkspace } from "../state/WorkflowProvider";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Notice } from "../ui/Page";
import { useAction } from "./context";
import styles from "./import.module.css";

export const hasResults = (report: Workspace | undefined) => !!report?.slots.some(slot => slot.exported);

export function Facts({ items }: { items: readonly (readonly [string, string])[] }) {
  return (
    <dl className={styles.facts}>
      {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  );
}

/** Confirm one change. A failure keeps the dialog and its choices open. */
export function ChangeDialog({ title, confirm, unavailable, changesImport = true, extra, onConfirm, onClose, children }: {
  title: string;
  confirm: string;
  unavailable?: string | undefined;
  /** The change checks the import again and can remove results. */
  changesImport?: boolean;
  extra?: ReactNode;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
  children: ReactNode;
}) {
  const report = useWorkspace();
  const workflow = useWorkflow();
  const { busy, error, run } = useAction();
  const wait = busy ? "Wait for the current change." : undefined;
  return (
    <Dialog
      title={title}
      onClose={() => { if (!busy) onClose(); }}
      footer={
        <>
          <Button unavailable={wait} onClick={onClose}>Cancel</Button>
          {extra}
          <Button
            variant="primary"
            unavailable={wait ?? unavailable}
            onClick={() => void run(async () => { await onConfirm(); }).then(done => { if (done) onClose(); })}
          >
            {busy ? "Applying…" : confirm}
          </Button>
        </>
      }
    >
      {children}
      {changesImport && hasResults(report) && (
        <Notice tone="warning">Results stay for slots with unchanged inputs. Other results are removed and must be matched again.</Notice>
      )}
      {error && (
        <Notice tone="danger" action={changesImport && (
          <Button onClick={() => void run(async () => { await workflow.restore(); }).then(done => { if (done) onClose(); })}>Reload import</Button>
        )}>{error}</Notice>
      )}
    </Dialog>
  );
}
