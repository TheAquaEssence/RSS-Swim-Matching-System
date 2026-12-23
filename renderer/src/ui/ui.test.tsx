import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Button } from "./Button";
import { Help } from "./Tooltip";

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("help stays open after a click and closes on Escape", async () => {
  render(<Help about="compatibility" text="Unknown personality has no effect." />);
  const help = screen.getByRole("button", { name: "Help with compatibility" });
  fireEvent.pointerDown(help);
  fireEvent.click(help);
  const tooltip = await screen.findByRole("tooltip");
  expect(help.getAttribute("aria-describedby")).toBe(tooltip.id);
  expect(tooltip.textContent).toBe("Unknown personality has no effect.");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).toBeNull();
});

test("an unavailable button explains itself, does nothing and keeps focus when it becomes ready", async () => {
  const onClick = vi.fn();
  const { rerender } = render(<Button unavailable="Select a slot." onClick={onClick}>Match slots</Button>);
  const button = screen.getByRole("button");
  button.focus();
  fireEvent.click(button);
  expect((await screen.findByRole("tooltip")).textContent).toBe("Select a slot.");
  expect(onClick).not.toHaveBeenCalled();
  rerender(<Button onClick={onClick}>Match slots</Button>);
  expect(document.activeElement).toBe(button);
  expect(screen.queryByRole("tooltip")).toBeNull();
  fireEvent.click(button);
  expect(onClick).toHaveBeenCalledOnce();
});
