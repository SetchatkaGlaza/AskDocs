import { defineConfig } from "vite";

// Виджет для сайтов клиента: один файл widget.js (IIFE), без зависимостей, стили внутри Shadow DOM.
export default defineConfig({
  publicDir: false,
  build: {
    outDir: "../backend/app/web",
    emptyOutDir: false,
    target: "es2019",
    minify: "esbuild",
    lib: {
      entry: "src/widget/widget.ts",
      name: "AskDocsWidget",
      formats: ["iife"],
      fileName: () => "widget.js",
    },
  },
});
