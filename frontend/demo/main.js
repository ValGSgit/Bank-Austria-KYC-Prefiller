import { createApp } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import Demo from './DemoPage.vue'
import SamplePicker from './SamplePicker.vue'
import CasesView from '../src/views/CasesView.vue'
import ReviewView from '../src/views/ReviewView.vue'
import { useDownload, usePages, useServer } from '../src/api.js'
import { loadSession } from '../src/session.js'
import { pageImage, recorded, specs, template } from './data.js'
import { createServer, findReading } from './server.js'
import './fonts.css'
import '../src/style.css'

const server = createServer({ recorded, template, specs })
const read = {} // case id -> { sample, names }, to find its page images
useServer(async (url, options) => {
  const res = await server(url, options)
  if (options.method === 'POST' && url === '/api/cases' && res.ok) {
    const { id, documents } = await res.clone().json()
    read[id] = { sample: findReading(recorded, options.body.getAll('files')).sample, names: documents.map((d) => d.name) }
  }
  return res
})
usePages((id, document, page) => pageImage(read[id].sample, read[id].names[document], page))

// Inside Claude, a page may only save files through this permission.
const downloads = window.claude?.use('downloads')
useDownload(async (getBlob, filename) => {
  if (!downloads) {
    const url = URL.createObjectURL(await getBlob())
    Object.assign(document.createElement('a'), { href: url, download: filename }).click()
    return
  }
  const allowed = await Promise.race([downloads, new Promise((done) => setTimeout(done, 8000, null))])
  if (!allowed) throw new Error('This view does not allow downloads. Open the page in the Claude app or on claude.ai.')
  try {
    await allowed.save({ filename, data: await getBlob() })
  } catch (e) {
    if (e.code === 'declined') return
    throw new Error(e.code === 'host_unavailable' ? 'This app cannot save files. Open the page in a browser to download.' : `The file was not saved (${e.code || e.message}).`, { cause: e })
  }
})

const router = createRouter({
  history: createMemoryHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/', name: 'cases', component: CasesView },
    { path: '/cases/:id', name: 'review', component: ReviewView, props: true },
  ],
})
await loadSession()
createApp(Demo).use(router).provide('samples', { picker: SamplePicker }).mount('#app')
