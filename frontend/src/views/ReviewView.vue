<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { api } from '../api.js'
import { may } from '../session.js'
import { checkFormat } from '../validation.js'
import { STATUS_LABEL, originText, plural, readFrom } from '../wording.js'
import ActivityLog from '../components/ActivityLog.vue'
import CloseUp from '../components/CloseUp.vue'
import DocumentViewer from '../components/DocumentViewer.vue'
import FormPreview from '../components/FormPreview.vue'

const props = defineProps({ id: { type: String, required: true } })

const kase = ref(null)
const error = ref('')
const fieldErrors = ref({})
const drafts = ref({}) // what staff typed, kept while a value is rejected
const selectedId = ref(null)
const filter = ref('all')
const view = ref('fields')
const confirming = ref(false)
const forms = ref([]) // file types the bank's form exists in

const SECTION_ORDER = ['Identity', 'Address', 'Occupation and funds', 'Risk']
const SESSION_ENDED = 'Your session has ended. Sign in again; saved values are kept.'

const isOpen = (f) => f.status === 'flagged' || f.status === 'missing'

async function load() {
  try {
    kase.value = await api.getCase(props.id)
    const first = kase.value.fields.find(isOpen) || kase.value.fields[0]
    if (first) selectedId.value = first.id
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
    if (e.status === 401) error.value = SESSION_ENDED
    else if (fieldId && e.status === 422) fieldErrors.value[fieldId] = e.message
    else error.value = e.message
    return false
  }
}

const approved = computed(() => kase.value?.status === 'approved')
const fields = computed(() => kase.value?.fields || [])
const selected = computed(() => fields.value.find((f) => f.id === selectedId.value))
const openFields = computed(() => fields.value.filter(isOpen))
const counts = computed(() => ({
  total: fields.value.length,
  open: openFields.value.length,
  ready: fields.value.length - openFields.value.length,
}))
const rejected = computed(() => Object.keys(fieldErrors.value).length)
const mayEdit = may('reviewer')
const mayApprove = may('approver')
const mayExport = may('reviewer', 'approver')
const complete = computed(() => !approved.value && counts.value.open === 0 && !rejected.value)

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
  if (filter.value === 'open') return counts.value.open ? `${plural(counts.value.open, 'field')} left before approval` : ''
  if (filter.value === 'done') return `${counts.value.ready} fields ready`
  return 'Select a field to see its source'
})

const actionsOf = (action) => kase.value.audit.filter((a) => a.action === action).length

// The page image a field was read from, if there is one.
function sourceImage(field) {
  const source = readFrom(field)
  if (!source?.box) return null
  return api.pageUrl(props.id, kase.value.documents.findIndex((d) => d.name === source.document), source.page)
}

async function goToOpen(after) {
  const list = rejected.value ? fields.value.filter((f) => fieldErrors.value[f.id]) : openFields.value
  if (!list.length) return
  const order = fields.value.map((f) => f.id)
  const next = list.find((f) => after && order.indexOf(f.id) > order.indexOf(after)) || list[0]
  filter.value = rejected.value ? 'all' : 'open'
  view.value = 'fields'
  selectedId.value = next.id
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
  if (complete.value) confirming.value = true
  else goToOpen(null)
}

async function download(save) {
  error.value = ''
  try {
    await save(props.id)
    kase.value = await api.getCase(props.id) // the export is now in the audit log
  } catch (e) {
    error.value = e.status === 401 ? SESSION_ENDED : e.message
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
        <p class="muted meta">{{ kase.customer_type }} · {{ plural(kase.documents.length, 'document') }} · questionnaire v1 (placeholder)</p>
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
      <p v-if="!approved && !mayEdit && !complete" class="muted">Reviewers still have to resolve {{ plural(counts.open, 'field') }}.</p>
      <p v-else-if="!approved && !mayApprove && complete" class="muted">Everything is resolved. An approver has to approve the case.</p>
      <div v-else-if="!approved" class="actions">
        <button v-if="mayEdit" :class="['btn next', counts.open ? '' : 'btn-quiet']" @click="goToOpen(selectedId)">Next open field</button>
        <button v-if="complete" class="btn btn-primary" @click="onApprove">Approve</button>
        <button v-else-if="rejected" class="btn btn-dark" @click="onApprove">Correct {{ plural(rejected, 'rejected value') }}</button>
        <button v-else class="btn btn-dark" @click="onApprove">Resolve {{ plural(counts.open, 'open field') }}</button>
      </div>
    </section>

    <section v-if="confirming && !approved" class="card confirm" role="dialog" aria-labelledby="confirm-title">
      <div>
        <p id="confirm-title" class="title">Approve case {{ kase.id }}?</p>
        <p class="muted">{{ counts.total }} fields · {{ plural(actionsOf('edited'), 'edit') }} · {{ actionsOf('checked') }} confirmed. The questionnaire is locked after approval.</p>
      </div>
      <div class="actions">
        <button class="btn" @click="confirming = false">Back to review</button>
        <button class="btn btn-primary" @click="confirmApprove">Confirm approval</button>
      </div>
    </section>

    <div v-if="approved" role="status" class="alert alert-ok approved-bar">
      <span><strong>Approved and locked.</strong> The filled questionnaire and its audit log are ready.</span>
      <span v-if="mayExport" class="links">
        <button v-if="forms.includes('docx')" class="link" @click="download(api.exportWord)">Download Word form</button>
        <button v-if="forms.includes('pdf')" class="link" @click="download(api.exportPdf)">Download PDF form</button>
        <button class="link" @click="download(api.exportCsv)">CSV</button>
        <button class="link" @click="download(api.exportJson)">JSON with sources</button>
      </span>
    </div>

    <div class="columns">
      <div class="side stack">
        <DocumentViewer :case-id="kase.id" :documents="kase.documents" :field="selected" />
        <ActivityLog :audit="kase.audit" :fields="fields" />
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
            <div v-for="f in s.fields" :key="f.id" :class="['row', { selected: f.id === selectedId }]" @click="selectedId = f.id">
              <div class="row-main">
                <label :for="`f-${f.id}`">{{ f.label }}</label>
                <input
                  :id="`f-${f.id}`" class="input" :value="drafts[f.id] ?? f.value" :placeholder="f.placeholder || ''" :readonly="approved || !mayEdit"
                  :maxlength="f.max_length || 300" autocomplete="off" spellcheck="false"
                  :aria-invalid="String(!!fieldErrors[f.id])" :aria-describedby="fieldErrors[f.id] ? `e-${f.id}` : undefined"
                  @focus="selectedId = f.id" @change="onEdit(f, $event)"
                />
                <span :class="['badge', `badge-${f.status}`]">{{ STATUS_LABEL[f.status] }}</span>
              </div>
              <p v-if="fieldErrors[f.id]" :id="`e-${f.id}`" class="field-error">{{ fieldErrors[f.id] }}</p>
              <div class="meta-line">
                <span>{{ originText(kase.documents, f) }}</span>
                <span v-if="f.source">{{ Math.round(f.confidence * 100) }}% confidence</span>
              </div>
              <CloseUp v-if="f.id === selectedId && sourceImage(f)" class="in-row" :page="sourceImage(f)" :box="readFrom(f).box" />
              <div v-if="f.status === 'flagged' && f.note" class="note">
                <span>{{ f.note }}</span>
                <button v-if="mayEdit" class="btn" @click="onCheck(f)">Value is correct</button>
              </div>
            </div>
          </div>
          <p v-if="filter === 'open' && !counts.open" class="empty">Nothing needs attention. Check the form preview, then approve.</p>
        </template>

        <FormPreview
          v-else :case-id="kase.id" :sections="sections" :approved="approved"
          :state="approved ? 'Approved' : `Draft, ${counts.open} open`"
        />
      </section>
    </div>
  </main>
  <main v-else class="wrap"><p :class="error ? 'alert alert-error' : 'muted'">{{ error || 'Loading case…' }}</p></main>
</template>

<style scoped>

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
.in-row { display: none; margin: var(--space-3) 0 0; }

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
}
</style>
