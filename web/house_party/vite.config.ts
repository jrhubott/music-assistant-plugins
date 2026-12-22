import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const path = (relative: string) =>
  fileURLToPath(new URL(relative, import.meta.url));

export default defineConfig({
  // the server may sit below a path of a proxy
  base: "./",
  plugins: [vue(), tailwindcss()],
  resolve: { alias: { "@": path("./src") } },
  build: {
    // committed, so that installing the plugin takes no build tools
    outDir: path("../../providers/house_party/web"),
    emptyOutDir: true,
    license: { fileName: "licenses.md" },
    // the browsers of older TVs
    cssTarget: ["chrome92", "edge111", "firefox114", "safari16.4", "ios16.4"],
  },
  test: { environment: "jsdom" },
});
