/// <reference types="vitest/config" />
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const BACKEND = process.env.PIPELENS_BACKEND ?? 'http://127.0.0.1:8000'
const TOKEN_FILE = resolve(import.meta.dirname, '../data/token')

// The backend writes a random token to data/token.
// The proxy adds it to every /api request, so it never reaches browser JS.
// Read on each request: the backend may create or rotate it after Vite starts.
function token(): string | undefined {
  return existsSync(TOKEN_FILE) ? readFileSync(TOKEN_FILE, 'utf8').trim() : undefined
}

export default defineConfig({
  plugins: [react()],
  // The manifest says which files a page loads first: scripts/check-size.mjs reads it.
  build: { manifest: true, chunkSizeWarningLimit: 1600 },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: BACKEND,
        ws: true,
        configure: (proxy) => {
          const add = (req: { setHeader: (k: string, v: string) => void }) => {
            const t = token()
            if (t) req.setHeader('X-Pipelens-Token', t)
          }
          proxy.on('proxyReq', add)
          proxy.on('proxyReqWs', add)
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/shared/test/setup.ts'],
  },
})
