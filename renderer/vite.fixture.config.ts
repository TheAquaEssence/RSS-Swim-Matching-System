import { mergeConfig } from "vitest/config";
import base from "./vite.config";

// Synthetic browser-test bundle. It uses the production file names, stays out of
// renderer/dist and is never packaged.
export default mergeConfig(base, {
  root: "fixture",
  publicDir: "../public",
  build: { outDir: "../../.dist/renderer-fixture", emptyOutDir: true },
});
