<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'

const router = useRouter()
const cases = ref([])
const files = ref([])
const customerType = ref('New private customer')
const busy = ref(false)
const error = ref('')

onMounted(async () => {
  try {
    cases.value = await api.listCases()
  } catch (e) {
    error.value = e.message
  }
})

function pick(event) {
  files.value = [...(event.target.files || event.dataTransfer?.files || [])]
}

async function start() {
  if (!files.value.length || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const c = await api.createCase(files.value, customerType.value)
    router.push({ name: 'review', params: { id: c.id } })
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

function statusOf(c) {
  if (c.status === 'approved') return { label: 'Approved', cls: 'badge-approved' }
  if (c.flagged) return { label: `${c.flagged} flagged`, cls: 'badge-flagged' }
  if (c.missing) return { label: `${c.missing} missing`, cls: 'badge-missing' }
  return { label: 'In review', cls: 'badge-edited' }
}
</script>

<template>
  <main class="wrap page">
    <div>
      <h1>Cases</h1>
      <p class="muted">Upload a new customer's documents; the questionnaire is pre-filled for your review.</p>
    </div>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <div class="columns">
      <section class="card new" aria-label="New case">
        <h2>New case</h2>
        <label for="ctype" class="lbl">Customer type</label>
        <select id="ctype" v-model="customerType">
          <option>New private customer</option>
          <option>Existing customer, change of details</option>
        </select>
        <label class="drop" @dragover.prevent @drop.prevent="pick">
          <span class="drop-title">{{ files.length ? `${files.length} file(s) selected` : 'Drop customer documents here, or choose files' }}</span>
          <span class="muted small">ID or passport, Meldezettel, payslip · PDF or text (samples)</span>
          <input type="file" multiple accept=".pdf,.txt" @change="pick" />
        </label>
        <button class="btn btn-primary" :aria-disabled="String(!files.length || busy)" @click="start">
          {{ busy ? 'Pre-filling…' : 'Start pre-filling' }}
        </button>
      </section>

      <section class="list" aria-label="Recent cases">
        <h2>Recent cases</h2>
        <div class="scroll">
          <table class="t">
            <thead>
              <tr><th scope="col">Case</th><th scope="col">Type</th><th scope="col" class="num">Docs</th><th scope="col">Status</th></tr>
            </thead>
            <tbody>
              <tr v-for="c in cases" :key="c.id">
                <th scope="row"><RouterLink :to="`/cases/${c.id}`" class="mono">{{ c.id }}</RouterLink></th>
                <td class="muted">{{ c.customer_type }}</td>
                <td class="num">{{ c.documents }}</td>
                <td><span :class="['badge', statusOf(c).cls]">{{ statusOf(c).label }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.page { display: flex; flex-direction: column; gap: 24px; }
h1 { margin: 0 0 6px; font-size: 28px; }
h2 { margin: 0; font-size: 16px; }
.small { font-size: 12px; }
.error { background: #fde8e8; color: #9b1c1c; padding: 10px 14px; border-radius: 8px; margin: 0; }
.columns { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
.new { flex: 1 1 360px; min-width: 0; padding: 20px; display: flex; flex-direction: column; gap: 12px; }
.lbl { font-size: 13px; font-weight: 600; }
select { height: 44px; padding: 0 12px; border: 1px solid var(--field-line); border-radius: 8px; font: inherit; font-size: 14px; background: #fff; }
.drop { position: relative; border: 2px dashed #c7cdd6; border-radius: 12px; background: #fafbfc; padding: 28px 20px; display: flex; flex-direction: column; align-items: center; gap: 8px; text-align: center; cursor: pointer; }
.drop:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
.drop input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.drop-title { font-size: 14px; font-weight: 600; }
.list { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.scroll { overflow-x: auto; }
.t { width: 100%; min-width: 520px; border-collapse: separate; border-spacing: 0; overflow: clip; border: 1px solid var(--line); border-radius: 12px; background: #fff; font-size: 14px; }
.t th, .t td { text-align: left; padding: 14px 16px; border-bottom: 1px solid var(--line); }
.t thead th { font-size: 12px; color: var(--muted); background: #f8f9fa; padding: 12px 16px; }
.t tbody tr:last-child th, .t tbody tr:last-child td { border-bottom: 0; }
.num { text-align: right !important; }
</style>
