"use strict";

const assert = require("node:assert/strict");
const zlib = require("node:zlib");

/** Quoted fields, doubled quotes and CRLF. */
function parseCsv(text) {
  const rows = [[""]];
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    const row = rows.at(-1);
    if (quoted && char === '"' && text[i + 1] === '"') { row[row.length - 1] += '"'; i += 1; }
    else if (char === '"') quoted = !quoted;
    else if (!quoted && char === ",") row.push("");
    else if (!quoted && char === "\r" && text[i + 1] === "\n") { rows.push([""]); i += 1; }
    else row[row.length - 1] += char;
  }
  assert.deepEqual(rows.pop(), [""], "the file ends with a line break");
  const [fields, ...values] = rows;
  return values.map((row) => Object.fromEntries(fields.map((field, n) => [field, row[n]])));
}

/** The printed text of each page, read from the saved bytes. */
function parsePdf(bytes) {
  const raw = bytes.toString("latin1");
  assert.match(raw, /^%PDF-1\.\d/);
  assert.match(raw, /%%EOF\s*$/);
  const pages = [];
  for (const [, body] of raw.matchAll(/stream\r?\n([\s\S]*?)~>\s*endstream/g)) {
    const packed = [];
    const digits = body.replace(/\s/g, "").replaceAll("z", "!!!!!");
    for (let i = 0; i < digits.length; i += 5) {
      const group = digits.slice(i, i + 5);
      const value = [...group.padEnd(5, "u")].reduce((sum, char) => sum * 85 + char.charCodeAt(0) - 33, 0);
      packed.push(...[24, 16, 8, 0].map((shift) => Math.floor(value / 2 ** shift) % 256).slice(0, group.length - 1));
    }
    const text = zlib.inflateSync(Buffer.from(packed)).toString("latin1");
    pages.push([...text.matchAll(/\(((?:\\.|[^\\)])*)\) Tj/gs)].map(([, value]) =>
      value.replace(/\\(\d{3})/g, (_, code) => String.fromCharCode(parseInt(code, 8))).replace(/\\(.)/g, "$1")));
  }
  assert.ok(pages.length, "no page was read");
  return pages;
}

module.exports = { parseCsv, parsePdf };
