export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

function messageFrom(body, status) {
  const d = body?.detail
  if (typeof d === 'string') return d
  if (d?.message) return d.message
  if (Array.isArray(d)) return 'Some input was not accepted. Check the values and try again.'
  return `Request failed (${status})`
}

// The demo page (demo/) replaces this with a stand-in server inside the browser.
let send = (path, options) => fetch(path, options)
export const useServer = (server) => { send = server }

async function call(path, options = {}) {
  let res
  try {
    // X-KYC proves the request comes from this page; other websites cannot send it.
    res = await send(`/api${path}`, { credentials: 'same-origin', ...options, headers: { 'X-KYC': '1', ...options.headers } })
  } catch {
    throw new ApiError('The service cannot be reached. Check that the API is running.', 0)
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new ApiError(messageFrom(body, res.status), res.status, body?.detail)
  }
  return res
}

const request = async (path, options) => (await call(path, options)).json()

// Fetched here instead of linked, so an ended session shows a message and not a page of code.
async function download(path, name) {
  const url = URL.createObjectURL(await (await call(path)).blob())
  const link = Object.assign(document.createElement('a'), { href: url, download: name })
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
let save = download
export const useDownload = (fn) => { save = (path, name) => fn(async () => (await call(path)).blob(), name) }

const json = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

const enc = encodeURIComponent

let pageUrl = (id, doc, page) => `/api/cases/${enc(id)}/documents/${doc}/pages/${page}`
export const usePages = (fn) => { pageUrl = fn }

export const api = {
  session: () => request('/session'),
  signInMethod: () => request('/session/method'),
  ssoUrl: (target) => `/api/session/sso?target=${enc(target)}`,
  signIn: (user, password) => request('/session', json('POST', { user, password })),
  signOut: () => request('/session', { method: 'DELETE' }),
  pageUrl: (id, doc, page) => pageUrl(id, doc, page),
  limits: () => request('/limits'),
  listCases: () => request('/cases'),
  getCase: (id) => request(`/cases/${enc(id)}`),
  createCase: (files, customerType) => {
    const form = new FormData()
    for (const f of files) form.append('files', f)
    form.append('customer_type', customerType)
    return request('/cases', { method: 'POST', body: form })
  },
  editField: (id, field, value) => request(`/cases/${enc(id)}/fields/${enc(field)}`, json('PATCH', { value })),
  checkField: (id, field) => request(`/cases/${enc(id)}/fields/${enc(field)}`, json('PATCH', { checked: true })),
  approve: (id) => request(`/cases/${enc(id)}/approve`, { method: 'POST' }),
  exportWord: (id) => save(`/cases/${enc(id)}/export.docx`, `${id}.docx`),
  exportPdf: (id) => save(`/cases/${enc(id)}/export.pdf`, `${id}.pdf`),
  exportCsv: (id) => save(`/cases/${enc(id)}/export.csv`, `${id}.csv`),
  exportJson: (id) => save(`/cases/${enc(id)}/export`, `${id}.json`),
}
