// The demo page repeats the review rules in the browser. Every answer must be the one the real
// service gave to the same request (backend/scripts/record_demo.py).
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { test } from 'node:test'
import { createServer } from '../demo/server.js'

const load = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'))
const recorded = load('../demo/recorded/readings.json')
const template = load('../demo/recorded/template.json')
const specs = load('../../backend/app/config/private_customer_v1.json').fields
const server = () => createServer({ recorded, template, specs })

function plain(value) {
  if (Array.isArray(value)) return value.map(plain)
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).filter(([k]) => k !== 'at' && k !== 'seal').map(([k, v]) => [k, plain(v)]))
  return value
}

function upload(send, files) {
  const form = new FormData()
  for (const f of files) form.append('files', new File([new Uint8Array(f.size)], f.name))
  form.append('customer_type', 'New private customer')
  return send('/api/cases', { method: 'POST', body: form })
}

for (const { sample, steps } of load('./transcript.json')) {
  test(`demo answers like the service: ${sample}`, async () => {
    const send = server()
    const all = recorded.readings.find((r) => r.sample === sample) // the full set comes first
    assert.equal((await upload(send, all.files)).status, 201)
    for (const s of steps) {
      const what = `${s.method} ${s.path} ${JSON.stringify(s.body)}`
      const res = await send(`/api${s.path}`, { method: s.method, body: s.body ? JSON.stringify(s.body) : undefined })
      assert.equal(res.status, s.status, what)
      if (s.answer === null) {
        const bytes = new Uint8Array(await res.arrayBuffer())
        if (process.env.KEEP_DOCX) writeFileSync(`${process.env.KEEP_DOCX}/${sample}.docx`, bytes)
        assert.deepEqual([...bytes.slice(0, 4)], [0x50, 0x4b, 3, 4], what)
      } else if (typeof s.answer === 'string') {
        assert.equal((await res.text()).replace('\ufeff', ''), s.answer, what)
      } else assert.deepEqual(plain(await res.json()), s.answer, what)
    }
  })
}

test('demo refuses what the service refused, and files it has no reading for', async () => {
  const send = server()
  const locked = recorded.readings.find((r) => r.sample === 'locked')
  assert.match((await (await upload(send, locked.files)).json()).detail.message, /password-protected/)
  const own = await upload(send, [{ name: 'my-passport.jpg', size: 1000 }])
  assert.equal(own.status, 422)
  assert.match((await own.json()).detail, /cannot read new files/)
})
