import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API = "http://127.0.0.1:8000";
const apiPaths = ["/account", "/accuracy", "/alerts", "/auth", "/autopilot", "/brief", "/compare", "/crash-test-results",
  "/db-check", "/delta", "/demo", "/drift", "/evidence", "/explain", "/health", "/label", "/market-data",
  "/marketplace", "/portfolio", "/portfolios", "/positions", "/provider", "/risk-cards", "/risk-desk", "/rules",
  "/scenarios", "/status", "/strategies", "/subscribers", "/subscriptions", "/survey", "/wording",
  "/docs", "/openapi.json"];

export default defineConfig({
  plugins: [react()],
  base: "/app/",
  build: { outDir: "../frontend", emptyOutDir: true },
  server: { proxy: Object.fromEntries(apiPaths.map(p => [p, API])) },
});
