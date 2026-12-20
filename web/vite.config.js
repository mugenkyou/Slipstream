import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Served by the Python backend at /app2 (built into dist/). In dev: `npm run dev` proxies the API.
export default defineConfig({
  base: "/app2/",
  plugins: [react()],
  build: { outDir: "dist", chunkSizeWarningLimit: 2500 },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8080", "/brand": "http://127.0.0.1:8080" } },
});
