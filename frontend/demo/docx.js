// Fills the Word template in the browser: new text in document.xml, every other part copied unchanged.
const CRC = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let i = 0; i < 8; i++) n = n & 1 ? (n >>> 1) ^ 0xedb88320 : n >>> 1
  return n
})
const crc32 = (bytes) => ~bytes.reduce((c, b) => CRC[(c ^ b) & 255] ^ (c >>> 8), -1) >>> 0
const xml = (s) => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')

// [size in bytes, value] pairs, little endian, as the ZIP format wants them
function record(...pairs) {
  const view = new DataView(new ArrayBuffer(pairs.reduce((n, [size]) => n + size, 0)))
  let at = 0
  for (const [size, value] of pairs) {
    if (size === 2) view.setUint16(at, value, true)
    else view.setUint32(at, value, true)
    at += size
  }
  return new Uint8Array(view.buffer)
}

export function fillTemplate(template, values) {
  const text = new TextEncoder()
  const document = text.encode(template.document.replace(/\{\{\s*([a-z_]+)\s*\}\}/g, (_, key) => xml(values[key] ?? '')))
  const parts = [
    ...template.parts.map((p) => ({ ...p, method: 8, data: Uint8Array.from(atob(p.deflated), (c) => c.charCodeAt(0)) })),
    { name: 'word/document.xml', crc: crc32(document), size: document.length, method: 0, data: document },
  ]
  const files = [], index = []
  let offset = 0
  for (const p of parts) {
    const name = text.encode(p.name)
    // version, flags, method, time, date (1 Jan 1980), checksum, packed size, size, name length, extra length
    const about = [[2, 20], [2, 0x0800], [2, p.method], [2, 0], [2, 33], [4, p.crc], [4, p.data.length], [4, p.size], [2, name.length], [2, 0]]
    const head = record([4, 0x04034b50], ...about)
    index.push(record([4, 0x02014b50], [2, 20], ...about, [2, 0], [2, 0], [2, 0], [4, 0], [4, offset]), name)
    files.push(head, name, p.data)
    offset += head.length + name.length + p.data.length
  }
  const size = index.reduce((n, b) => n + b.length, 0)
  const end = record([4, 0x06054b50], [2, 0], [2, 0], [2, parts.length], [2, parts.length], [4, size], [4, offset], [2, 0])
  const all = [...files, ...index, end]
  const out = new Uint8Array(all.reduce((n, b) => n + b.length, 0))
  all.reduce((at, b) => (out.set(b, at), at + b.length), 0)
  return out
}
