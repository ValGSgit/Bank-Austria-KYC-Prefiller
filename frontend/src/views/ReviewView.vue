<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api.js'

const props = defineProps({ id: { type: String, required: true } })

const kase = ref(null)
const error = ref('')
const selectedId = ref(null)
const activeDoc = ref(null)

const SECTION_ORDER = ['Identity', 'Address', 'Occupation and funds', 'Risk']
const DOC_LABEL = { passport: 'Passport', meldezettel: 'Meldezettel', payslip: 'Payslip', unknown: 'Document' }

async function load() {
  try {
    kase.value = await api.getCase(props.id)
    const first = kase.value.fields.find((f) => f.status === 'flagged') || kase.value.fields[0]
    select(first)
  } catch (e) {
    error.value = e.message
  }
}
onMounted(load)

async function run(promise) {
  error.value = ''
  try {
    kase.value = await promise
  } catch (e) {
    error.value = e.message
  }
}

function select(field) {
  selectedId.value = field.id
  if (field.source) activeDoc.value = field.source.document
  else if (!activeDoc.value && kase.value.documents.length) activeDoc.value = kase.value.documents[0].name
}

const approved = computed(() => kase.value?.status === 'approved')
const selected = computed(() => kase.value?.fields.find((f) => f.id === selectedId.value))
const doc = computed(() => kase.value?.documents.find((d) => d.name === activeDoc.value))
const sections = computed(() => {
  if (!kase.value) return []
  const names = [...new Set([...SECTION_ORDER, ...kase.value.fields.map((f) => f.section)])]
  return names
    .map((name) => ({ name, fields: kase.value.fields.filter((f) => f.section === name) }))
    .filter((s) => s.fields.length)
})
const counts = computed(() => {
  const fields = kase.value?.fields || []
  const flagged = fields.filter((f) => f.status === 'flagged').length
  const missing = fields.filter((f) => f.status === 'missing').length
  return { total: fields.length, flagged, missing, ready: fields.length - flagged - missing }
})
const canApprove = computed(() => !approved.value && counts.value.flagged === 0 && counts.value.missing === 0)

const viewerNote = computed(() => {
  const f = selected.value
  if (!f) return ''
  if (!f.source) return `“${f.label}” is not in any document: fill it in from the customer conversation.`
  if (f.source.document === activeDoc.value) return `Highlighted: the source of “${f.label}”.`
  return `The source of “${f.label}” is in ${f.source.document}.`
})

function isSourceLine(line) {
  const s = selected.value?.source
  return s && s.document === activeDoc.value && s.page === line.page && s.line === line.line
}

function sourceText(f) {
  return f.source ? `Source: ${DOC_LABEL[f.source.doc_type] || f.source.document}, page ${f.source.page}, line ${f.source.line}` : 'Source: not found in the documents'
}

function onEdit(field, event) {
  const value = event.target.value
  if (value !== field.value) run(api.editField(props.id, field.id, value))
}
const onCheck = (field) => run(api.checkField(props.id, field.id))
const onApprove = () => canApprove.value && run(api.approve(props.id))
</script>

<template>
  <main class="wrap review" v-if="kase">
    <section class="head">
      <div>
        <div class="title-row">
          <h1>Case {{ kase.id }}</h1>
          <span :class="['badge', approved ? 'badge-approved' : 'badge-edited']">{{ approved ? 'Approved' : 'In review' }}</span>
        </div>
        <p class="muted">{{ kase.customer_type }} · {{ kase.documents.length }} documents · synthetic data</p>
      </div>
      <div class="actions">
        <button class="btn btn-primary" :aria-disabled="String(!canApprove)" @click="onApprove">Approve and export</button>
      </div>
    </section>

    <p v-if="error" role="alert" class="error">{{ error }}</p>

    <section class="card progress" aria-label="Progress">
      <div class="progress-main">
        <strong>{{ counts.ready }} of {{ counts.total }} fields ready</strong>
        <div class="bar"><div :style="{ width: (counts.ready / counts.total) * 100 + '%' }"></div></div>
      </div>
      <span class="badge badge-flagged">{{ counts.flagged }} flagged</span>
      <span class="badge badge-missing">{{ counts.missing }} missing</span>
      <p class="muted small">Approve unlocks when no field is flagged or missing. Every edit is logged with your name and time.</p>
    </section>

    <div v-if="approved" role="status" class="approved">
      <span><strong>Approved.</strong> The filled questionnaire is ready and the audit log is complete.</span>
      <a :href="api.exportUrl(kase.id)" target="_blank" rel="noopener">Download questionnaire (JSON)</a>
    </div>

    <div class="columns">
      <section class="card viewer" aria-label="Source documents">
        <h2>Source documents</h2>
        <div class="tabs">
          <button
            v-for="d in kase.documents" :key="d.name"
            :class="['tab', { active: d.name === activeDoc }]" :aria-pressed="d.name === activeDoc"
            @click="activeDoc = d.name"
          >{{ DOC_LABEL[d.doc_type] || d.name }}</button>
        </div>
        <div class="page" v-if="doc">
          <div class="page-head"><strong>{{ doc.name }}</strong><span class="muted small">{{ doc.lines.length }} lines</span></div>
          <div v-for="l in doc.lines" :key="`${l.page}-${l.line}`" :class="['line', { hit: isSourceLine(l) }]">
            <span class="line-no">{{ l.line }}</span><span class="mono">{{ l.text }}</span>
          </div>
        </div>
        <p class="muted small">{{ viewerNote }}</p>
      </section>

      <section class="form" aria-label="Questionnaire">
        <div v-for="s in sections" :key="s.name" class="group">
          <h2 class="group-title">{{ s.name }}</h2>
          <div v-for="f in s.fields" :key="f.id" :class="['row', { selected: f.id === selectedId }]">
            <div class="row-main">
              <label :for="`f-${f.id}`">{{ f.label }}</label>
              <input
                :id="`f-${f.id}`" :value="f.value" :placeholder="f.placeholder || ''" :readonly="approved"
                @focus="select(f)" @change="onEdit(f, $event)"
              />
              <span :class="['badge', 'status', `badge-${f.status}`]">{{ f.status }}</span>
            </div>
            <div class="meta">
              <span>{{ sourceText(f) }}</span>
              <span v-if="f.source">{{ Math.round(f.confidence * 100) }}% confidence · {{ f.method }}</span>
            </div>
            <div v-if="f.status === 'flagged' && f.note" class="note">
              <span>{{ f.note }}</span>
              <button class="btn check" @click="onCheck(f)">Mark as checked</button>
            </div>
          </div>
        </div>
      </section>
    </div>
  </main>
  <main v-else class="wrap"><p :class="error ? 'error' : 'muted'">{{ error || 'Loading case…' }}</p></main>
</template>

<style scoped>
.review { display: flex; flex-direction: column; gap: 20px; }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 16px; }
.head p { margin: 6px 0 0; font-size: 14px; }
.title-row { display: flex; align-items: center; gap: 12px; }
h1 { margin: 0; font-size: 28px; letter-spacing: -0.01em; }
h2 { margin: 0; font-size: 16px; font-weight: 600; }
.small { font-size: 13px; margin: 0; }
.error { background: #fde8e8; color: #9b1c1c; padding: 10px 14px; border-radius: 8px; margin: 0; }
.progress { padding: 16px 20px; display: flex; flex-wrap: wrap; align-items: center; gap: 12px 20px; }
.progress-main { flex: 1 1 280px; display: flex; flex-direction: column; gap: 8px; font-size: 14px; }
.progress p { flex: 1 1 260px; }
.bar { height: 8px; border-radius: 999px; background: #e5e7eb; overflow: hidden; }
.bar div { height: 100%; background: var(--accent); border-radius: 999px; }
.approved { background: #e3f4ec; border: 1px solid #a7d7bc; color: #14532d; border-radius: 12px; padding: 14px 20px; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; font-size: 14px; }
.approved a { color: #14532d; font-weight: 600; }
.columns { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
.viewer { flex: 1 1 420px; min-width: 0; padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.tabs { display: flex; gap: 8px; flex-wrap: wrap; }
.tab { min-height: 44px; padding: 0 16px; border-radius: 8px; border: 1px solid var(--field-line); background: #fff; font: inherit; font-size: 13px; cursor: pointer; }
.tab.active { background: var(--ink); border-color: var(--ink); color: #fff; font-weight: 600; }
.page { border: 1px solid var(--line); border-radius: 8px; background: #fcfcfd; padding: 16px; display: flex; flex-direction: column; gap: 2px; }
.page-head { display: flex; justify-content: space-between; gap: 12px; padding-bottom: 10px; margin-bottom: 6px; border-bottom: 1px solid var(--line); font-size: 14px; }
.line { display: grid; grid-template-columns: 28px minmax(0, 1fr); gap: 10px; padding: 6px 8px; border-radius: 6px; }
.line.hit { background: #fff4cc; box-shadow: inset 0 0 0 2px #d97706; }
.line-no { font-size: 11px; color: #6b7280; text-align: right; padding-top: 2px; }
.form { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 20px; }
.group { display: flex; flex-direction: column; gap: 8px; }
.group-title { font-size: 13px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin-bottom: 4px; }
.row { padding: 12px 16px; border-radius: 10px; border: 1px solid var(--line); background: #fff; }
.row.selected { padding: 11px 15px; border: 2px solid var(--accent); background: var(--accent-soft); }
.row-main { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.row-main label { flex: 0 0 172px; font-size: 13px; font-weight: 600; }
.row-main input { flex: 1 1 220px; min-width: 0; height: 44px; box-sizing: border-box; padding: 0 12px; border: 1px solid var(--field-line); border-radius: 8px; font: inherit; font-size: 14px; }
.status { min-width: 72px; text-transform: capitalize; }
.meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px; font-size: 12px; color: var(--muted); }
.note { margin-top: 10px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px; background: #fff8e6; border-radius: 8px; padding: 8px 12px; font-size: 13px; color: #78350f; }
.check { border-color: #b45309; color: #92400e; font-size: 13px; }
</style>
