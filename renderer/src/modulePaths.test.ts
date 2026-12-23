// @vitest-environment node
import { readdirSync } from "node:fs";
import { expect, test } from "vitest";

test("extensionless renderer imports are unambiguous on Windows", () => {
  for (const root of ["src", "fixture"]) {
    const seen = new Map<string, string>();
    for (const file of readdirSync(root, { recursive: true, encoding: "utf8" })) {
      if (!/\.[cm]?[jt]sx?$/i.test(file)) continue;
      const stem = file.slice(0, file.lastIndexOf(".")).toLowerCase();
      expect(seen.get(stem), `${root}/${file} shares a module name with ${seen.get(stem)}`).toBeUndefined();
      seen.set(stem, file);
    }
  }
});
