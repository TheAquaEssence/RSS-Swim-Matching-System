import { useEffect, useState } from "react";

/** Keep the local service alive and report whether it answers. */
export function useHeartbeat() {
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

  return connection;
}
