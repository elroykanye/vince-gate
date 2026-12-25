import path from "node:path";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "./src") } },
  build: {
    outDir: "../assets/dashboard/browser",
    emptyOutDir: true,
    assetsDir: "",
    license: { fileName: "licenses.md" },
    rollupOptions: {
      output: {
        entryFileNames: "main-[hash].js",
        chunkFileNames: "chunk-[hash].js",
        assetFileNames: "styles-[hash][extname]",
      },
    },
  },
});
