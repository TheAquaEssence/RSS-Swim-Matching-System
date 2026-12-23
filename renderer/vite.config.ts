import { defineConfig } from "vitest/config";

export default defineConfig({
  publicDir: false,
  envPrefix: [],
  build: {
    assetsInlineLimit: 0,
    // The authenticated host snapshots exactly these files and index.html on launch.
    rolldownOptions: {
      output: {
        entryFileNames: "assets/renderer.js",
        assetFileNames: "assets/renderer[extname]",
      },
    },
  },
  test: { environment: "jsdom" },
});
