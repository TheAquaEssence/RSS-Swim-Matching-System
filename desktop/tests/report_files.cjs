"use strict";

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");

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
  // Read the actual Unicode mappings, including subset fonts in saved reports.
  const python = process.env.AQUA_PYTHON_EXECUTABLE || (process.platform === "win32" ? "python.exe" : "python3");
  const pages = JSON.parse(execFileSync(python, ["-c", `
import io, json, sys
from pypdf import PdfReader
reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
def lines(page):
    result = []
    page.extract_text(visitor_text=lambda text, *_: result.extend(text.strip().splitlines()))
    return result
print(json.dumps([lines(page) for page in reader.pages]))
`], { input: bytes, encoding: "utf8" }));
  assert.ok(pages.length, "no page was read");
  return pages;
}

module.exports = { parseCsv, parsePdf };
