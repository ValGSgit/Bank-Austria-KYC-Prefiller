<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { api } from '../api.js'
import { checkFormat } from '../validation.js'

const props = defineProps({ id: { type: String, required: true } })

const kase = ref(null)
const error = ref('')
const fieldErrors = ref({})
const drafts = ref({}) // what staff typed, kept while a value is rejected
const selectedId = ref(null)
const activeDoc = ref(null)
const activePage = ref(1)
const showText = ref(false)
const filter = ref('all')
const view = ref('fields')
const confirming = ref(false)
const forms = ref([]) // file types the bank's form exists in

const SECTION_ORDER = ['Identity', 'Address', 'Occupation and funds', 'Risk']
const DOC_LABEL = { passport: 'Passport', meldezettel: 'Meldezettel', payslip: 'Payslip' }
const STATUS_LABEL = { auto: 'Auto-filled', flagged: 'Check', missing: 'To fill', edited: 'Edited', checked: 'Checked' }

// Where the service read a field, also after staff changed the value.
const readFrom = (f) => f?.suggestion?.source
const isOpen = (f) => f.status === 'flagged' || f.status === 'missing'

async function load() {
  try {
    kase.value = await api.getCase(props.id)
    const first = kase.value.fields.find(isOpen) || kase.value.fields[0]
    if (first) select(first)
    forms.value = (await api.limits()).forms
  } catch (e) {
    error.value = e.message
  }
}
onMounted(load)

async function run(promise, fieldId) {
  error.value = ''
  try {
    kase.value = await promise
    if (fieldId) {
      delete fieldErrors.value[fieldId]
      delete drafts.value[fieldId]
    }
    return true
  } catch (e) {
    if (e.status === 401) error.value = 'Your session has ended. Sign in again; saved values are kept.'
    else if (fieldId && e.status === 422) fieldErrors.value[fieldId] = e.message
    else error.value = e.message
    return false
  }
}

function select(field) {
  selectedId.value = field.id
  if (readFrom(field)) {
    activeDoc.value = readFrom(field).document
    activePage.value = readFrom(field).page
  }
  else if (!activeDoc.value && kase.value.documents.length) activeDoc.value = kase.value.documents[0].name
}

const approved = computed(() => kase.value?.status === 'approved')
const fields = computed(() => kase.value?.fields || [])
const selected = computed(() => fields.value.find((f) => f.id === selectedId.value))
const doc = computed(() => kase.value?.documents.find((d) => d.name === activeDoc.value))
const openFields = computed(() => fields.value.filter(isOpen))
const counts = computed(() => ({
  total: fields.value.length,
  open: openFields.value.length,
  ready: fields.value.length - openFields.value.length,
}))
const rejected = computed(() => Object.keys(fieldErrors.value).length)
const canApprove = computed(() => !approved.value && counts.value.open === 0 && !rejected.value)

const sections = computed(() => {
  const names = [...new Set([...SECTION_ORDER, ...fields.value.map((f) => f.section)])]
  const shown = fields.value.filter((f) => filter.value === 'all' || (filter.value === 'open' ? isOpen(f) : !isOpen(f)))
  return names
    .map((name) => ({ name, fields: shown.filter((f) => f.section === name), all: fields.value.filter((f) => f.section === name) }))
    .filter((s) => (view.value === 'preview' ? s.all.length : s.fields.length))
})

const filters = computed(() => [
  { id: 'all', label: 'All', count: counts.value.total },
  { id: 'open', label: 'Needs attention', count: counts.value.open },
  { id: 'done', label: 'Done', count: counts.value.ready },
])

const steps = computed(() => {
  const review = approved.value || confirming.value ? 'done' : 'current'
  const approve = approved.value ? 'done' : confirming.value ? 'current' : 'next'
  return [
    { label: 'Documents', state: 'done' },
    { label: 'Review', state: review },
    { label: 'Approve', state: approve },
  ]
})

const listNote = computed(() => {
  if (view.value === 'preview') return approved.value ? 'As exported' : 'As it will be exported. Edit in Fields.'
  if (filter.value === 'open') return counts.value.open ? `${counts.value.open} field${counts.value.open === 1 ? '' : 's'} left before approval` : ''
  if (filter.value === 'done') return `${counts.value.ready} fields ready`
  return 'Select a field to see its source'
})

const viewerNote = computed(() => {
  const f = selected.value
  if (!f) return ''
  const src = readFrom(f)
  if (!src) return `“${f.label}” is not in any document. Fill it in from the customer conversation.`
  if (src.document !== activeDoc.value) return `“${f.label}” was read from ${src.document}.`
  return f.source ? `Highlighted: where “${f.label}” comes from.` : `Highlighted: what the document says. Staff entered a different value.`
})

const activity = computed(() => {
  const label = Object.fromEntries(fields.value.map((f) => [f.id, f.label]))
  return [...(kase.value?.audit || [])].reverse().map((a) => {
    const t = new Date(a.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
    let what = a.action
    if (a.action === 'uploaded') what = `uploaded ${a.new}.`
    if (a.action === 'exported') what = `exported the case (${a.new}).`
    if (a.action === 'extracted') what = `${a.new}.`
    if (a.action === 'edited') what = a.new ? `edited ${label[a.field]}: ${a.new}` : `cleared ${label[a.field]}`
    if (a.action === 'checked') what = `confirmed ${label[a.field]}.`
    if (a.action === 'approved') what = 'approved the case.'
    return { t, who: a.actor, what }
  })
})

const edits = computed(() => (kase.value?.audit || []).filter((a) => a.action === 'edited').length)
const confirms = computed(() => (kase.value?.audit || []).filter((a) => a.action === 'checked').length)

const docIndex = computed(() => kase.value.documents.indexOf(doc.value))
const mark = computed(() => {
  const s = readFrom(selected.value)
  if (!s?.box || s.document !== activeDoc.value || s.page !== activePage.value) return null
  const pct = (n) => `${(Math.min(1, Math.max(0, n)) * 100).toFixed(2)}%`
  const [x0, y0, x1, y1] = s.box
  return { left: pct(x0 - 0.01), top: pct(y0 - 0.006), width: pct(x1 - x0 + 0.02), height: pct(y1 - y0 + 0.012) }
})

// The source line, enlarged, so single characters can be compared with the value.
const pageShape = ref(1.414) // height divided by width
const closeUp = computed(() => {
  const s = mark.value && readFrom(selected.value)
  if (!s) return null
  const x = Math.max(0, s.box[0] - 0.02)
  const y = Math.max(0, s.box[1] - 0.004)
  const w = Math.min(1 - x, s.box[2] - s.box[0] + 0.04)
  const h = Math.min(1 - y, s.box[3] - s.box[1] + 0.008)
  if (w <= 0 || h <= 0) return null
  return {
    frame: { aspectRatio: `${w / (h * pageShape.value)}` },
    image: { width: `${100 / w}%`, left: `${(-x / w) * 100}%`, transform: `translateY(${-y * 100}%)` },
  }
})

function openDoc(d) {
  activeDoc.value = d.name
  activePage.value = 1
}

function isSourceLine(line) {
  const s = readFrom(selected.value)
  return s && s.document === activeDoc.value && s.page === line.page && s.line === line.line
}

// Two documents of one type (say, two passports) are told apart by file name.
function docLabel(d) {
  const name = d.name || d.document
  const same = kase.value.documents.filter((x) => x.doc_type === d.doc_type).length
  return same > 1 || !DOC_LABEL[d.doc_type] ? name : DOC_LABEL[d.doc_type]
}

function sourceText(f) {
  if (f.method === 'staff') return f.suggestion ? `Entered by staff · the service read “${f.suggestion.value}”` : 'Entered by staff'
  if (!f.source) return f.suggestion ? `Cleared by staff · the service read “${f.suggestion.value}”` : 'Not in the documents'
  return `From ${docLabel(f.source)} · page ${f.source.page}, line ${f.source.line}`
}

async function goToOpen(after) {
  const list = rejected.value ? fields.value.filter((f) => fieldErrors.value[f.id]) : openFields.value
  if (!list.length) return
  const order = fields.value.map((f) => f.id)
  const next = list.find((f) => after && order.indexOf(f.id) > order.indexOf(after)) || list[0]
  filter.value = rejected.value ? 'all' : 'open'
  view.value = 'fields'
  select(next)
  await nextTick()
  const input = document.getElementById(`f-${next.id}`)
  if (!input) return
  // On a touch screen focus opens the keyboard: only do that when there is something to type.
  const toType = !next.value || fieldErrors.value[next.id]
  if (toType || !matchMedia('(pointer: coarse)').matches) input.focus()
  input.closest('.row').scrollIntoView({ block: 'center' })
}

function onEdit(field, event) {
  const raw = event.target.value
  drafts.value[field.id] = raw
  if (raw === field.value) {
    delete drafts.value[field.id]
    delete fieldErrors.value[field.id]
    return
  }
  const problem = checkFormat(field, raw)
  if (problem) {
    fieldErrors.value[field.id] = problem
    return
  }
  run(api.editField(props.id, field.id, raw), field.id)
}

async function onCheck(field) {
  if (await run(api.checkField(props.id, field.id), field.id) && counts.value.open) goToOpen(field.id)
}

function onApprove() {
  if (approved.value) return
  if (canApprove.value) confirming.value = true
  else goToOpen(null)
}

async function download(save) {
  error.value = ''
  try {
    await save(props.id)
    kase.value = await api.getCase(props.id) // the export is now in the audit log
  } catch (e) {
    error.value = e.status === 401 ? 'Your session has ended. Sign in again; saved values are kept.' : e.message
  }
}

async function confirmApprove() {
  if (await run(api.approve(props.id))) {
    confirming.value = false
    view.value = 'preview'
    window.scrollTo({ top: 0 }) // to the downloads
  }
}
</script>

<template>
  <main v-if="kase" class="wrap stack">
    <section class="head">
      <div class="head-text">
        <nav aria-label="Breadcrumb" class="crumbs"><RouterLink to="/">Cases</RouterLink><span>/</span><span class="mono">{{ kase.id }}</span></nav>
        <h1 class="display">{{ fields.find((f) => f.id === 'full_name')?.value || kase.id }}</h1>
        <p class="muted meta">{{ kase.customer_type }} · {{ kase.documents.length }} document{{ kase.documents.length === 1 ? '' : 's' }} · questionnaire v1 (placeholder)</p>
      </div>
      <ol class="steps" aria-label="Case progress">
        <li v-for="(s, i) in steps" :key="s.label" :class="s.state" :aria-current="s.state === 'current' ? 'step' : undefined">
          <span class="dot">{{ s.state === 'done' ? '✓' : i + 1 }}</span>
          <span class="step-label">{{ s.label }}</span>
          <span v-if="i < steps.length - 1" class="step-line" aria-hidden="true"></span>
        </li>
      </ol>
    </section>

    <p v-if="error" role="alert" class="alert alert-error">{{ error }}</p>

    <p v-for="w in kase.warnings" :key="w" class="alert alert-warn">{{ w }}</p>

    <section class="card status" aria-label="Review status">
      <div class="progress">
        <div><span class="big">{{ counts.ready }}</span> <span class="muted">of {{ counts.total }} fields ready</span></div>
        <div class="bar"><div :style="{ width: (counts.ready / counts.total) * 100 + '%' }"></div></div>
      </div>
      <div role="group" aria-label="Show fields" class="chips">
        <button v-for="f in filters" :key="f.id" class="chip" :aria-pressed="String(filter === f.id)" @click="filter = f.id; view = 'fields'">
          {{ f.label }}<span class="count">{{ f.count }}</span>
        </button>
      </div>
      <div v-if="!approved" class="actions">
        <button :class="['btn next', counts.open ? '' : 'btn-quiet']" @click="goToOpen(selectedId)">Next open field</button>
        <button v-if="canApprove" class="btn btn-primary" @click="onApprove">Approve</button>
        <button v-else-if="rejected" class="btn btn-dark" @click="onApprove">Correct {{ rejected }} rejected value{{ rejected === 1 ? '' : 's' }}</button>
        <button v-else class="btn btn-dark" @click="onApprove">Resolve {{ counts.open }} open field{{ counts.open === 1 ? '' : 's' }}</button>
      </div>
    </section>

    <section v-if="confirming && !approved" class="card confirm" role="dialog" aria-labelledby="confirm-title">
      <div>
        <p id="confirm-title" class="title">Approve case {{ kase.id }}?</p>
        <p class="muted">{{ counts.total }} fields · {{ edits }} edit{{ edits === 1 ? '' : 's' }} · {{ confirms }} confirmed by you. The questionnaire is locked after approval.</p>
      </div>
      <div class="actions">
        <button class="btn" @click="confirming = false">Back to review</button>
        <button class="btn btn-primary" @click="confirmApprove">Confirm approval</button>
      </div>
    </section>

    <div v-if="approved" role="status" class="alert alert-ok approved-bar">
      <span><strong>Approved and locked.</strong> The filled questionnaire and its audit log are ready.</span>
      <span class="links">
        <button v-if="forms.includes('docx')" class="link" @click="download(api.exportWord)">Download Word form</button>
        <button v-if="forms.includes('pdf')" class="link" @click="download(api.exportPdf)">Download PDF form</button>
        <button class="link" @click="download(api.exportCsv)">CSV</button>
        <button class="link" @click="download(api.exportJson)">JSON with sources</button>
      </span>
    </div>

    <div class="columns">
      <div class="side stack">
        <section class="card viewer" aria-label="Source documents">
          <h2 class="title">Source documents</h2>
          <div class="seg" role="group" aria-label="Documents">
            <button v-for="d in kase.documents" :key="d.name" :aria-pressed="String(d.name === activeDoc)" @click="openDoc(d)">
              {{ docLabel(d) }}
            </button>
          </div>
          <div v-if="doc" class="page">
            <div class="page-head">
              <span class="doc-title">{{ doc.name }}</span>
              <button v-if="doc.pages" class="link" @click="showText = !showText">{{ showText ? 'Show page' : 'Show text' }}</button>
              <span v-else class="muted small">{{ doc.lines.length }} lines</span>
            </div>
            <template v-if="doc.pages && !showText">
              <div v-if="closeUp" class="close-up" :style="closeUp.frame">
                <img :src="api.pageUrl(kase.id, docIndex, activePage)" alt="Source line, enlarged" :style="closeUp.image" />
              </div>
              <div class="sheet">
                <img
                  :src="api.pageUrl(kase.id, docIndex, activePage)" :alt="`${doc.name}, page ${activePage}`"
                  @load="pageShape = $event.target.naturalHeight / $event.target.naturalWidth"
                />
                <span v-if="mark" class="mark" :style="mark"></span>
              </div>
              <div v-if="doc.pages > 1" class="pager">
                <button class="btn" :disabled="activePage <= 1" @click="activePage--">Previous</button>
                <span class="muted small">Page {{ activePage }} of {{ doc.pages }}</span>
                <button class="btn" :disabled="activePage >= doc.pages" @click="activePage++">Next</button>
              </div>
            </template>
            <div v-for="l in doc.pages && !showText ? [] : doc.lines" :key="`${l.page}-${l.line}`" :class="['line', { hit: isSourceLine(l) }]">
              <span class="line-no">{{ l.line }}</span><span class="line-text">{{ l.text }}</span>
            </div>
          </div>
          <p class="muted small">{{ viewerNote }}</p>
        </section>

        <section class="card activity" aria-label="Activity">
          <div class="row-between"><h2 class="title">Activity</h2><span class="muted small">Audit log, newest first</span></div>
          <ol>
            <li v-for="(e, i) in activity" :key="i"><span class="mono muted">{{ e.t }}</span><span><strong>{{ e.who }}</strong> {{ e.what }}</span></li>
          </ol>
        </section>
      </div>

      <section class="form" aria-label="Questionnaire">
        <div class="row-between">
          <div class="seg view-switch" role="group" aria-label="View">
            <button :aria-pressed="String(view === 'fields')" @click="view = 'fields'">Fields</button>
            <button :aria-pressed="String(view === 'preview')" @click="view = 'preview'">Form preview</button>
          </div>
          <span class="muted small">{{ listNote }}</span>
        </div>

        <template v-if="view === 'fields'">
          <div v-for="s in sections" :key="s.name" class="group">
            <h2 class="eyebrow">{{ s.name }}</h2>
            <div v-for="f in s.fields" :key="f.id" :class="['row', { selected: f.id === selectedId }]" @click="f.id === selectedId || select(f)">
              <div class="row-main">
                <label :for="`f-${f.id}`">{{ f.label }}</label>
                <input
                  :id="`f-${f.id}`" class="input" :value="drafts[f.id] ?? f.value" :placeholder="f.placeholder || ''" :readonly="approved"
                  :maxlength="f.max_length || 300" autocomplete="off" spellcheck="false"
                  :aria-invalid="String(!!fieldErrors[f.id])" :aria-describedby="fieldErrors[f.id] ? `e-${f.id}` : undefined"
                  @focus="select(f)" @change="onEdit(f, $event)"
                />
                <span :class="['badge', `badge-${f.status}`]">{{ STATUS_LABEL[f.status] }}</span>
              </div>
              <p v-if="fieldErrors[f.id]" :id="`e-${f.id}`" class="field-error">{{ fieldErrors[f.id] }}</p>
              <div class="meta-line">
                <span>{{ sourceText(f) }}</span>
                <span v-if="f.source">{{ Math.round(f.confidence * 100) }}% confidence</span>
              </div>
              <div v-if="f.id === selectedId && closeUp && !showText" class="close-up in-row" :style="closeUp.frame">
                <img :src="api.pageUrl(kase.id, docIndex, activePage)" alt="Source line, enlarged" :style="closeUp.image" />
              </div>
              <div v-if="f.status === 'flagged' && f.note" class="note">
                <span>{{ f.note }}</span>
                <button class="btn" @click="onCheck(f)">Value is correct</button>
              </div>
            </div>
          </div>
          <p v-if="filter === 'open' && !counts.open" class="empty">Nothing needs attention. Check the form preview, then approve.</p>
        </template>

        <article v-else class="card preview" aria-label="Questionnaire preview">
          <header class="preview-head">
            <div><p class="eyebrow">KYC questionnaire · private customer</p><p class="preview-title">Know your customer</p></div>
            <p class="muted small right">Case {{ kase.id }}<br />{{ approved ? 'Approved' : `Draft, ${counts.open} open` }}</p>
          </header>
          <div v-for="s in sections" :key="s.name" class="preview-group">
            <h3>{{ s.name }}</h3>
            <div v-for="f in s.all" :key="f.id" class="preview-row">
              <span class="muted">{{ f.label }}</span>
              <span :class="f.value ? 'filled' : 'open'">{{ f.value || 'Open' }}</span>
            </div>
          </div>
          <p v-if="!approved" class="muted small">Edits stay possible until the case is approved.</p>
        </article>
      </section>
    </div>
  </main>
  <main v-else class="wrap"><p :class="error ? 'alert alert-error' : 'muted'">{{ error || 'Loading case…' }}</p></main>
</template>

<style scoped>
.small { font-size: var(--text-sm); }
.right { text-align: right; }
.row-between { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--space-3); }

.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: var(--space-5) var(--space-8); }
.head-text { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
.crumbs { display: flex; gap: var(--space-2); font-size: var(--text-sm); color: var(--muted); }
.crumbs a { color: var(--muted); }
.meta { font-size: var(--text-md); }

.steps { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); font-size: var(--text-sm); }
.steps li { display: flex; align-items: center; gap: var(--space-2); color: var(--muted); }
.dot { width: 24px; height: 24px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: var(--text-xs); font-weight: 600; box-sizing: border-box; border: 1px solid var(--field-line); background: var(--surface); }
.steps .done { color: var(--ink); }
.steps .done .dot { background: var(--ink); border-color: var(--ink); color: #fff; }
.steps .current { color: var(--ink); font-weight: 600; }
.steps .current .dot { background: var(--brand); border-color: var(--brand); color: #fff; }
.step-line { width: 28px; height: 1px; background: var(--field-line); }

.status { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-4) var(--space-8); padding: var(--space-5) var(--space-6); }
.progress { flex: 1 1 240px; display: flex; flex-direction: column; gap: var(--space-3); font-size: var(--text-md); min-width: 0; }
.big { font-size: var(--text-2xl); font-weight: 600; }
.bar { height: 6px; border-radius: var(--radius-pill); background: var(--line-soft); overflow: hidden; }
.bar div { height: 100%; background: var(--brand); border-radius: var(--radius-pill); }
.chips, .actions { display: flex; flex-wrap: wrap; gap: var(--space-2); }

.confirm { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-4); border-color: var(--ink); }
.confirm p + p { margin-top: var(--space-1); font-size: var(--text-md); }
.approved-bar { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--space-3); padding: var(--space-4) var(--space-6); border-radius: var(--radius-lg); }
.links { display: flex; flex-wrap: wrap; gap: 0 var(--space-5); }
.approved-bar .link { color: var(--ok-ink); font-weight: 600; }

.columns { display: flex; flex-wrap: wrap; gap: var(--space-6); align-items: flex-start; }
.side { flex: 1 1 400px; min-width: 0; }
.viewer, .activity { display: flex; flex-direction: column; gap: var(--space-4); }
.page { border: 1px solid var(--line-soft); border-radius: var(--radius-md); background: var(--surface-2); padding: var(--space-5); display: flex; flex-direction: column; gap: 2px; }
.page-head { display: flex; justify-content: space-between; gap: var(--space-3); padding-bottom: var(--space-3); margin-bottom: var(--space-2); border-bottom: 1px solid var(--line-soft); }
.doc-title { font-family: var(--font-serif); font-size: var(--text-lg); font-weight: 600; }
.line { display: grid; grid-template-columns: 28px minmax(0, 1fr); gap: var(--space-3); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); }
.line.hit { background: var(--flag-bg); box-shadow: inset 0 0 0 1.5px var(--flag-line); }
.link { min-height: 44px; border: 0; background: transparent; padding: 0; color: var(--brand-ink); font-size: var(--text-sm); text-decoration: underline; cursor: pointer; }
.close-up { position: relative; overflow: hidden; margin-bottom: var(--space-3); border: 2px solid var(--flag-line); border-radius: var(--radius-sm); }
.close-up img { position: absolute; top: 0; height: auto; max-width: none; }
.sheet { position: relative; border: 1px solid var(--line-soft); line-height: 0; }
.sheet img { width: 100%; height: auto; }
.in-row { display: none; margin: var(--space-3) 0 0; }
.mark { position: absolute; box-sizing: border-box; border: 2px solid var(--flag-line); border-radius: 4px; background: rgba(255, 213, 79, 0.25); pointer-events: none; }
.pager { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); margin-top: var(--space-3); }
.pager .btn:disabled { color: var(--placeholder); cursor: default; }
.line-no { font-size: 11px; color: var(--placeholder); text-align: right; padding-top: 2px; }
.line-text { font-family: var(--font-mono); font-size: var(--text-sm); overflow-wrap: anywhere; }
.activity ol { list-style: none; margin: 0; padding: 0; }
.activity li { display: grid; grid-template-columns: 48px minmax(0, 1fr); gap: var(--space-3); padding: var(--space-3) 0; border-top: 1px solid var(--chip); font-size: var(--text-sm); color: var(--ink-2); overflow-wrap: anywhere; }
.activity strong { color: var(--ink); font-weight: 600; }

.form { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: var(--space-5); }
.view-switch { background: var(--line); }
.group { display: flex; flex-direction: column; gap: var(--space-2); }
.group .eyebrow { margin-bottom: var(--space-1); }
.row { padding: var(--space-4) var(--space-5); border-radius: var(--radius-lg); border: 1px solid var(--line); background: var(--surface); box-shadow: var(--shadow-sm); }
.row.selected { border: 2px solid var(--ink); padding: calc(var(--space-4) - 1px) calc(var(--space-5) - 1px); box-shadow: var(--shadow-md); }
.row-main { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3) var(--space-4); }
.row-main label { flex: 0 0 176px; font-size: var(--text-sm); font-weight: 600; }
.row-main .input { flex: 1 1 220px; }
.field-error { margin-top: var(--space-2); font-size: var(--text-sm); color: var(--error-ink); }
.meta-line { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-4); margin-top: var(--space-2); font-size: var(--text-xs); color: var(--muted); }
.note { margin-top: var(--space-3); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2) var(--space-4); background: var(--flag-note); border-radius: var(--radius-md); padding: var(--space-3) var(--space-4); font-size: var(--text-sm); color: var(--flag-note-ink); }
.note span { flex: 1 1 280px; }
.note .btn { font-size: var(--text-sm); border-color: var(--ink); }
.empty { padding: var(--space-8); text-align: center; background: var(--surface); border: 1px dashed var(--field-line); border-radius: var(--radius-lg); font-size: var(--text-md); color: var(--ink-2); }

.preview { padding: var(--space-8) var(--space-10); display: flex; flex-direction: column; gap: var(--space-6); }
.preview-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--space-4); padding-bottom: var(--space-4); border-bottom: 2px solid var(--ink); }
.preview-title { font-family: var(--font-serif); font-size: 22px; font-weight: 600; margin-top: var(--space-1); }
.preview-group h3 { font-size: var(--text-sm); font-weight: 600; margin-bottom: var(--space-2); }
.preview-row { display: grid; grid-template-columns: minmax(140px, 220px) minmax(0, 1fr); gap: var(--space-4); padding: var(--space-2) 0; border-bottom: 1px solid var(--line-soft); font-size: var(--text-md); overflow-wrap: anywhere; }
.filled { font-weight: 500; }
.open { color: var(--flag-ink); font-style: italic; }

@media (max-width: 640px) {
  .wrap { padding: var(--space-5) var(--space-5) 96px; }
  /* One column: the questionnaire comes first, and the source line shows inside the selected field. */
  .side { display: contents; }
  .form { order: -1; }
  .side > *, .form { flex: 1 1 100%; }
  .in-row { display: block; }
  .row-main label { flex: 1 1 0; }
  .row-main .badge { order: 1; }
  .row-main .input { order: 2; flex-basis: 100%; }
  .confirm {
    position: fixed; z-index: 6; left: 0; right: 0; bottom: 0; border-radius: var(--radius-lg) var(--radius-lg) 0 0;
    padding-bottom: calc(var(--space-6) + env(safe-area-inset-bottom)); box-shadow: 0 -8px 40px rgba(28, 28, 30, 0.3);
  }
  .confirm .actions .btn { flex: 1 1 auto; }
  .step-line { width: 12px; }
  .steps { gap: var(--space-1); }
  .steps li { gap: var(--space-1); }
  .status .actions {
    position: fixed; z-index: 5; left: 0; right: 0; bottom: 0; flex-wrap: nowrap;
    padding: var(--space-3) var(--space-4) calc(var(--space-3) + env(safe-area-inset-bottom));
    background: var(--surface); border-top: 1px solid var(--line); box-shadow: 0 -4px 16px rgba(28, 28, 30, 0.08);
  }
  .status .actions .btn { flex: 1 1 auto; min-height: 48px; }
  .status .actions .next { display: none; } /* the main button does the same */
  .crumbs a { padding: var(--space-3) 0; margin: calc(-1 * var(--space-3)) 0; }
  .preview { padding: var(--space-6); }
}
</style>
