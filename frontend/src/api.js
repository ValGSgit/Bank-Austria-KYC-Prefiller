async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, options)
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : detail?.message || `Request failed (${res.status})`)
  }
  return body
}

const json = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

export const api = {
  listCases: () => request('/cases'),
  getCase: (id) => request(`/cases/${id}`),
  createCase: (files, customerType) => {
    const form = new FormData()
    for (const f of files) form.append('files', f)
    form.append('customer_type', customerType)
    return request('/cases', { method: 'POST', body: form })
  },
  editField: (id, field, value) => request(`/cases/${id}/fields/${field}`, json('PATCH', { value })),
  checkField: (id, field) => request(`/cases/${id}/fields/${field}`, json('PATCH', { checked: true })),
  approve: (id) => request(`/cases/${id}/approve`, { method: 'POST' }),
  exportUrl: (id) => `/api/cases/${id}/export`,
}
