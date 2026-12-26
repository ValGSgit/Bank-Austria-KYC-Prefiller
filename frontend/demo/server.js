// The review half of the API, inside the browser, for the demo page.
//
// Reading documents is NOT done here: the cases come from recorded/readings.json,
// written by the real service (backend/scripts/record_demo.py). What happens next
// (edit, confirm, approve, export) repeats the rules of backend/app/review.py and routes/, and
// test/demo.test.js compares every answer with the service's own.
import { checkFormat, cleanText } from '../src/validation.js'
import { fillTemplate } from './docx.js'

const USER = 'Sample User'
const ONLY_SAMPLES = 'This demo page cannot read new files: the reading service does not run here. Choose one of the samples above.'

class Refused extends Error {
  constructor(status, detail) { super('refused'); this.status = status; this.detail = detail }
}
const refuse = (status, detail) => { throw new Refused(status, detail) }
const answer = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
const copy = (data) => JSON.parse(JSON.stringify(data))
const isOpen = (f) => f.status === 'flagged' || f.status === 'missing'
const same = (a, b) => a.length === b.length && a.every((f) => b.some((g) => f.name === g.name && f.size === g.size))
export const findReading = (recorded, files) => recorded.readings.find((r) => same(r.files, files))
const asDate = (v) => { const [d, m, y] = v.split('.').map(Number); return new Date(y, m - 1, d) }
const startOfToday = () => new Date(new Date().setHours(0, 0, 0, 0))

function validValue(spec, raw) {
  const invalid = (message) => refuse(422, { message, field: spec.id })
  let value = cleanText(raw)
  const problem = checkFormat(spec, raw)
  if (problem) invalid(problem)
  if (!value) return ''
  if (spec.format === 'yes_no') value = value[0].toUpperCase() + value.slice(1).toLowerCase()
  if (spec.format === 'id_document') value = value.toUpperCase().replaceAll(' ', '')
  if (spec.check === 'birth_date' && !(asDate(value) >= new Date(1900, 0, 1) && asDate(value) <= new Date())) invalid('A date of birth must be in the past.')
  return value
}

function setValue(field, spec, value) {
  const read = field.suggestion
  if (read && value === read.value) Object.assign(field, { source: read.source, confidence: read.confidence, method: read.method })
  else Object.assign(field, { source: null, confidence: null, method: value ? 'staff' : null })
  field.value = value
  const expired = spec.check === 'not_expired' && value && asDate(value) < startOfToday()
  field.note = expired ? 'The document has expired.' : null
  field.status = !value ? 'missing' : expired ? 'flagged' : 'edited'
}

const spreadsheetSafe = (v) => (/^[=+\-@\t\r]/.test(v) ? `'${v}` : v)
const cell = (v) => { const s = String(v); return /[;"\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s }

/** recorded: readings.json · template: template.json · specs: the questionnaire's fields */
export function createServer({ recorded, template, specs }) {
  const cases = new Map()
  const specOf = Object.fromEntries(specs.map((s) => [s.id, s]))
  const log = (c, entry) => c.audit.push({ field: null, old: null, new: null, ...entry, at: new Date().toISOString() })

  function add(reading, customerType) {
    const c = { ...copy(reading), id: `KYC-0${142 + cases.size}`, status: 'in_review', customer_type: customerType }
    for (const a of c.audit) a.at = new Date().toISOString()
    cases.set(c.id, c)
    return c
  }
  add(recorded.seed, recorded.seed.customer_type)

  function exported(c, kind) {
    if (c.status !== 'approved') refuse(409, 'Approve the case before exporting')
    log(c, { actor: USER, action: 'exported', new: kind })
  }

  const routes = [
    ['GET', /^\/session$/, () => answer({ user: USER, roles: ['approver', 'auditor', 'reviewer'], mode: 'demo' })],
    ['GET', /^\/limits$/, () => answer(recorded.limits)],
    ['GET', /^\/cases$/, () => answer([...cases.values()].reverse().map((c) => ({
      id: c.id, customer_type: c.customer_type, documents: c.documents.length, status: c.status,
      flagged: c.fields.filter((f) => f.status === 'flagged').length, missing: c.fields.filter((f) => f.status === 'missing').length,
      delete_on: null, // sample data, no deletion period
    })))],
    ['POST', /^\/cases$/, (_, form) => {
      const files = form.getAll('files')
      const hit = findReading(recorded, files)
      if (!hit) refuse(422, ONLY_SAMPLES)
      if (hit.answer) return answer(hit.answer, hit.status)
      return answer(add(hit.case, form.get('customer_type')), 201)
    }],
    ['GET', /^\/cases\/([^/]+)$/, (c) => answer(c)],
    ['PATCH', /^\/cases\/([^/]+)\/fields\/([^/]+)$/, (c, body, fieldId) => {
      if (c.status === 'approved') refuse(409, 'Case is approved and locked')
      const field = c.fields.find((f) => f.id === fieldId)
      if (!field) refuse(404, 'Field not found')
      const spec = specOf[fieldId]
      if (typeof body.value === 'string') {
        const value = validValue(spec, body.value)
        if (value !== field.value) {
          log(c, { actor: USER, action: 'edited', field: fieldId, old: field.value, new: value })
          setValue(field, spec, value)
        }
      } else if (body.checked && field.status === 'flagged') {
        validValue(spec, field.value)
        log(c, { actor: USER, action: 'checked', field: fieldId, new: field.value })
        field.status = 'checked'
      }
      return answer(c)
    }],
    ['POST', /^\/cases\/([^/]+)\/approve$/, (c) => {
      if (c.status === 'approved') refuse(409, 'Case is already approved')
      const open = c.fields.filter(isOpen)
      if (open.length) refuse(409, { message: 'Resolve all open fields first', fields: open.map((f) => f.id) })
      c.status = 'approved'
      log(c, { actor: USER, action: 'approved' })
      return answer(c)
    }],
    ['GET', /^\/cases\/([^/]+)\/export$/, (c) => {
      exported(c, 'JSON')
      const map = (fn) => Object.fromEntries(c.fields.map((f) => [f.id, fn(f)]))
      return answer({
        case: c.id, questionnaire: map((f) => f.value),
        origins: map((f) => ({ method: f.method, status: f.status, source: f.source })), audit: c.audit,
      })
    }],
    ['GET', /^\/cases\/([^/]+)\/export\.csv$/, (c) => {
      exported(c, 'CSV')
      const rows = c.fields.map((f) => [f.id, f.label, spreadsheetSafe(f.value), f.method === 'staff' ? 'staff' : 'document',
        spreadsheetSafe(f.source?.document ?? ''), f.source?.page ?? '', f.source?.line ?? ''])
      const text = [['field', 'label', 'value', 'origin', 'source document', 'page', 'line'], ...rows].map((r) => `${r.map(cell).join(';')}\r\n`).join('')
      return new Response(`\ufeff${text}`, { headers: { 'Content-Type': 'text/csv; charset=utf-8' } })
    }],
    ['GET', /^\/cases\/([^/]+)\/export\.docx$/, (c) => {
      exported(c, 'Word')
      const approval = c.audit.findLast((a) => a.action === 'approved')
      const [y, m, d] = approval.at.slice(0, 10).split('-')
      const bytes = fillTemplate(template, {
        ...Object.fromEntries(c.fields.map((f) => [f.id, f.value])),
        case_id: c.id, customer_type: c.customer_type, approved_by: approval.actor, approved_on: `${d}.${m}.${y}`,
      })
      return new Response(bytes, { headers: { 'Content-Type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' } })
    }],
  ]

  return async function send(url, { method = 'GET', body } = {}) {
    const path = url.replace(/^\/api/, '')
    try {
      for (const [verb, pattern, run] of routes) {
        const hit = verb === method && path.match(pattern)
        if (!hit) continue
        if (hit.length === 1) return run(null, body)
        const found = cases.get(hit[1])
        if (!found) refuse(404, 'Case not found')
        return run(found, typeof body === 'string' ? JSON.parse(body) : body, hit[2])
      }
      return answer({ detail: 'Not found' }, 404)
    } catch (e) {
      if (e instanceof Refused) return answer({ detail: e.detail }, e.status)
      throw e
    }
  }
}
