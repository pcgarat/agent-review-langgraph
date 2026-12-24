import path from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const web = process.env.PANEL_WEB_URL ?? 'http://localhost:8090'

// Las horas de los tests no dependen de la máquina: `runLabel` formatea en hora local.
if (process.env.VITEST) process.env.TZ = 'UTC'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, 'src') },
  },
  server: {
    port: 5174,
    strictPort: true,
    fs: {
      allow: [path.resolve(import.meta.dirname, '..')],
    },
    proxy: {
      '/api': { target: web, changeOrigin: false },
      '/config': { target: web, changeOrigin: false },
      '/healthz': { target: web, changeOrigin: false },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
  },
})
