import { useEffect, useState } from "react";
import styles from "./App.module.css";

export function App() {
  const [connection, setConnection] = useState<"starting" | "ready" | "failed">("starting");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;

    async function heartbeat() {
      try {
        const response = await fetch("/api/heartbeat", {
          method: "POST",
          cache: "no-store",
          signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
        });
        if (!response.ok || (await response.json())?.ok !== true) throw new Error();
        if (!signal.aborted) setConnection("ready");
      } catch {
        if (!signal.aborted) setConnection("failed");
      }
      if (!signal.aborted) timer = window.setTimeout(heartbeat, 10_000);
    }

    void heartbeat();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, []);

  return (
    <>
      <header className={styles.header}>Aqua Essence</header>
      <main className={styles.content}>
        <h1>Matching preview</h1>
        <p role="status">
          {connection === "starting" && "Connecting to the local service…"}
          {connection === "ready" && "Connected to the local service."}
          {connection === "failed" && "Could not reach the local service. Trying again in 10 seconds."}
        </p>
        <p>This preview checks the connection only. To work with bookings, quit Aqua Essence and restart without <code>--react-renderer</code>.</p>
        <details>
          <summary>How to return to Matching</summary>
          <p>Close this window and wait for Aqua Essence to exit. Start the usual app with the same data folder. Leave your files in place.</p>
        </details>
      </main>
    </>
  );
}
