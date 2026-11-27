import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: `npm run dev` proxyt die API auf das Gateway (docker compose: Port ueber Caddy).
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": "http://localhost:80", "/healthz": "http://localhost:80" } },
});
