import { defineConfig } from "vite";

// In development the page runs on Vite's server and /api goes to the FastAPI app.
export default defineConfig({
  server: { proxy: { "/api": "http://localhost:8000" } },
});
