import { defineConfig } from "vite";

// The built page is kept in the Python package, so running the console needs no Node.
export default defineConfig({
  build: {
    outDir: "../src/cuas/console/static",
    emptyOutDir: true,
    chunkSizeWarningLimit: 900,
    assetsInlineLimit: 0,
  },
  server: { proxy: { "/api": { target: "http://127.0.0.1:8000", ws: true } } },
});
