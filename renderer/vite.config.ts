import { defineConfig } from "vitest/config";

export default defineConfig({
  publicDir: "public",
  envPrefix: [],
  build: {
    assetsInlineLimit: 0,
    license: { fileName: "renderer-licenses.md" },
    // The authenticated host snapshots exactly these files and index.html on launch.
    rolldownOptions: {
      // Radix marks its modules "use client", which has no effect in a browser bundle.
      onLog: (level, log, report) => {
        if (log.code !== "MODULE_LEVEL_DIRECTIVE") report(level, log);
      },
      output: {
        entryFileNames: "assets/renderer.js",
        assetFileNames: "assets/renderer[extname]",
      },
    },
  },
  test: { environment: "jsdom" },
});
