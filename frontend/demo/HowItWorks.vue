<script setup>
import { computed, ref, shallowRef } from 'vue'
import { fullReading, pageImage } from './data.js'

const EXAMPLES = [
  { label: 'Phone photo', sample: 'photo', field: 'address' },
  { label: 'Passport number', sample: 'scan', field: 'id_number' },
  { label: 'Two addresses', sample: 'scan', field: 'address' },
  { label: 'Number does not match', sample: 'problem', field: 'id_number' },
  { label: 'Hidden text', sample: 'problem', field: 'address' },
  { label: 'Another person', sample: 'problem', field: 'full_name' },
]
const chosen = shallowRef(EXAMPLES[0])
const shape = ref(1.414)

const field = computed(() => fullReading(chosen.value.sample).case.fields.find((f) => f.id === chosen.value.field))
const image = computed(() => pageImage(chosen.value.sample, field.value.source.document, field.value.source.page))
const view = computed(() => {
  const [x0, y0, x1, y1] = field.value.source.box
  const x = Math.max(0, x0 - 0.02), y = Math.max(0, y0 - 0.004)
  const w = Math.min(1 - x, x1 - x0 + 0.04), h = Math.min(1 - y, y1 - y0 + 0.008)
  return {
    mark: { left: `${x * 100}%`, top: `${(y - 0.004) * 100}%`, width: `${w * 100}%`, height: `${(h + 0.008) * 100}%` },
    frame: { aspectRatio: `${w / (h * shape.value)}` },
    crop: { width: `${100 / w}%`, left: `${(-x / w) * 100}%`, transform: `translateY(${-y * 100}%)` },
  }
})
const ok = computed(() => field.value.status === 'auto')
const DOC = { passport: 'passport', meldezettel: 'Meldezettel', payslip: 'payslip' }
const isPhoto = computed(() => chosen.value.sample === 'photo')
</script>

<template>
  <main class="wrap stack text-page">
    <header>
      <h1 class="display">From a scan to the form</h1>
      <p class="lead">Staff upload the customer's documents. The service fills in what it can prove, says where each value comes from, and asks a person about the rest.</p>
    </header>

    <section class="card">
      <h2>Follow one value</h2>
      <div class="choices" role="group" aria-label="Example">
        <button v-for="e in EXAMPLES" :key="e.label" class="chip" :aria-pressed="String(e === chosen)" @click="chosen = e">{{ e.label }}</button>
      </div>

      <ol class="trace">
        <li>
          <h3>Find the line on the page</h3>
          <div class="sheet"><div class="whole">
            <img :src="image" :alt="`Sample ${DOC[field.source.doc_type]}`" @load="shape = $event.target.naturalHeight / $event.target.naturalWidth" />
            <span class="mark" :style="view.mark"></span>
          </div></div>
          <p v-if="isPhoto">The photo was taken at an angle and had a shadow. The service found the page, laid it flat and evened the light.</p>
          <p class="fine">Made-up {{ DOC[field.source.doc_type] }}, page {{ field.source.page }}, line {{ field.source.line }}</p>
        </li>
        <li>
          <h3>Read it</h3>
          <div class="crop" :style="view.frame"><img :src="image" alt="The line, enlarged" :style="view.crop" /></div>
          <p>Text the service got: <span class="read">{{ field.source.text }}</span></p>
        </li>
        <li>
          <h3>Check it against the other evidence</h3>
          <p v-if="ok && chosen.field !== 'id_number'">Two reading engines agree, and nothing speaks against it.</p>
          <p v-else-if="ok">The same number is in the two code lines at the bottom of the passport, and their check digits fit.</p>
          <p v-else>{{ field.note }}</p>
        </li>
        <li>
          <h3>Put it in the form</h3>
          <div class="result">
            <span><span class="fine">{{ field.label }}</span><strong>{{ field.value }}</strong></span>
            <span :class="['badge', ok ? 'badge-auto' : 'badge-flagged']">{{ ok ? 'Auto-filled' : 'Check' }}</span>
          </div>
          <p class="fine">{{ ok ? 'Staff can still change it.' : 'The case cannot be approved until a person has confirmed or corrected this.' }}</p>
        </li>
      </ol>
    </section>

    <section class="card">
      <h2>The rules behind it</h2>
      <ul class="rules">
        <li><strong>Every value shows its origin.</strong> A document line, or “entered by staff”.</li>
        <li><strong>Two engines read every scanned line.</strong> Where they differ, a person looks.</li>
        <li><strong>Doubt goes to a person.</strong> Open fields block approval in the service itself, not only on the screen.</li>
        <li><strong>Every action is logged.</strong> Who changed, confirmed, approved or exported, and when.</li>
        <li><strong>Everything can run on the bank's own machines.</strong> Text recognition is free and offline. A language model is optional, switched off, and may only point at words in a document.</li>
        <li><strong>Uploads are opened in a separate process</strong> that has no keys and no customer data, then deleted.</li>
      </ul>
    </section>
  </main>
</template>

<style scoped>
.choices { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.trace { list-style: none; counter-reset: step; margin: var(--space-6) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-6); }
.trace li { counter-increment: step; display: flex; flex-direction: column; gap: var(--space-3); min-width: 0; }
h3 { font-size: var(--text-lg); font-weight: 600; }
h3::before { content: counter(step) '  '; color: var(--brand); white-space: pre; }
.whole { position: relative; }
.sheet { max-height: 260px; overflow: hidden; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.sheet img { display: block; width: 100%; height: auto; }
.mark { position: absolute; box-sizing: border-box; border: 2px solid var(--flag-line); border-radius: 4px; background: rgba(255, 213, 79, 0.25); }
.crop { position: relative; overflow: hidden; border: 2px solid var(--flag-line); border-radius: var(--radius-sm); }
.crop img { position: absolute; top: 0; height: auto; max-width: none; }
.read { font-family: var(--font-mono); font-size: var(--text-sm); overflow-wrap: anywhere; }
.result { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) var(--space-4); border: 1px solid var(--field-line); border-radius: var(--radius-md); }
.result strong { display: block; font-weight: 600; }
.rules { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--space-4); }
</style>
