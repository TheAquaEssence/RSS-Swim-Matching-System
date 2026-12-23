import { useEffectEvent, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { IconButton } from "./Button";
import { LiveRegion } from "./LiveRegion";
import { OverlayContainer } from "./Tooltip";
import styles from "./ui.module.css";

interface OpenDialog {
  element: HTMLDialogElement;
  opener: Element | null;
  close: () => void;
}

let current: OpenDialog | null = null;

/** Close whatever dialog is open because the view behind it changed. Focus goes to the new page heading. */
export function closeDialog() {
  if (!current) return;
  current.opener = null;
  current.close();
}

function focusOpener(opener: Element | null) {
  const visible = opener instanceof HTMLElement && opener.isConnected && !opener.closest("[hidden]");
  const target = visible ? opener : [...document.querySelectorAll<HTMLElement>("main h1")].find((heading) => !heading.closest("[hidden]"));
  target?.focus({ preventScroll: true });
}

interface DialogProps {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** Buttons, with the primary action last. */
  footer: ReactNode;
  /** For before and after tables. */
  wide?: boolean;
}

/**
 * Render while open and stop rendering in `onClose`. Only one dialog exists at a
 * time: opening another closes this one and keeps its return focus.
 */
export function Dialog({ title, onClose, children, footer, wide }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [container, setContainer] = useState<HTMLElement | null>(null);
  const titleId = useId();
  const requestClose = useEffectEvent(() => onClose());

  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const replaced = current;
    const opened = {
      element,
      opener: replaced ? replaced.opener : document.activeElement,
      close: () => requestClose(),
    };
    current = opened;
    if (replaced) {
      replaced.element.close();
      replaced.close();
    }
    element.showModal();
    setContainer(element);
    (element.querySelector<HTMLElement>("[data-autofocus]") ?? heading.current)?.focus();
    return () => {
      element.close();
      if (current !== opened) return;
      current = null;
      focusOpener(opened.opener);
    };
  }, []);

  return (
    <dialog
      ref={ref}
      className={wide ? `${styles.dialog} ${styles.wide}` : styles.dialog}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <OverlayContainer value={container}>
        <header className={styles.dialogHeader}>
          <h2 id={titleId} ref={heading} tabIndex={-1}>{title}</h2>
          <IconButton icon="close" label="Close dialog" onClick={onClose} />
        </header>
        <div className={styles.dialogBody}>{children}</div>
        <footer className={styles.dialogFooter}>{footer}</footer>
        <LiveRegion />
      </OverlayContainer>
    </dialog>
  );
}
