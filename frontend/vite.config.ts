import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { secFixtures } from "./fixtures/plugin";

export default defineConfig(({ mode }) => {
  const fixtures = mode === "fixtures" || mode === "fixtures-setup";
  return {
    plugins: [react(), tailwindcss(), ...(fixtures ? [secFixtures(mode === "fixtures")] : [])],
    resolve: { alias: { "@": new URL("./src", import.meta.url).pathname } },
    build: { outDir: "../src/fundterm/web/dist", emptyOutDir: true },
    server: { proxy: fixtures ? undefined : { "/api": "http://127.0.0.1:8000" } },
  };
});
