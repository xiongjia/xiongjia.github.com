import { defineConfig } from "vite";

// The prototype runs locally only: base "/" and no extra plugins. The generated
// wasm module and the copied icons live under public/, so Vite serves them
// as-is in dev and copies them into dist/ on build.
export default defineConfig({
  base: "/",
  server: { port: 3000 },
  build: { target: "esnext" },
});
