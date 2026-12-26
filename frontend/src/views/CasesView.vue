<script setup>
import { computed, inject, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'
import { may } from '../session.js'
import { checkFiles } from '../validation.js'

const router = useRouter()
const mayUpload = may('reviewer')
const samples = inject('samples', null) // set by the demo page only
const cases = ref([])
const limits = ref(null)
const picked = ref([]) // [{ file, problem }]
const customerType = ref('New private customer')
const busy = ref(false)
const error = ref('')
const refused = ref('') // why the last upload was not accepted, shown at the button

const TYPES = [
  { value: 'New private customer', label: 'New customer', hint: 'Full questionnaire' },
  { value: 'Existing customer, change of details', label: 'Existing customer', hint: 'A change needs a new form' },
]
const EXPECTED = {
  'New private customer': [['Passport or ID card', 'Required'], ['Meldezettel', 'Required'], ['Payslip or proof of income', 'If available']],
  'Existing customer, change of details': [['Document showing the change', 'Required'], ['Passport or ID card', 'If expired']],
}

onMounted(async () => {
  try {
    ;[cases.value, limits.value] = await Promise.all([api.listCases(), api.limits()])
  } catch (e) {
    error.value = e.message
  }
})

const valid = computed(() => picked.value.length > 0 && picked.value.every((p) => !p.problem))
const maxMb = computed(() => Math.round((limits.value?.max_file_bytes ?? 10485760) / 1048576))
const accept = computed(() => (limits.value?.accepted ?? ['.pdf', '.jpg', '.jpeg', '.png', '.txt']).join(','))

async function addFiles(list) {
  const all = [...picked.value.map((p) => p.file), ...list]
  refused.value = ''
  picked.value = await checkFiles(all, limits.value)
}
const onPick = (e) => { addFiles([...(e.target.files || [])]); e.target.value = '' }
const onDrop = (e) => addFiles([...(e.dataTransfer?.files || [])])
const remove = (i) => { picked.value = picked.value.filter((_, j) => j !== i); addFiles([]) }
const size = (n) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`)

async function useSample(sample) {
  picked.value = []
  customerType.value = 'New private customer'
  await addFiles(await sample.files())
}

async function start() {
  if (!valid.value || busy.value) return
  busy.value = true
  refused.value = ''
  try {
    const c = await api.createCase(picked.value.map((p) => p.file), customerType.value)
    router.push({ name: 'review', params: { id: c.id } })
  } catch (e) {
    refused.value = e.message
  } finally {
    busy.value = false
  }
}

function statusOf(c) {
  if (c.status === 'approved') return { label: 'Approved', cls: 'badge-approved' }
  const open = c.flagged + c.missing
  if (open) return { label: `${open} open field${open === 1 ? '' : 's'}`, cls: 'badge-flagged' }
  return { label: 'Ready to approve', cls: 'badge-auto' }
}
const day = (at) => new Date(at).toLocaleDateString('de-AT', { day: '2-digit', month: '2-digit', year: 'numeric' })
const toReview = computed(() => cases.value.filter((c) => c.status !== 'approved').length)
</script>

<template>
  <main class="wrap stack">
    <div class="head">
      <div class="head-text">
        <h1 class="display">Cases</h1>
        <p v-if="mayUpload" class="muted">Start a case with the customer's documents. The questionnaire is pre-filled for your review.</p>
        <p v-else class="muted">Open a case to see its values, documents and audit log.</p>
      </div>
      <span class="pill"><strong>{{ toReview }}</strong> to review</span>
    </div>

    <p v-if="error" role="alert" class="alert alert-error">{{ error }}</p>

    <div class="columns">
      <section v-if="mayUpload" class="card new" aria-labelledby="new-title">
        <h2 id="new-title" class="title-lg">New case</h2>

        <fieldset class="step">
          <legend class="eyebrow">1 · Customer</legend>
          <div class="types">
            <button
              v-for="t in TYPES" :key="t.value" type="button" :class="['type', { on: customerType === t.value }]"
              :aria-pressed="String(customerType === t.value)" @click="customerType = t.value"
            >
              <span class="type-label">{{ t.label }}</span><span class="type-hint">{{ t.hint }}</span>
            </button>
          </div>
        </fieldset>

        <fieldset class="step">
          <legend class="eyebrow">2 · Documents</legend>
          <component :is="samples.picker" v-if="samples" :disabled="busy" @pick="useSample" />
          <label class="drop" @dragover.prevent @drop.prevent="onDrop">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4" /><path d="M7 9l5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></svg>
            <span class="drop-title">Drop documents here, or choose files</span>
            <span class="muted small">PDF, scan or photo (JPEG, PNG) · up to {{ maxMb }} MB each · {{ limits?.max_files ?? 10 }} files at most</span>
            <input type="file" multiple :accept="accept" @change="onPick" />
          </label>

          <ul v-if="picked.length" class="files" aria-label="Selected documents">
            <li v-for="(p, i) in picked" :key="i" :class="{ bad: p.problem }">
              <div class="file-text">
                <span class="file-name">{{ p.file.name }}</span>
                <span class="small" :class="p.problem ? 'problem' : 'muted'">{{ p.problem || size(p.file.size) }}</span>
              </div>
              <button type="button" class="btn remove" :aria-label="`Remove ${p.file.name}`" @click="remove(i)">Remove</button>
            </li>
          </ul>
          <ul v-else class="expected">
            <li v-for="[name, need] in EXPECTED[customerType]" :key="name"><span>{{ name }}</span><span class="muted">{{ need }}</span></li>
          </ul>
        </fieldset>

        <div class="go">
          <p v-if="refused" role="alert" class="alert alert-error">{{ refused }}</p>
          <button class="btn btn-primary big-btn" :aria-disabled="String(!valid || busy)" @click="start">
            {{ busy ? 'Reading documents…' : '3 · Pre-fill questionnaire' }}
          </button>
          <span class="muted small center">The uploaded files are deleted after reading. Page images stay with the case for comparison.</span>
        </div>
      </section>

      <section class="list" aria-labelledby="recent-title">
        <div class="row-between"><h2 id="recent-title" class="title-lg">Recent cases</h2><span class="muted small">Newest first</span></div>
        <div class="scroll">
          <table class="t">
            <thead>
              <tr><th scope="col">Case</th><th scope="col">Type</th><th scope="col" class="num docs">Documents</th><th scope="col">Status</th></tr>
            </thead>
            <tbody>
              <tr v-for="c in cases" :key="c.id">
                <th scope="row"><RouterLink :to="`/cases/${c.id}`" class="mono">{{ c.id }}</RouterLink></th>
                <td class="muted">{{ c.customer_type }}</td>
                <td class="num docs">{{ c.documents }}</td>
                <td><span :class="['badge', statusOf(c).cls]">{{ statusOf(c).label }}</span><br v-if="c.delete_on" /><span v-if="c.delete_on" class="muted small">Will be deleted on {{ day(c.delete_on) }}</span></td>
              </tr>
              <tr v-if="!cases.length"><td colspan="4" class="muted">No cases yet.</td></tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.small { font-size: var(--text-xs); }
.center { text-align: center; }
.row-between { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-3); }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: var(--space-4); }
.head-text { display: flex; flex-direction: column; gap: var(--space-2); }
.head-text p { font-size: var(--text-md); }
.pill { padding: var(--space-2) var(--space-4); border-radius: var(--radius-pill); background: var(--surface); border: 1px solid var(--line); font-size: var(--text-sm); }
.title-lg { font-size: var(--text-xl); font-weight: 600; }

.columns { display: flex; flex-wrap: wrap; gap: var(--space-6); align-items: flex-start; }
.new { flex: 1 1 380px; min-width: 0; display: flex; flex-direction: column; gap: var(--space-5); }
.step { border: 0; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); min-width: 0; }
.step legend { padding: 0; margin-bottom: var(--space-3); }
.types { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); }
.type {
  min-height: 72px; padding: var(--space-3) var(--space-4); border-radius: var(--radius-lg); text-align: left; cursor: pointer;
  display: flex; flex-direction: column; gap: var(--space-1); color: var(--ink); border: 1px solid var(--field-line); background: var(--surface-2);
}
.type.on { border: 2px solid var(--ink); padding: calc(var(--space-3) - 1px) calc(var(--space-4) - 1px); background: var(--surface); box-shadow: var(--shadow-md); }
.type-label { font-size: var(--text-md); font-weight: 600; }
.type-hint { font-size: var(--text-xs); color: var(--muted); }

.drop {
  position: relative; border: 1.5px dashed var(--field-line); border-radius: var(--radius-lg); background: var(--surface-2);
  padding: var(--space-6) var(--space-5); display: flex; flex-direction: column; align-items: center; gap: var(--space-2); text-align: center; cursor: pointer;
}
.drop input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.drop-title { font-size: var(--text-md); font-weight: 600; }
.files, .expected { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); font-size: var(--text-sm); }
.expected li { display: flex; justify-content: space-between; gap: var(--space-3); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); background: var(--ground); }
.files li { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-2) var(--space-2) var(--space-2) var(--space-3); border-radius: var(--radius-md); border: 1px solid var(--line); }
.files li.bad { border-color: var(--error-ink); background: var(--error-bg); }
.file-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.file-name { font-weight: 500; overflow-wrap: anywhere; }
.problem { color: var(--error-ink); }
.remove { min-height: 44px; padding: 0 var(--space-3); font-size: var(--text-xs); }
.go { display: flex; flex-direction: column; gap: var(--space-2); }
.big-btn { min-height: 48px; font-size: var(--text-lg); width: 100%; }

.list { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.scroll { overflow-x: auto; }
.t { width: 100%; min-width: 520px; border-collapse: separate; border-spacing: 0; overflow: clip; border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); font-size: var(--text-md); box-shadow: var(--shadow-sm); }
.t th, .t td { text-align: left; padding: var(--space-4) var(--space-5); border-bottom: 1px solid var(--line-soft); }
.t thead th { font-size: var(--text-xs); font-weight: 600; color: var(--muted); background: var(--surface-2); padding-top: var(--space-3); padding-bottom: var(--space-3); }
.t tbody tr:last-child th, .t tbody tr:last-child td { border-bottom: 0; }
.t th[scope='row'] { font-weight: 500; white-space: nowrap; }
.t th[scope='row'] a { display: inline-block; padding: var(--space-3) 0; margin: calc(-1 * var(--space-3)) 0; }
.num { text-align: right !important; }

@media (max-width: 640px) {
  .wrap { padding: var(--space-5); }
  .t { min-width: 0; }
  .t th, .t td { padding: var(--space-3) var(--space-3); }
  .docs { display: none; }
}
</style>
