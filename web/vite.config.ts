import { defineConfig } from "vite";
import basicSsl from "@vitejs/plugin-basic-ssl";

// base "./" so the built site works from any subpath (GitHub Pages project sites,
// Cloudflare Pages previews) without configuration.
// `npm run dev:https` serves over self-signed HTTPS for LAN phone testing —
// getUserMedia requires a secure context everywhere except localhost (spec 9.3).
export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: mode === "https" ? [basicSsl()] : [],
  server: { host: true },
}));
