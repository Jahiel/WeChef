import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Dev: `npm run dev` proxies the API and fonts to `wechef serve`.
// Build: the bundle lands in the Python package, served by FastAPI.
const backend = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  build: { outDir: '../src/wechef/web/dist', emptyOutDir: true },
  server: { proxy: { '/api': backend, '/fonts': backend } },
  test: { include: ['src/**/*.test.{ts,tsx}'] },
})
