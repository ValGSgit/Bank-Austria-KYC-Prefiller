<script setup>
import { computed, onUnmounted, ref } from 'vue'
import timing from './recorded/timing.json'
import { pageImage } from './data.js'

const KEY = 'kyc-timing-v1'
const LABEL = { passport: 'Passport', wohnsitz: 'Meldezettel', einkommen: 'Payslip' }
const HOW = { hand: 'By hand', prefilled: 'Pre-filled' }

function load() {
  try { return JSON.parse(localStorage.getItem(KEY)) || [] } catch { return [] }
}
const results = ref(load()) // [{ hand: { seconds, wrong }, prefilled: {...}, first }]
const plan = ref([]) // the two rounds, in random order
const round = ref(-1)
const done = ref([])
const values = ref({})
const confirmed = ref({})
const missing = ref(false)
const documentName = ref('')
const started = ref(0)
const now = ref(0)
let clock

const current = computed(() => plan.value[round.value])
const customer = computed(() => current.value && timing[current.value.customer])
const seconds = computed(() => Math.max(0, Math.round((now.value - started.value) / 1000)))
const plain = (s) => (s || '').trim().replace(/\s+/g, ' ').toLowerCase()

function begin() {
  const customers = Math.random() < 0.5 ? ['a', 'b'] : ['b', 'a']
  const ways = Math.random() < 0.5 ? ['hand', 'prefilled'] : ['prefilled', 'hand']
  plan.value = ways.map((way, i) => ({ way, customer: customers[i] }))
  done.value = []
  next()
}

function next() {
  round.value += 1
  const pre = current.value.way === 'prefilled'
  values.value = Object.fromEntries(customer.value.fields.map((f) => [f.id, pre ? f.value : '']))
  confirmed.value = {}
  missing.value = false
  documentName.value = customer.value.documents[0]
  started.value = now.value = Date.now()
  clearInterval(clock)
  clock = setInterval(() => { now.value = Date.now() }, 500)
  window.scrollTo({ top: 0 })
}

const isOpen = (f) => !values.value[f.id].trim() || (current.value.way === 'prefilled' && f.status === 'flagged' && values.value[f.id] === f.value && !confirmed.value[f.id])

function finish() {
  if (customer.value.fields.some(isOpen)) {
    missing.value = true
    return
  }
  clearInterval(clock)
  const wrong = customer.value.fields.filter((f) => plain(values.value[f.id]) !== plain(customer.value.truth[f.id]))
    .map((f) => ({ label: f.label, got: values.value[f.id], truth: customer.value.truth[f.id] }))
  done.value.push({ way: current.value.way, seconds: (Date.now() - started.value) / 1000, wrong })
  if (done.value.length === 1) { round.value = -2; return }
  const by = Object.fromEntries(done.value.map((d) => [d.way, { seconds: Math.round(d.seconds), wrong: d.wrong.length }]))
  results.value = [...results.value, { ...by, first: done.value[0].way }]
  try { localStorage.setItem(KEY, JSON.stringify(results.value)) } catch { /* kept for this visit only */ }
  round.value = -1
  window.scrollTo({ top: 0 })
}

function second() { round.value = 0; next() }

const middle = (list) => { const s = [...list].sort((a, b) => a - b); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2 }
const summary = computed(() => results.value.length && ['hand', 'prefilled'].map((way) => ({
  way, seconds: Math.round(middle(results.value.map((r) => r[way].seconds))), wrong: results.value.reduce((n, r) => n + r[way].wrong, 0),
})))
const table = computed(() => ['run;first;by hand (s);by hand wrong;pre-filled (s);pre-filled wrong',
  ...results.value.map((r, i) => [i + 1, HOW[r.first], r.hand.seconds, r.hand.wrong, r.prefilled.seconds, r.prefilled.wrong].join(';'))].join('\n'))

const copied = ref('')
async function copy() {
  try { await navigator.clipboard.writeText(table.value); copied.value = 'Copied.' } catch { copied.value = 'Copying is not allowed here. Select the text below.' }
}
const sure = ref(false)
function clear() {
  if (!sure.value) { sure.value = true; return }
  results.value = []; sure.value = false; copied.value = ''
  try { localStorage.removeItem(KEY) } catch { /* nothing was stored */ }
}
onUnmounted(() => clearInterval(clock))
</script>

<template>
  <main v-if="round < 0" class="wrap stack text-page">
    <header>
      <h1 class="display">How much time does it save?</h1>
      <p class="lead">Nobody has measured it with bank staff yet. This test does: the same eight fields, once typed by hand and once pre-filled, for two different made-up customers.</p>
    </header>

    <section v-if="round === -2" class="card">
      <h2>First round done</h2>
      <p>Take a breath. Next: <strong>{{ HOW[plan[1].way].toLowerCase() }}</strong>, with another customer. The clock starts when you tap.</p>
      <button class="btn btn-primary wide" @click="second">Start round 2</button>
    </section>
    <section v-else class="card">
      <h2>{{ results.length ? 'Run it again' : 'Two rounds, about five minutes' }}</h2>
      <p>Read the documents, complete the form, tap Finish. Work as carefully as with a real customer. The order is random, so practice does not favour one side.</p>
      <button class="btn btn-primary wide" @click="begin">Start round 1</button>
    </section>

    <section v-if="summary" class="card" aria-live="polite">
      <h2>{{ results.length }} {{ results.length === 1 ? 'run' : 'runs' }} on this device</h2>
      <table>
        <thead><tr><th scope="col"></th><th scope="col">Median time</th><th scope="col">Wrong values</th></tr></thead>
        <tbody><tr v-for="s in summary" :key="s.way"><th scope="row">{{ HOW[s.way] }}</th><td>{{ s.seconds }} s</td><td>{{ s.wrong }} of {{ results.length * 8 }}</td></tr></tbody>
      </table>
      <ul v-if="done.some((d) => d.wrong.length)" class="wrong">
        <template v-for="d in done" :key="d.way"><li v-for="w in d.wrong" :key="w.label">{{ HOW[d.way] }}, {{ w.label }}: “{{ w.got }}”, the document says “{{ w.truth }}”</li></template>
      </ul>
      <p class="fine">Results stay on this device. A few runs by one person prove little; ask at least five people who fill in such forms.</p>
      <div class="buttons"><button class="btn" @click="copy">Copy results</button><button class="btn" @click="clear">{{ sure ? 'Tap again to delete' : 'Delete results' }}</button></div>
      <p v-if="copied" class="fine" role="status">{{ copied }}</p>
      <pre v-if="copied.startsWith('Copying')">{{ table }}</pre>
    </section>
  </main>

  <main v-else class="test">
    <div class="papers">
      <div class="bar"><strong>{{ HOW[current.way] }}</strong><span class="mono">{{ Math.floor(seconds / 60) }}:{{ String(seconds % 60).padStart(2, '0') }}</span></div>
      <div class="seg" role="group" aria-label="Documents">
        <button v-for="d in customer.documents" :key="d" :aria-pressed="String(d === documentName)" @click="documentName = d">{{ LABEL[d.split('.')[0]] }}</button>
      </div>
      <div :key="documentName" class="paper" tabindex="0" aria-label="Document, scroll to read"><img :src="pageImage(`time_${current.customer}`, documentName, 1)" :alt="LABEL[documentName.split('.')[0]]" /></div>
    </div>
    <form class="fields" @submit.prevent="finish">
      <div v-for="f in customer.fields" :key="`${current.customer}-${f.id}`" :class="['field', { open: missing && isOpen(f) }]">
        <label :for="`t-${f.id}`">{{ f.label }}</label>
        <input :id="`t-${f.id}`" v-model="values[f.id]" class="input" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" />
        <div v-if="current.way === 'prefilled' && f.status === 'flagged'" class="note">
          <span>{{ f.note }}</span>
          <button type="button" class="btn" :aria-pressed="String(!!confirmed[f.id])" @click="confirmed[f.id] = true">{{ confirmed[f.id] ? '✓ Confirmed' : 'Value is correct' }}</button>
        </div>
      </div>
      <p v-if="missing" class="alert alert-error" role="alert">Fill in or confirm the marked fields first.</p>
      <button class="btn btn-primary wide">Finish</button>
    </form>
  </main>
</template>

<style scoped>
.wide { width: 100%; min-height: 48px; margin-top: var(--space-4); }
.buttons { display: flex; flex-wrap: wrap; gap: var(--space-2); margin-top: var(--space-4); }
.buttons .btn { flex: 1 1 auto; }
table { width: 100%; border-collapse: collapse; margin-bottom: var(--space-3); font-size: var(--text-md); }
th, td { padding: var(--space-3) 0; border-bottom: 1px solid var(--line-soft); text-align: right; font-weight: 500; }
th:first-child { text-align: left; }
.wrong { margin: 0 0 var(--space-3); padding-left: var(--space-5); }
.text-page .wrong li { font-size: var(--text-sm); overflow-wrap: anywhere; }
pre { overflow-x: auto; font-size: var(--text-xs); user-select: all; }
.test { max-width: 1100px; margin: 0 auto; }
.papers { position: sticky; top: 49px; z-index: 5; background: var(--surface); border-bottom: 1px solid var(--line); padding: var(--space-2) var(--space-4) var(--space-3); }
.bar { display: flex; justify-content: space-between; padding: var(--space-1) 0 var(--space-2); font-size: var(--text-md); }
.paper { height: 30vh; overflow: auto; margin-top: var(--space-2); border: 1px solid var(--line); border-radius: var(--radius-sm); }
.paper img { display: block; width: 175%; height: auto; }
.fields { padding: var(--space-4) var(--space-4) var(--space-10); display: flex; flex-direction: column; gap: var(--space-4); }
.field { display: flex; flex-direction: column; gap: var(--space-1); scroll-margin-top: 45vh; }
.field label { font-size: var(--text-sm); font-weight: 600; }
.field .input { width: 100%; scroll-margin-top: 45vh; }
.field.open .input { border-color: var(--error-ink); }
.note { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); padding: var(--space-3) var(--space-4); border-radius: var(--radius-md); background: var(--flag-note); color: var(--flag-note-ink); font-size: var(--text-sm); }
@media (min-width: 900px) {
  .test { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--space-6); padding: var(--space-6); align-items: start; }
  .papers { border: 1px solid var(--line); border-radius: var(--radius-lg); }
  .paper { height: 60vh; }
  .paper img { width: 130%; }
}
</style>
