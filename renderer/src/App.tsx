import { useEffect, useRef, useState, type ReactNode } from "react";
import styles from "./App.module.css";
import { useHeartbeat } from "./connection";
import { NavigationContext, STEPS, useRoute, type StepId } from "./navigation";
import { useTheme } from "./theme";
import "./tokens.css";
import { Button, IconButton } from "./ui/Button";
import { closeDialog, Dialog } from "./ui/Dialog";
import { Icon } from "./ui/Icon";
import { announce, LiveRegion } from "./ui/LiveRegion";
import { Menu } from "./ui/Menu";
import { EmptyState, Page } from "./ui/Page";
import { Tooltip } from "./ui/Tooltip";

export interface StepView {
  view: ReactNode;
  /** Why the step cannot open yet. */
  blocked?: string | undefined;
  done?: boolean;
}

export interface ToolView {
  /** Lowercase address name. It must not match a step or contain record data. */
  id: string;
  label: string;
  view: ReactNode;
}

export interface AppProps {
  /** Matching steps. Missing entries explain that the step is not connected. */
  steps?: Partial<Record<StepId, StepView>>;
  /** Maintenance, prior results and explanations, listed under Tools. */
  tools?: readonly ToolView[];
  /** Work that stays visible on every page, such as progress with a Cancel button. */
  status?: ReactNode;
  /** Report the loss if a reload happens while this is true. */
  unsavedChanges?: boolean;
}

function NotConnected({ title, onReturn }: { title: string; onReturn: () => void }) {
  return (
    <Page title={title}>
      <EmptyState
        title="Not available in this preview"
        action={<Button variant="primary" onClick={onReturn}>Show how to return</Button>}
      >
        <p>Use the original app to work with bookings.</p>
      </EmptyState>
    </Page>
  );
}

function Blocked({ title, reason, back, onBack }: { title: string; reason: string; back: string; onBack: () => void }) {
  return (
    <Page title={title}>
      <EmptyState title={reason} action={<Button variant="primary" onClick={onBack}>Go to {back}</Button>} />
    </Page>
  );
}

function ReturnDialog({ onClose }: { onClose: () => void }) {
  return (
    <Dialog
      title="Return to the original app"
      onClose={onClose}
      footer={<Button variant="primary" onClick={onClose}>Close instructions</Button>}
    >
      <ol className={styles.instructions}>
        <li>Close this window and wait for Aqua Essence to exit.</li>
        <li>Start Aqua Essence again without <code>--react-renderer</code>.</li>
      </ol>
      <p>Your files and saved data stay in place.</p>
    </Dialog>
  );
}

export function App({ steps = {}, tools = [], status, unsavedChanges = false }: AppProps) {
  const connection = useHeartbeat();
  const [theme, toggleTheme] = useTheme();
  const navigation = useRoute([...STEPS, ...tools].map(({ id }) => id));
  const { view, goTo } = navigation;
  const [visited, setVisited] = useState<readonly string[]>([view]);
  const [returning, setReturning] = useState(false);
  const [reloaded, setReloaded] = useState(() => history.state?.unsaved === true);
  const main = useRef<HTMLElement>(null);
  const focusedView = useRef(view);

  // Opened views stay mounted so their fields, scroll and running work survive navigation.
  if (!visited.includes(view)) setVisited([...visited, view]);

  const label = [...STEPS, ...tools].find(({ id }) => id === view)?.label ?? "";
  useEffect(() => { document.title = `${label}, Aqua Essence`; }, [label]);

  useEffect(() => {
    if (focusedView.current === view) return;
    focusedView.current = view;
    closeDialog();
    [...main.current?.querySelectorAll<HTMLElement>("h1") ?? []].find(heading => !heading.closest("[hidden]"))?.focus({ preventScroll: true });
  }, [view]);

  useEffect(() => {
    if (history.state?.unsaved !== unsavedChanges) {
      history.replaceState({ ...history.state, unsaved: unsavedChanges }, "");
    }
  }, [view, unsavedChanges]);

  const wasFailing = useRef(false);
  useEffect(() => {
    if (connection === "ready" && wasFailing.current) announce("Connected to the local service.");
    if (connection !== "starting") wasFailing.current = connection === "failed";
  }, [connection]);

  const showReturn = () => setReturning(true);

  function renderStep(id: StepId, title: string) {
    const step = steps[id];
    if (!step) return <NotConnected title={title} onReturn={showReturn} />;
    if (step.blocked) {
      // Return to the nearest earlier step that can open.
      const before = STEPS.slice(0, STEPS.findIndex(item => item.id === id)).reverse();
      const back = before.find(item => steps[item.id] && !steps[item.id]?.blocked) ?? STEPS[0];
      return <Blocked title={title} reason={step.blocked} back={back.label} onBack={() => goTo(back.id)} />;
    }
    return step.view;
  }

  return (
    <NavigationContext value={navigation}>
      <div className={styles.shell}>
        <a
          className={styles.skip}
          href="#main"
          onClick={(event) => {
            event.preventDefault();
            main.current?.focus();
          }}
        >
          Skip to main content
        </a>
        <header className={styles.header}>
          <div className={styles.brand}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <circle cx="12" cy="12" r="12" />
              <path d="M3.5 10c2.8 0 2.8-2.2 5.7-2.2s2.8 2.2 5.6 2.2 2.9-2.2 5.7-2.2M3.5 15.5c2.8 0 2.8-2.2 5.7-2.2s2.8 2.2 5.6 2.2 2.9-2.2 5.7-2.2" />
            </svg>
            Aqua Essence
          </div>
          <nav aria-label="Matching steps">
            <ol className={styles.steps}>
              {STEPS.map(({ id, label: text }, index) => {
                const current = id === view;
                const { blocked, done } = steps[id] ?? {};
                const button = (
                  <button
                    type="button"
                    className={styles.step}
                    aria-label={done && !current ? `${text}, done` : undefined}
                    aria-current={current ? "step" : undefined}
                    aria-disabled={blocked && !current ? true : undefined}
                    onClick={blocked ? undefined : () => goTo(id)}
                  >
                    <span className={styles.number} aria-hidden="true">
                      {done && !current ? <Icon name="check" /> : index + 1}
                    </span>
                    {text}
                  </button>
                );
                return (
                  <li key={id}>
                    <Tooltip text={current ? undefined : blocked} staysOnClick={!!blocked}>{button}</Tooltip>
                  </li>
                );
              })}
            </ol>
          </nav>
          <div className={styles.headerActions}>
            <Menu
              label="Tools"
              className={styles.headerButton}
              items={[
                ...tools.map((tool) => ({ id: tool.id, label: tool.label, onSelect: () => goTo(tool.id) })),
                { id: "return", label: "Return to the original app…", onSelect: showReturn },
              ]}
            />
            <IconButton
              className={styles.headerButton}
              icon={theme === "dark" ? "sun" : "moon"}
              label={theme === "dark" ? "Use light theme" : "Use dark theme"}
              onClick={toggleTheme}
            />
          </div>
        </header>
        <main ref={main} id="main" tabIndex={-1}>
          {STEPS.filter(({ id }) => visited.includes(id)).map(({ id, label: title }) => (
            <section key={id} aria-label={title} hidden={id !== view}>{renderStep(id, title)}</section>
          ))}
          {tools.filter(({ id }) => visited.includes(id)).map((tool) => (
            <section key={tool.id} aria-label={tool.label} hidden={tool.id !== view}>{tool.view}</section>
          ))}
        </main>
        <footer className={styles.status} data-connection={connection}>
          <p role="status" className={connection === "failed" ? styles.failed : undefined}>
            {connection === "starting" && "Connecting to the local service…"}
            {connection === "failed" && "Could not reach the local service. Trying again in 10 seconds."}
          </p>
          {reloaded && (
            <p className={styles.reloaded}>
              The page was reloaded and unsaved changes were lost.
              <Button variant="link" onClick={() => setReloaded(false)}>Dismiss reload message</Button>
            </p>
          )}
          {status}
        </footer>
        <LiveRegion />
        {returning && <ReturnDialog onClose={() => setReturning(false)} />}
      </div>
    </NavigationContext>
  );
}
