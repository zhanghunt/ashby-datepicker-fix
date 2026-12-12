import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// base: "./" keeps asset paths relative, so the built site works from any folder or GitHub Pages path.
export default defineConfig({
  plugins: [react()],
  base: "./",
});
