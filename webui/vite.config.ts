import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  build: { outDir: '../src/gevanni/server/webui', emptyOutDir: true },
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false } },
  },
  // Tests read a stylesheet's text through `?raw`; the stylesheets the screens import stay out of the tests.
  test: { environment: 'jsdom', setupFiles: ['src/testSetup.ts'], css: { include: [/\.css\?raw$/] } },
})
