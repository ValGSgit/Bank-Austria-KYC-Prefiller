// Builds the demo as ONE html file: `npm run build:demo` writes dist-demo/index.html.
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const singleFile = {
  name: 'single-file',
  enforce: 'post',
  generateBundle(_, bundle) {
    const page = bundle['index.html']
    for (const [name, file] of Object.entries(bundle)) {
      if (file === page) continue
      const code = String(file.code ?? file.source)
      const [tag, inline] = file.type === 'chunk'
        ? [/<script[^>]*src="[^"]*"[^>]*><\/script>/, `<script type="module">${code.replaceAll('</script', '<\\/script')}</script>`]
        : [/<link rel="stylesheet"[^>]*>/, `<style>${code}</style>`]
      if (!tag.test(page.source)) throw new Error(`${name} has no place in the page`)
      page.source = page.source.replace(tag, () => inline)
      delete bundle[name]
    }
  },
}

export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)),
  plugins: [vue(), singleFile],
  build: { outDir: '../dist-demo', emptyOutDir: true, assetsInlineLimit: 100_000_000, modulePreload: false },
})
