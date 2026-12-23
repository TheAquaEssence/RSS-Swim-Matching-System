import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { bookings, slots } from "../../fixture/data";
import { DEFAULT_FILTERS, NavigationContext, type Filters } from "../navigation";
import { LiveRegion } from "../ui/LiveRegion";
import { BookingWorkspace, type BookingWorkspaceProps } from "./BookingWorkspace";

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Harness(props: Partial<BookingWorkspaceProps>) {
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS);
  const [slot, setSlot] = useState("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  return (
    <NavigationContext
      value={{ view: "review", filters, goTo: () => {}, setFilters: (change) => setFilters((now) => ({ ...now, ...change })) }}
    >
      <BookingWorkspace
        slots={slots}
        bookings={bookings}
        slot={slot}
        onSlotChange={setSlot}
        openId={openId}
        onOpenChange={setOpenId}
        selected={selected}
        onSelectedChange={setSelected}
        renderDetails={({ id }) => <p>Booking {id}</p>}
        {...props}
      />
      <LiveRegion />
    </NavigationContext>
  );
}

const row = (name: RegExp) => screen.getByRole("button", { name });
const press = (key: string) => fireEvent.keyDown(document.activeElement ?? document.body, { key });
const views = () => within(screen.getByRole("group", { name: "Show" })).getAllByRole("button").map(({ textContent }) => textContent);

test("opens a row apart from selecting it and returns focus on Escape", () => {
  const onBulkAction = vi.fn();
  render(<Harness onBulkAction={onBulkAction} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Dara Quinn" }));
  expect(screen.queryByRole("complementary")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Act on 1 selected" }));
  expect(onBulkAction).toHaveBeenCalledOnce();
  expect(onBulkAction.mock.calls[0]?.[0].selected).toEqual(["0103"]);

  const reid = row(/^Callum Reid/);
  reid.focus();
  fireEvent.click(reid);
  expect(document.activeElement?.textContent).toBe("Callum Reid and Imogen Reid");
  expect(within(screen.getByRole("complementary")).getByText("Booking 0102")).toBeDefined();
  expect(reid.getAttribute("aria-expanded")).toBe("true");
  press("Escape");
  expect(screen.queryByRole("complementary")).toBeNull();
  expect(document.activeElement).toBe(reid);
});

test("moves between rows with one tab stop", () => {
  render(<Harness />);
  const first = row(/^Nia Bergeron/);
  expect(first.tabIndex).toBe(0);
  expect(row(/^Dara Quinn/).tabIndex).toBe(-1);
  act(() => first.focus());
  press("ArrowDown");
  press("ArrowDown");
  expect(document.activeElement).toBe(row(/^Dara Quinn/));
  expect(row(/^Dara Quinn/).tabIndex).toBe(0);
  press("Home");
  expect(document.activeElement).toBe(first);
});

test("counts follow search and filters, and are announced", () => {
  vi.useFakeTimers();
  render(<Harness />);
  expect(views()).toEqual(["All bookings 36", "Needs attention 3", "Unassigned 2"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "0209" } });
  expect(views()).toEqual(["All bookings 1", "Needs attention 1", "Unassigned 1"]);
  act(() => { vi.advanceTimersByTime(500); });
  expect(screen.getByRole("status").textContent).toBe("All bookings: 1 booking");

  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Filter" }));
  fireEvent.change(screen.getByLabelText("Lock"), { target: { value: "locked" } });
  expect(views()[0]).toBe("All bookings 36");
  fireEvent.click(screen.getByRole("button", { name: "Filter bookings" }));
  expect(views()[0]).toBe("All bookings 2");
  fireEvent.click(screen.getByRole("button", { name: "Remove filter: Locked" }));
  expect(views()[0]).toBe("All bookings 36");
});

test("bulk actions exclude selected bookings hidden by a filter", () => {
  const onBulkAction = vi.fn();
  render(<Harness onBulkAction={onBulkAction} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Dara Quinn" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Marta Lisle" }));
  fireEvent.click(screen.getByRole("button", { name: /^Unassigned/ }));
  fireEvent.click(screen.getByRole("button", { name: "Act on 1 selected" }));
  expect(onBulkAction).toHaveBeenCalledOnce();
  // Three different sets. Only the last two follow the filters without a selection.
  expect(onBulkAction.mock.calls[0]?.[0].selected).toEqual(["0105"]);
  expect(onBulkAction.mock.calls[0]?.[0].filtered).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: /^All bookings/ }));
  expect(screen.getByRole("button", { name: "Act on 2 selected" })).toBeDefined();
});

test("shows long lists progressively and focuses the first new row", () => {
  render(<Harness />);
  expect(screen.getAllByRole("rowheader").filter((cell) => cell.querySelector("button"))).toHaveLength(20);
  fireEvent.click(screen.getByRole("button", { name: "Show 16 more" }));
  expect(screen.getAllByRole("rowheader").filter((cell) => cell.querySelector("button"))).toHaveLength(36);
  expect(document.activeElement).toBe(row(/^Eli Birch/));
});

test("keeps a measured zero, a missing score and a missing age distinct", () => {
  render(<Harness />);
  const cells = (name: RegExp) => row(name).closest("tr")?.textContent;
  expect(cells(/^Dara Quinn/)).toContain("0%");
  expect(cells(/^Callum Reid/)).toContain("Insufficient information");
  expect(cells(/^Alexandrina/)).toContain("Age unknown");
});

test("separates loading, an unavailable slot and an empty filter", () => {
  const { rerender } = render(<Harness loading bookings={[]} />);
  expect(screen.getByRole("region", { name: "Bookings" }).getAttribute("aria-busy")).toBe("true");
  expect(views()).toEqual(["All bookings ", "Needs attention ", "Unassigned "]);
  rerender(<Harness bookings={[]} empty={<p>Slot D is blocked</p>} />);
  expect(screen.getByText("Slot D is blocked")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: /^Unassigned/ }));
  expect(screen.getByText("No unassigned bookings")).toBeDefined();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "x" } });
  fireEvent.click(screen.getByRole("button", { name: "Clear search and filters" }));
  expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("");
});
