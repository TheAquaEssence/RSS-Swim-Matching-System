/// <reference types="vitest/config" />
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, type Plugin } from "vite";

const outDir = fileURLToPath(new URL("../frontend/pilot/", import.meta.url));

// React's production build links minified errors to its website. The app never
// loads remote URLs, and test_offline_assets rejects remote URLs in served JS,
// so keep the error code and drop the scheme.
function stripRemoteErrorLinks(): Plugin {
  return {
    name: "aqua-strip-remote-error-links",
    renderChunk(code) {
      return code.replaceAll("https://react.dev/errors/", "react.dev/errors/");
    },
    // Keep Tailwind's license banner but drop its homepage URL from served CSS.
    generateBundle(_options, bundle) {
      // Ship the licenses of the third-party code in the bundle beside it.
      // react, react-dom and scheduler share one MIT license text.
      for (const [name, pkg] of [["LICENSE-react.txt", "react"], ["LICENSE-tailwindcss.txt", "tailwindcss"]]) {
        const source = readFileSync(fileURLToPath(new URL(`./node_modules/${pkg}/LICENSE`, import.meta.url)), "utf8");
        this.emitFile({ type: "asset", fileName: `vendor/${name}`, source });
      }
      for (const asset of Object.values(bundle)) {
        if (asset.type === "asset" && asset.fileName.endsWith(".css") && typeof asset.source === "string") {
          asset.source = asset.source.replace(" | https://tailwindcss.com", "");
        }
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), stripRemoteErrorLinks()],
  // Served by FastAPI from /pilot/, under script-src 'self'.
  base: "./",
  build: {
    outDir,
    emptyOutDir: true,
    target: "chrome140",
    sourcemap: false,
    modulePreload: false,
    rollupOptions: {
      input: fileURLToPath(new URL("./src/main.tsx", import.meta.url)),
      output: {
        format: "es",
        entryFileNames: "instructor-editor.js",
        chunkFileNames: "[name].js",
        // Third-party code goes under vendor/, which test_offline_assets audits
        // through THIRD_PARTY_NOTICES.md rather than the first-party URL scan.
        manualChunks(moduleId: string) {
          return moduleId.includes("/node_modules/") ? "vendor/react" : undefined;
        },
        assetFileNames: "instructor-editor[extname]",
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./tests/setup.ts"],
    css: false,
  },
});
