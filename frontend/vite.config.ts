import path from "path"
import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"

// Vendor libraries change rarely, so they get their own long-cached chunks
const VENDOR_CHUNKS: Record<string, string[]> = {
  react: ["react", "react-dom", "react-router", "react-router-dom", "scheduler"],
  supabase: ["@supabase"],
  motion: ["framer-motion", "motion-dom", "motion-utils"],
  radix: ["radix-ui", "@radix-ui"],
  icons: ["lucide-react"],
}

function vendorChunk(id: string): string | undefined {
  if (!id.includes("node_modules")) return undefined
  const modulePath = id.split("node_modules/").pop() ?? ""
  for (const [chunk, packages] of Object.entries(VENDOR_CHUNKS)) {
    if (packages.some((name) => modulePath === name || modulePath.startsWith(`${name}/`))) return chunk
  }
  return undefined
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    tailwindcss()
  ],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: vendorChunk,
      },
    },
  },
})
