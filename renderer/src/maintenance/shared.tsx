import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { createStore, useStore } from "zustand";
import { safeError, WorkflowError } from "../api/transport";
import { useNavigation } from "../navigation";
import { useWorkflow } from "../state/WorkflowProvider";
import { Button, IconButton } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Icon } from "../ui/Icon";
import { announce } from "../ui/LiveRegion";
import { Notice } from "../ui/Page";
import styles from "./maintenance.module.css";

export { styles };

const PAGE = 20;
export const count = (value: number, one: string, many = `${one}s`) => `${value} ${value === 1 ? one : many}`;
/** Match the same text the operator sees, ignoring case. */
export const matches = (search: string, ...values: (string | null | undefined)[]) =>
  values.join(" ").toLowerCase().includes(search.trim().toLowerCase());

export { operator, readOperator, saveOperator } from "../state/operator";

/* Unsaved edits */

const drafts = createStore<{ views: readonly string[] }>(() => ({ views: [] }));

function useUnsaved(dirty: boolean) {
  const id = useId();
  useEffect(() => {
    if (!dirty) return;
    drafts.setState(({ views }) => ({ views: [...views, id] }));
    return () => drafts.setState(({ views }) => ({ views: views.filter((view) => view !== id) }));
  }, [dirty, id]);
}

export const useUnsavedChanges = () => useStore(drafts, ({ views }) => views.length > 0);

interface Question {
  title: string;
  body: ReactNode;
  confirm: string;
  cancel?: string;
  onConfirm: () => void;
}

/** Ask before a change that cannot be taken back. Render the returned element once. */
export function useConfirm() {
  const [question, setQuestion] = useState<Question>();
  const close = () => setQuestion(undefined);
  const element = question && (
    <Dialog
      title={question.title}
      onClose={close}
      footer={(
        <>
          <Button onClick={close}>{question.cancel ?? "Cancel"}</Button>
          <Button
            variant="primary"
            onClick={() => {
              close();
              question.onConfirm();
            }}
          >
            {question.confirm}
          </Button>
        </>
      )}
    >
      {question.body}
    </Dialog>
  );
  return [element, setQuestion] as const;
}

/** Report a draft to the shell, and ask before an action would discard it. */
export function useDraftGuard(dirty: boolean) {
  useUnsaved(dirty);
  const [dialog, ask] = useConfirm();
  function guard(action: () => void) {
    if (!dirty) return action();
    ask({
      title: "Discard unsaved changes?", body: <p>Your edits here have not been saved.</p>,
      confirm: "Discard changes", cancel: "Keep editing", onConfirm: action,
    });
  }
  return [dialog, guard] as const;
}

/* Saved data */

/**
 * Read one validated snapshot each time its view opens or shows another record set,
 * including one that a different view has already loaded.
 * A failed read keeps the last valid snapshot. A draft is never replaced silently.
 */
export function useSnapshot<T>(view: string, name: string, load: (signal: AbortSignal) => Promise<T>, dirty = false) {
  const client = useQueryClient();
  const queryKey = ["maintenance", name];
  const query = useQuery({ queryKey, queryFn: ({ signal }) => load(signal) });
  const active = useNavigation().view === view;
  const shown = useRef<string>(null);
  const { refetch } = query;
  useEffect(() => {
    if (!active) shown.current = null;
    else if (shown.current !== name && !dirty) {
      shown.current = name;
      // Joins the first read when that is still running.
      void refetch();
    }
  }, [active, dirty, name, refetch]);
  return {
    data: query.data,
    loading: query.isFetching && !query.data,
    error: query.error ? safeError(query.error) : null,
    reload: () => refetch(),
    /** Publish a write's own response, dropping any read that started before it. */
    replace: async (value: T) => {
      await client.cancelQueries({ queryKey });
      client.setQueryData(queryKey, value);
    },
  };
}

type Snapshot = Pick<ReturnType<typeof useSnapshot>, "data" | "loading" | "error" | "reload">;

/** Loading and failed reads for a view. Content below stays on the last valid snapshot. */
export function ReadStatus({ of: { data, loading, error, reload }, subject }: { of: Snapshot; subject: string }) {
  if (loading) return <p role="status" className={styles.muted}>Loading {subject}…</p>;
  if (!error) return null;
  return (
    <Notice tone="danger" action={<Button onClick={() => void reload()}>Try again</Button>}>
      <p>Could not load {subject}. {error.kind === "invalid" || error.kind === "blocked"
        ? "Check that the file is selected and available." : "Check the local service."}
        {data !== undefined && " The last loaded values are shown."}</p>
    </Notice>
  );
}

const FAILURES: Record<WorkflowError["kind"], string> = {
  invalid: "The service did not accept these values. Nothing was saved. Check them and try again.",
  outdated: "The saved data changed after you opened it. Nothing was saved. Reload it before trying again.",
  blocked: "This item is no longer available. Nothing was saved. Reload to see what is saved.",
  busy: "The service is busy. Nothing was saved. Wait, then try again.",
  // The request may have finished before the connection failed.
  malformed: "Could not confirm the result. Reload to check what was saved.",
  failed: "Could not confirm the result. Reload to check what was saved.",
  cancelled: "Could not confirm the result. Reload to check what was saved.",
};

/** One write at a time per editor. A failure keeps the draft. */
export function useAction() {
  const client = useQueryClient();
  const { invalidate } = useWorkflow();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<WorkflowError["kind"] | null>(null);
  const running = useRef(false);
  /** Set `saves` to false for a comparison that changes nothing. */
  async function run<T>(request: () => Promise<T>, done: (value: T) => unknown, message?: string, saves = true) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      const result = await request().catch((failure: unknown) => {
        // Only a refusal proves that nothing was saved.
        if (saves && !["invalid", "outdated", "blocked", "busy"].includes(safeError(failure).kind)) invalidate(true);
        throw failure;
      });
      if (saves) invalidate(true);
      await client.invalidateQueries({ queryKey: ["import"] });
      await done(result);
      if (message) announce(message);
    } catch (failure) {
      setError(safeError(failure).kind);
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, error, run, clear: () => setError(null) };
}

/** Failed writes. `texts` replaces a message where the view knows the likely cause. */
export function ActionError({ of: { error }, onReload, reloadInvalid = false, texts = {} }: {
  of: ReturnType<typeof useAction>;
  onReload?: () => void;
  /** For a service that reports outdated data as a rejected value. */
  reloadInvalid?: boolean;
  texts?: Partial<typeof FAILURES>;
}) {
  if (!error) return null;
  const reload = onReload && (error !== "invalid" || reloadInvalid) && error !== "busy";
  return (
    <Notice tone="danger" action={reload && <Button onClick={onReload}>Reload saved data</Button>}>
      <p>{texts[error] ?? FAILURES[error]}</p>
    </Notice>
  );
}

/* Layout */

const OpenPanel = createContext<RefObject<(() => void) | null> | null>(null);

/** Records on the left with the open record beside them. Escape closes the record from either side. */
export function Split({ panel, children }: { panel?: ReactNode; children: ReactNode }) {
  const close = useRef<(() => void) | null>(null);
  return (
    <OpenPanel value={close}>
      <div
        className={styles.split}
        data-details={panel ? "" : undefined}
        onKeyDown={(event) => {
          if (event.key !== "Escape" || event.defaultPrevented || !close.current) return;
          event.preventDefault();
          close.current();
        }}
      >
        <div className={styles.main}>{children}</div>
        {panel}
      </div>
    </OpenPanel>
  );
}

/** For a review that replaces the view's page. Focus follows to the new heading, and back when it ends. */
export function useHeadingFocus() {
  useEffect(() => {
    const focus = () => document.querySelector<HTMLElement>("main section:not([hidden]) h1")?.focus({ preventScroll: true });
    focus();
    return focus;
  }, []);
}

/** Key it by record. The heading takes focus, and closing returns it to the control that opened it. */
export function Panel({ title, subtitle, onClose, footer, children }: {
  title: string;
  subtitle?: ReactNode;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [opener] = useState(() => document.activeElement);
  const open = useContext(OpenPanel);
  useEffect(() => {
    if (!open) return;
    open.current = onClose;
    return () => { open.current = null; };
  }, [open, onClose]);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    return () => {
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [opener]);
  return (
    <aside className={styles.panel} aria-label={title}>
      <header>
        <div>
          <h2 ref={heading} tabIndex={-1}>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <IconButton icon="close" label="Close details" onClick={onClose} />
      </header>
      <div className={styles.panelBody}>{children}</div>
      {footer && <footer>{footer}</footer>}
    </aside>
  );
}

export function Search({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <div className={styles.search}>
      <Icon name="search" />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Escape" || !value) return;
          event.preventDefault();
          onChange("");
        }}
      />
    </div>
  );
}

/** Show 20 items, then the rest on request. */
export function useCapped<T>(items: readonly T[], what: string) {
  const [all, setAll] = useState(false);
  const rest = items.length - PAGE;
  return [
    all ? items : items.slice(0, PAGE),
    !all && rest > 0 && <Button onClick={() => setAll(true)}>Show {count(rest, `more ${what}`)}</Button>,
  ] as const;
}

export interface Row {
  key: string;
  title: string;
  /** Exact record ID, shown as written. */
  id?: string;
  detail?: ReactNode;
  /** Only for something that needs attention. */
  flag?: string | false | undefined;
}

/** A row opens its record. Up, Down, Home and End move between rows. */
export function RecordList({ label, rows, openKey, onOpen, what, empty }: {
  label: string;
  rows: readonly Row[];
  openKey?: string | undefined;
  onOpen: (key: string) => void;
  what: string;
  empty: string;
}) {
  const [shown, more] = useCapped(rows, what);
  function move(event: KeyboardEvent<HTMLUListElement>) {
    const buttons = [...event.currentTarget.querySelectorAll("button")];
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
    const next = { ArrowUp: at - 1, ArrowDown: at + 1, Home: 0, End: buttons.length - 1 }[event.key];
    if (next === undefined || at < 0) return;
    event.preventDefault();
    buttons[next]?.focus();
  }
  if (!rows.length) return <p className={styles.none}>{empty}</p>;
  return (
    <>
      <ul className={styles.records} aria-label={label} onKeyDown={move}>
        {shown.map(({ key, title, id, detail, flag }) => (
          <li key={key}>
            <button type="button" aria-expanded={key === openKey} onClick={() => onOpen(key)}>
              <span className={styles.recordTitle}>
                <strong>{title}</strong>{" "}
                {id !== undefined && <code>{id}</code>}
              </span>{" "}
              {detail && <span className={styles.recordDetail}>{detail}</span>}{" "}
              {flag && <span className={styles.tag}>{flag}</span>}
              <Icon name="right" />
            </button>
          </li>
        ))}
      </ul>
      {more}
    </>
  );
}

export function Table({ label, columns, children }: { label: string; columns: readonly string[]; children: ReactNode }) {
  return (
    <div className={styles.tableScroll} role="region" aria-label={label} tabIndex={0}>
      <table className={styles.table}>
        <thead><tr>{columns.map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Facts({ items }: { items: readonly (readonly [string, ReactNode])[] }) {
  return (
    <dl className={styles.facts}>
      {items.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
    </dl>
  );
}

/** Choose a local file for one request. The path never reaches the page. */
export function FileButton({ label, accept, busy, onFile, variant }: {
  label: string;
  accept: string;
  busy?: boolean;
  onFile: (file: File) => void;
  variant?: "primary" | "secondary";
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button
        variant={variant ?? "secondary"}
        unavailable={busy ? "Wait for the current request to finish." : undefined}
        onClick={() => input.current?.click()}
      >
        {label}
      </Button>
      <input
        ref={input}
        type="file"
        hidden
        accept={accept}
        aria-label={label}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
    </>
  );
}

/** The desktop opens its save dialog for these local CSV and PDF addresses. */
export function Download({ href, name, children }: { href: string; name: string; children: ReactNode }) {
  return <a className={styles.download} href={href} download={name}>{children}</a>;
}
