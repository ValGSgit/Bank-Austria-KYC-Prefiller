// Client-side checks that mirror backend/app/inputs.py and backend/app/uploads.py.
// They give instant feedback; the API still validates everything.

const FORMATS = {
  date: [/^\d{2}\.\d{2}\.\d{4}$/, 'Use the format DD.MM.YYYY.'],
  id_document: [/^[A-Z0-9]{6,12}$/, 'Use 6 to 12 capital letters or digits, no spaces.'],
  yes_no: [/^(Yes|No)$/i, 'Answer Yes or No.'],
  name: [/^[\p{L}\p{M}' .,\u2019-]+$/u, 'Use letters, spaces, apostrophes, hyphens and dots only.'],
}

function realDate(v) {
  const [d, m, y] = v.split('.').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d))
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d
}

// Same cleaning as the API: hidden characters removed, whitespace collapsed.
export const cleanText = (raw) => raw.normalize('NFC').replace(/[\t\n\r]/g, ' ').replace(/[\p{Cc}\p{Cf}]/gu, '').replace(/\s+/g, ' ').trim()

export function checkFormat(field, raw) {
  const value = cleanText(raw)
  if (!value) return ''
  if (field.max_length && value.length > field.max_length) return `Too long: at most ${field.max_length} characters.`
  const rule = FORMATS[field.format]
  if (!rule) return ''
  const candidate = field.format === 'id_document' ? value.toUpperCase().replace(/ /g, '') : value
  if (!rule[0].test(candidate)) return rule[1]
  if (field.format === 'date' && !realDate(value)) return 'This date does not exist.'
  return ''
}

const SIGNATURES = [
  { kind: 'pdf', bytes: [0x25, 0x50, 0x44, 0x46, 0x2d] },
  { kind: 'png', bytes: [0x89, 0x50, 0x4e, 0x47] },
  { kind: 'jpeg', bytes: [0xff, 0xd8, 0xff] },
]

const EXTENSIONS = { pdf: ['.pdf'], png: ['.png'], jpeg: ['.jpg', '.jpeg'] }

async function sniff(file) {
  const head = new Uint8Array(await file.slice(0, 8).arrayBuffer())
  const hit = SIGNATURES.find((s) => s.bytes.every((b, i) => head[i] === b))
  return hit ? hit.kind : 'other'
}

/** Returns one { file, problem } per file; problem is '' when the file looks acceptable. */
export async function checkFiles(files, limits) {
  const maxBytes = limits?.max_file_bytes ?? 10 * 1024 * 1024
  const results = []
  for (const file of files) {
    const ext = (file.name.match(/\.[^.]+$/)?.[0] || '').toLowerCase()
    let problem = ''
    if (file.size === 0) problem = 'The file is empty.'
    else if (file.size > maxBytes) problem = `Larger than ${Math.round(maxBytes / 1024 / 1024)} MB.`
    else {
      const kind = await sniff(file)
      if (kind === 'other' && ext !== '.txt') problem = 'Not a supported document. Use PDF, JPEG or PNG.'
      else if (kind !== 'other' && !EXTENSIONS[kind].includes(ext)) problem = `The content is ${kind.toUpperCase()}, but the name does not end in ${EXTENSIONS[kind][0]}.`
    }
    results.push({ file, problem })
  }
  const total = files.reduce((n, f) => n + f.size, 0)
  if (limits?.max_request_bytes && total > limits.max_request_bytes * 0.99) {
    results.forEach((r) => { r.problem ||= `All documents together are larger than ${Math.round(limits.max_request_bytes / 1024 / 1024)} MB.` })
  }
  if (limits?.max_files && files.length > limits.max_files) {
    results.forEach((r, i) => { if (i >= limits.max_files) r.problem = `Only ${limits.max_files} documents per case.` })
  }
  return results
}
