import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const apiTarget = process.env.TAMIL_DUB_API_TARGET ?? 'http://127.0.0.1:8000'
const proxy = { '/api': { target: apiTarget, changeOrigin: true } }

export default defineConfig({
  plugins: [react()],
  server: { host: 'localhost', port: 5173, strictPort: true, proxy },
  preview: { host: 'localhost', port: 4173, strictPort: true, proxy },
  test: { environment: 'jsdom', include: ['tests/**/*.test.tsx'], setupFiles: ['./tests/setup.ts'] },
})
