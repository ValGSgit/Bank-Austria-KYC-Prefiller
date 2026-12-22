import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  // Keep fonts as files: the page's Content-Security-Policy refuses data: fonts.
  build: { assetsInlineLimit: 0 },
  server: {
    proxy: { '/api': 'http://localhost:8000' },
  },
})
