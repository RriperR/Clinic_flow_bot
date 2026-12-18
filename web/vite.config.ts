import { defineConfig } from 'vite'

export default defineConfig({
  cacheDir: '/tmp/clinic-vite',
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: 'http://web:8148', changeOrigin: false } },
  },
})
