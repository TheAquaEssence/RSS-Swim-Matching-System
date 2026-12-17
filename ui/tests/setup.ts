// jsdom has no HTMLDialogElement.showModal/close. This stand-in models what the
// editor relies on: the open attribute, a close event and focus restoration.
// Real dialog behaviour is checked in Chromium (desktop smoke tests).
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

const opener = new WeakMap<HTMLDialogElement, Element | null>();

if (typeof HTMLDialogElement.prototype.showModal !== "function") {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    if (this.open) throw new DOMException("Dialog already open", "InvalidStateError");
    opener.set(this, document.activeElement);
    this.setAttribute("open", "");
    this.querySelector<HTMLElement>("input, select, button, [tabindex]")?.focus();
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    if (!this.open) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
    const previous = opener.get(this);
    if (previous instanceof HTMLElement) previous.focus();
  };
  // Browsers send "cancel" to the top modal dialog on Escape, then close it
  // unless the event is cancelled.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const top = [...document.querySelectorAll<HTMLDialogElement>("dialog[open]")].at(-1);
    if (!top) return;
    const cancel = new Event("cancel", { cancelable: true });
    if (top.dispatchEvent(cancel)) top.close();
  });
}

afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});
