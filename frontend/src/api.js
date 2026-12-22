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

async function request(path, options = {}) {
  let res
  try {
    // X-KYC proves the request comes from this page; other websites cannot send it.
    res = await fetch(`/api${path}`, { credentials: 'same-origin', ...options, headers: { 'X-KYC': '1', ...options.headers } })
  } catch {
    throw new ApiError('The service cannot be reached. Check that the API is running.', 0)
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(messageFrom(body, res.status), res.status, body?.detail)
  return body
}

const json = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

const enc = encodeURIComponent

export const api = {
  session: () => request('/session'),
  signIn: (user, password) => request('/session', json('POST', { user, password })),
  signOut: () => request('/session', { method: 'DELETE' }),
  pageUrl: (id, doc, page) => `/api/cases/${enc(id)}/documents/${doc}/pages/${page}`,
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
  exportUrl: (id) => `/api/cases/${enc(id)}/export`,
  exportDocxUrl: (id) => `/api/cases/${enc(id)}/export.docx`,
  exportCsvUrl: (id) => `/api/cases/${enc(id)}/export.csv`,
}
