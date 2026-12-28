import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// This file runs in Node, but the app's tsconfig has no node types (nothing in
// src/ should reach for them). One declaration is cheaper than pulling @types/node
// into the frontend for a single environment read.
declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      // In development the API runs on the host (or is port-forwarded from Compose).
      // VITE_API_TARGET points this elsewhere, which the /verify skill uses to run
      // a throwaway API on its own port: on 8000 it would silently proxy to the
      // household stack whenever that is up, and "verifying" would read the
      // household's database instead of the checked-out change.
      "/api": {
        target: process.env.VITE_API_TARGET ?? "http://localhost:8000",
        changeOrigin: false,
      },
    },
  },
  build: {
    sourcemap: false,
  },
  test: {
    environment: "jsdom",
    globals: false,
    // Runs before the jsdom environment, so it can refuse an old Node while a
    // readable error is still possible; see the file for why that matters.
    globalSetup: ["./src/test/node-floor.ts"],
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    // The app's own stylesheets are loaded, not stubbed: src/test/theme.test.ts reads
    // them raw to check that every shade is defined and no raw hex slips in.
    css: { include: [/\/src\/.+\.css/] },
  },
});
