import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("starts with rollback instructions and sends only the local heartbeat", async () => {
  const request = vi.fn().mockResolvedValue(Response.json({ ok: true }));
  vi.stubGlobal("fetch", request);
  render(<App />);
  expect(screen.getByRole("heading").textContent).toBe("Matching preview");
  expect(screen.getByRole("status").textContent).toMatch(/Connecting/);
  expect(screen.getByText("--react-renderer")).toBeDefined();
  await screen.findByText("Connected to the local service.");
  expect(request).toHaveBeenCalledExactlyOnceWith("/api/heartbeat", {
    method: "POST", cache: "no-store", signal: expect.any(AbortSignal),
  });
});

test("recovers after an unreadable reply without displaying diagnostic text", async () => {
  vi.useFakeTimers();
  const request = vi.fn()
    .mockResolvedValueOnce(Response.json({ error: "private" }))
    .mockResolvedValueOnce(Response.json({ ok: true }));
  vi.stubGlobal("fetch", request);
  const { unmount } = render(<App />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("status").textContent).toMatch(/Trying again/);
  expect(document.body.textContent).not.toContain("private");
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(screen.getByRole("status").textContent).toMatch(/Connected/);
  unmount();
  await vi.advanceTimersByTimeAsync(10_000);
  expect(request).toHaveBeenCalledTimes(2);
});

test("unmount cancels the active request", () => {
  const request = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", request);
  const { unmount } = render(<App />);
  const options = vi.mocked(fetch).mock.calls[0]?.[1];
  expect(options?.signal?.aborted).toBe(false);
  unmount();
  expect(options?.signal?.aborted).toBe(true);
});
