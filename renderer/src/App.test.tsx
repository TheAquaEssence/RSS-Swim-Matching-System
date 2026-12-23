import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode, useState } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";
import { Dialog } from "./ui/Dialog";
import { Page } from "./ui/Page";

const connected = () => vi.fn(async () => Response.json({ ok: true }));

beforeEach(() => {
  // jsdom has no modal dialogs. Browser tests cover their focus trap and top layer.
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", connected());
});

afterEach(() => {
  cleanup();
  history.replaceState(null, "", "/");
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const step = (name: string) => within(screen.getByRole("navigation", { name: "Matching steps" })).getByRole("button", { name });

test("launches into Import and sends only the local heartbeat", async () => {
  const request = connected();
  vi.stubGlobal("fetch", request);
  render(<App />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Import");
  expect(step("Import").getAttribute("aria-current")).toBe("step");
  expect(screen.getByRole("contentinfo").textContent).toMatch(/Connecting/);
  await waitFor(() => expect(screen.getByRole("contentinfo").dataset.connection).toBe("ready"));
  expect(screen.getByRole("contentinfo").textContent).toBe("");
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
  expect(screen.getByRole("contentinfo").textContent).toMatch(/Trying again/);
  expect(document.body.textContent).not.toContain("private");
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(screen.getByRole("contentinfo").dataset.connection).toBe("ready");
  await act(() => vi.advanceTimersByTimeAsync(200));
  expect(screen.getByText("Connected to the local service.")).toBeDefined();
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

function ReviewDialog() {
  const [open, setOpen] = useState(false);
  return <Page title="Review">
    <button onClick={() => setOpen(true)}>Open details</button>
    {open && <Dialog title="Booking details" onClose={() => setOpen(false)}
      footer={<button onClick={() => setOpen(false)}>Done</button>}>Synthetic details</Dialog>}
  </Page>;
}

test("closing a dialog returns focus to its opener", () => {
  render(<StrictMode><App steps={{ import: { view: <ReviewDialog /> } }} /></StrictMode>);
  const opener = screen.getByRole("button", { name: "Open details" });
  opener.focus();
  fireEvent.click(opener);
  const dialog = screen.getByRole("dialog", { name: "Booking details" });
  expect(document.activeElement?.textContent).toBe("Booking details");
  fireEvent.click(within(dialog).getByRole("button", { name: "Done" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement).toBe(opener);
});

test("keeps opened steps mounted, moves focus and follows Back", async () => {
  function Notes() {
    const [text, setText] = useState("");
    return <Page title="Import files"><input aria-label="Draft" value={text} onChange={(event) => setText(event.target.value)} /></Page>;
  }
  render(<App steps={{ import: { view: <Notes />, done: true } }} />);
  fireEvent.change(screen.getByLabelText("Draft"), { target: { value: "unsent" } });
  fireEvent.click(step("Review"));
  expect(location.hash).toBe("#review");
  expect(document.title).toBe("Review, Aqua Essence");
  expect(document.activeElement?.textContent).toBe("Review");
  expect(step("Import, done")).toBeDefined();
  act(() => history.back());
  await waitFor(() => expect(document.activeElement?.textContent).toBe("Import files"));
  expect(screen.getByLabelText<HTMLInputElement>("Draft").value).toBe("unsent");
});

test("a blocked step gives its reason and a way forward", () => {
  history.replaceState(null, "", "/#review");
  const steps = { review: { view: <p>Records</p>, blocked: "Match at least one slot first." } };
  render(<App steps={steps} />);
  expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Match at least one slot first.");
  expect(screen.queryByText("Records")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Go to Import" }));
  const review = step("Review");
  expect(review.getAttribute("aria-disabled")).toBe("true");
  fireEvent.click(review);
  expect(location.hash).toBe("");
});

test("opens a maintenance view from Tools and drops an unknown address", async () => {
  history.replaceState(null, "", "/?name=Someone#records?id=0042");
  render(<App tools={[{ id: "history", label: "Teaching history", view: <Page title="Teaching history">Rows</Page> }]} />);
  expect(location.pathname + location.search + location.hash).toBe("/");
  const tools = screen.getByRole("button", { name: "Tools" });
  tools.focus();
  fireEvent.keyDown(tools, { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name: "Teaching history" }));
  await waitFor(() => expect(document.activeElement?.textContent).toBe("Teaching history"));
  expect(document.activeElement?.tagName).toBe("H1");
  expect(location.hash).toBe("#history");
});

test("Back closes an open dialog and focuses the page behind it", async () => {
  render(<App steps={{ review: { view: <ReviewDialog /> } }} />);
  fireEvent.click(step("Review"));
  fireEvent.click(screen.getByRole("button", { name: "Open details" }));
  expect(screen.getByRole("dialog")).toBeDefined();
  act(() => history.back());
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(document.activeElement?.tagName).toBe("H1");
  expect(document.activeElement?.textContent).toBe("Import");
});

test("reports a reload that lost changes", () => {
  const { unmount } = render(<App unsavedChanges />);
  expect(screen.queryByText(/unsaved changes were lost/)).toBeNull();
  unmount();
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Dismiss reload message" }));
  expect(screen.queryByText(/unsaved changes were lost/)).toBeNull();
  expect(history.state.unsaved).toBe(false);
});

test("shares the saved theme with the other local views", () => {
  localStorage.setItem("aqua_theme", "dark");
  render(<App />);
  expect(document.documentElement.dataset.theme).toBe("dark");
  fireEvent.click(screen.getByRole("button", { name: "Use light theme" }));
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(localStorage.getItem("aqua_theme")).toBe("light");
});
