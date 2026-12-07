import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// В продакшене админка раздаётся по адресу /admin/ на том же домене, что и магазин.
export default defineConfig(({ command }) => ({
  base: command === "build" ? "/admin/" : "/",
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173 },
}));
