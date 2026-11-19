import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// base "./" = relative Pfade, damit der fertige Ordner auch von Python aus laeuft.
// outDir "fertig" = dort landet die gebaute Oberflaeche (wird mit ins Repo gelegt,
// damit man sie auch OHNE Node.js starten kann).
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "fertig", emptyOutDir: true, chunkSizeWarningLimit: 1200 },
  server: { port: 5173, open: true },
});
