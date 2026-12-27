import { defineConfig } from "vitest/config";

const backendTarget = "http://localhost:8000";

export default defineConfig({
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": { target: backendTarget, changeOrigin: false },
      "/uploads": { target: backendTarget, changeOrigin: false },
    },
  },
  preview: {
    host: "0.0.0.0",
    port: 4173,
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
