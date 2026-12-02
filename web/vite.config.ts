import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Em desenvolvimento o Vite (5173) repassa /api para o backend FastAPI (8765).
// Em produção o próprio FastAPI serve web/dist (python -m analisegrafica app).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8765" } },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 500 },
});
