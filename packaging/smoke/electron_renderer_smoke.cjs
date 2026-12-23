"use strict";

// Run the same operator scenarios against the unpacked executable. Never fall
// through to source Electron when an installer artifact is missing.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { exercise } = require("../../desktop/tests/parity.smoke.cjs");
const { checkMaintenance } = require("../../desktop/tests/renderer-maintenance.smoke.cjs");

async function main() {
  const executable = path.resolve(process.argv[2] || "");
  assert.equal(path.basename(executable), "Aqua Essence.exe");
  assert.ok(fs.statSync(executable).isFile());
  await exercise("database", executable);
  console.log("Packaged matching, Keep/Reassign, retry, corrections, Unicode reports and read-only restart passed");
  await exercise("files", executable);
  console.log("Packaged separate files and keyboard workflow passed");
  await checkMaintenance(executable);
  console.log("Packaged instructor import, explanations, native bridges and storage relocation passed");
}

main().catch(error => {
  // Do not include profile paths, browser content or request details in CI logs.
  console.error("Packaged renderer smoke failed", error.name);
  for (const line of String(error.stack).split("\n")) {
    const frame = line.match(/([\w.-]+\.cjs:\d+:\d+)/);
    if (frame) console.error(frame[1]);
  }
  process.exitCode = 1;
});
