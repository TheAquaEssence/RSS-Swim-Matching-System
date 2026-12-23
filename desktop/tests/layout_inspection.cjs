"use strict";

// Runs inside the page, so it can use only the document.
// Text that is cut off, controls outside the window or behind something else, and low contrast.
function inspectLayout() {
  const problems = [];
  const visible = (element) => element.checkVisibility({ visibilityProperty: true });
  if (document.documentElement.scrollWidth > innerWidth) problems.push("page overflows sideways");
  if (document.body.scrollHeight > innerHeight + 1) problems.push("page scrolls vertically");

  // An open dialog covers the page on purpose. Its own controls are the ones to reach.
  const dialog = document.querySelector("dialog:modal");
  for (const area of dialog?.querySelectorAll('[class*="_dialogBody_"], [class*="_dialogBody_"] *') ?? []) {
    if (area.scrollWidth > area.clientWidth + 1 && getComputedStyle(area).overflowX !== "visible") problems.push(`dialog overflows sideways: ${area.className}`);
  }
  const controls = dialog ? dialog.querySelectorAll("button, select, input") : document.querySelectorAll("main :is(button, select, input), header :is(button, a)");
  for (const element of controls) {
    if (!visible(element) || element.closest("[hidden]")) continue;
    const { left, right, top, bottom, width, height } = element.getBoundingClientRect();
    const name = element.getAttribute("aria-label") || element.textContent;
    if (left < 0 || right > innerWidth) problems.push(`outside window: ${name}`);
    const [x, y] = [left + width / 2, top + height / 2];
    const scroller = element.closest('[class*="_scroll_"], [class*="_detailsBody_"], [class*="_rail_"], [class*="_tableScroll_"], [class*="_panelBody_"], [class*="_main_"], [class*="_pageBody_"], [class*="_dialogBody_"]');
    const area = scroller?.getBoundingClientRect();
    if (area && (y < area.top || y > area.bottom)) continue;
    if (y > innerHeight || y < 0) {
      problems.push(`below window: ${name}`);
      continue;
    }
    const hit = document.elementFromPoint(x, y);
    const covered = !hit || !(element.contains(hit) || hit.contains(element) || hit.closest("label")?.contains(element));
    if (covered && !hit?.closest("thead, [class*=_group_]")) problems.push(`covered: ${name}`);
  }

  for (const element of document.querySelectorAll('[class*="_age_"], [class*="_tag_"], thead th, [class*="_views_"] button')) {
    if (!visible(element) || element.closest("[hidden]") || !element.textContent.trim()) continue;
    const cell = element.closest("td, th, [class*=_views_], button").getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(element);
    const text = range.getBoundingClientRect();
    if (text.right > cell.right + 0.5 || text.left < cell.left - 0.5) problems.push(`cut off: ${element.textContent}`);
  }

  const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const luminance = () => {
    const linear = (value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
    return 0.2126 * linear(r / 255) + 0.7152 * linear(g / 255) + 0.0722 * linear(b / 255);
  };
  const paint = (color) => {
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
  };
  let lowest = Infinity;
  for (const element of document.querySelectorAll("body *")) {
    const text = [...element.childNodes].some((node) => node.nodeType === 3 && node.data.trim());
    if (!text || !visible(element) || element.closest("[hidden], option")) continue;
    const layers = [];
    for (let node = element; node; node = node.parentElement) layers.push(getComputedStyle(node).backgroundColor);
    paint("#fff");
    layers.reverse().forEach(paint);
    const background = luminance();
    paint(getComputedStyle(element).color);
    const ink = luminance();
    const ratio = (Math.max(ink, background) + 0.05) / (Math.min(ink, background) + 0.05);
    lowest = Math.min(lowest, ratio);
    if (ratio < 4.5) problems.push(`contrast ${ratio.toFixed(2)}: ${element.textContent.trim().slice(0, 40)}`);
  }
  return { problems, lowest };
}

module.exports = { inspectLayout };
