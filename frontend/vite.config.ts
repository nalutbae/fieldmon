import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// FieldMon — Vite dev server.
// The FastAPI backend runs on 127.0.0.1:8710; both REST (/api) and the
// telemetry WebSocket (/ws) are proxied so the browser only ever talks to
// the dev origin (no CORS / mixed-content issues).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8710',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8710',
        ws: true,
      },
    },
  },
  preview: {
    port: 4173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8710',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8710',
        ws: true,
      },
    },
  },
})
