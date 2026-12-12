import react from "@vitejs/plugin-react"
import { copyFileSync, cpSync, existsSync, mkdirSync, rmSync } from "node:fs"
import { join } from "node:path"
import { defineConfig, type Plugin } from "vite"

// `vite build --mode demo` produces the GitHub Pages site: the same interface, answering API calls in
// the browser from recorded synthetic data (src/demo). Every other mode is the normal application.
const PAGES_BASE = process.env.RASD_PAGES_BASE ?? "/Ali-s-project/"

/** Assemble demo-public/ (public assets + recorded data) and add the GitHub Pages SPA fallback. */
function demoAssets(): Plugin {
  const dir = "demo-public"
  return {
    name: "rasd-demo-assets",
    config() {
      rmSync(dir, { recursive: true, force: true })
      cpSync("public", dir, { recursive: true })
      if (!existsSync("demo-data/core.json.gz")) throw new Error("demo-data/ is missing: run backend/scripts/export_demo.py")
      mkdirSync(join(dir, "demo-data"), { recursive: true })
      cpSync("demo-data", join(dir, "demo-data"), { recursive: true })
    },
    closeBundle() {
      // GitHub Pages has no SPA routing; serving index.html as the 404 page makes deep links work.
      if (existsSync("dist-demo/index.html")) copyFileSync("dist-demo/index.html", "dist-demo/404.html")
    },
  }
}

export default defineConfig(({ mode }) => {
  const demo = mode === "demo"
  return {
    plugins: [react(), ...(demo ? [demoAssets()] : [])],
    base: demo ? PAGES_BASE : "/",
    publicDir: demo ? "demo-public" : "public",
    server: {
      port: 5173,
      // Dev-only proxy so the SPA and API share an origin (cookies stay same-site).
      proxy: demo ? undefined : { "/api": { target: "http://localhost:8000", changeOrigin: false } },
    },
    build: { sourcemap: false, chunkSizeWarningLimit: 900, outDir: demo ? "dist-demo" : "dist" },
  }
})
