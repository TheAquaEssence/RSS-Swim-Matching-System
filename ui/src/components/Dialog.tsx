// Native modal <dialog> controlled by React. The element stays mounted so
// listeners added by classic scripts (such as the close refresh in
// settings_files.js) keep working, and the browser restores focus on close.
import { useEffect, useRef, type DragEventHandler, type ReactNode } from "react";

export interface DialogProps {
  id: string;
  className: string;
  labelledBy: string;
  open: boolean;
  /** Escape or a close control: the owner decides whether to close. */
  onRequestClose(): void;
  children: ReactNode;
  onDragEnter?: DragEventHandler<HTMLDialogElement>;
  onDragOver?: DragEventHandler<HTMLDialogElement>;
  onDragLeave?: DragEventHandler<HTMLDialogElement>;
  onDrop?: DragEventHandler<HTMLDialogElement>;
}

export function Dialog({ id, className, labelledBy, open, onRequestClose, children, ...drag }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const requestClose = useRef(onRequestClose);
  requestClose.current = onRequestClose;

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const onCancel = (event: Event) => {
      event.preventDefault();
      requestClose.current();
    };
    dialog.addEventListener("cancel", onCancel);
    return () => dialog.removeEventListener("cancel", onCancel);
  }, []);

  return (
    <dialog ref={ref} id={id} className={className} aria-labelledby={labelledBy} {...drag}>
      {children}
    </dialog>
  );
}

export function ErrorRegion({ id, message }: { id: string; message: string }) {
  return (
    <div id={id} className={`rankings-editor-error${message ? "" : " hidden"}`}>
      {message}
    </div>
  );
}
