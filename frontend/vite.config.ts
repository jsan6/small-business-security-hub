import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// The frontend calls the API at /api on its own origin, and Vite forwards
// those requests to FastAPI. Keeping one origin makes the session cookie
// first-party, so browsers send it without any third-party cookie rules.
const apiProxy = {
  '/api': {
    target: process.env.API_PROXY_TARGET ?? 'http://127.0.0.1:8000',
    changeOrigin: true,
    // Pass the browser's address in X-Forwarded-For. Uvicorn trusts that
    // header only from 127.0.0.1, so the API logs and rate-limits by the real
    // client instead of treating every request as coming from the proxy.
    xfwd: true,
    rewrite: (path: string) => path.replace(/^\/api/, ''),
  },
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // The help pages are in docs/help. Nothing else outside this folder: the database is next door.
    fs: { allow: ['.', '../docs/help'] },
    proxy: apiProxy,
  },
  preview: {
    proxy: apiProxy,
  },
})
