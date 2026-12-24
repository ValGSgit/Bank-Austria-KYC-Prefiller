<script setup>
// The uploaded documents. Shows the page the selected field was read from and marks the line.
import { computed, ref, watch } from 'vue'
import { api } from '../api.js'
import { markStyle } from '../close-up.js'
import { docLabel, readFrom } from '../wording.js'
import CloseUp from './CloseUp.vue'

const props = defineProps({
  caseId: { type: String, required: true },
  documents: { type: Array, required: true },
  field: { type: Object, default: undefined },
})

const name = ref(props.documents[0]?.name)
const page = ref(1)
const showText = ref(false)

const source = computed(() => readFrom(props.field))
watch(() => props.field?.id, () => {
  if (source.value) open(source.value.document, source.value.page)
}, { immediate: true })

function open(document, number = 1) {
  name.value = document
  page.value = number
}

const doc = computed(() => props.documents.find((d) => d.name === name.value))
const image = computed(() => api.pageUrl(props.caseId, props.documents.indexOf(doc.value), page.value))
const box = computed(() => (source.value?.document === name.value && source.value.page === page.value ? source.value.box : null))
const isSource = (line) => source.value?.document === name.value && source.value.page === line.page && source.value.line === line.line

const note = computed(() => {
  if (!props.field) return ''
  const label = props.field.label
  if (!source.value) return `“${label}” is not in any document. Fill it in from the customer conversation.`
  if (source.value.document !== name.value) return `“${label}” was read from ${source.value.document}.`
  return props.field.source ? `Highlighted: where “${label}” comes from.` : 'Highlighted: what the document says. Staff entered a different value.'
})
</script>

<template>
  <section class="card viewer" aria-label="Source documents">
    <h2 class="title">Source documents</h2>
    <div class="seg" role="group" aria-label="Documents">
      <button v-for="d in documents" :key="d.name" :aria-pressed="String(d.name === name)" @click="open(d.name)">{{ docLabel(documents, d) }}</button>
    </div>
    <div v-if="doc" class="page">
      <div class="page-head">
        <span class="doc-title">{{ doc.name }}</span>
        <button v-if="doc.pages" class="link" @click="showText = !showText">{{ showText ? 'Show page' : 'Show text' }}</button>
        <span v-else class="muted small">{{ doc.lines.length }} lines</span>
      </div>
      <template v-if="doc.pages && !showText">
        <CloseUp v-if="box" class="line-image" :page="image" :box="box" />
        <div class="sheet">
          <img :src="image" :alt="`${doc.name}, page ${page}`" />
          <span v-if="box" class="mark" :style="markStyle(box)"></span>
        </div>
        <div v-if="doc.pages > 1" class="pager">
          <button class="btn" :disabled="page <= 1" @click="page--">Previous</button>
          <span class="muted small">Page {{ page }} of {{ doc.pages }}</span>
          <button class="btn" :disabled="page >= doc.pages" @click="page++">Next</button>
        </div>
      </template>
      <template v-else>
        <div v-for="l in doc.lines" :key="`${l.page}-${l.line}`" :class="['line', { hit: isSource(l) }]">
          <span class="line-no">{{ l.line }}</span><span class="line-text">{{ l.text }}</span>
        </div>
      </template>
    </div>
    <p class="muted small">{{ note }}</p>
  </section>
</template>

<style scoped>
.viewer { display: flex; flex-direction: column; gap: var(--space-4); }
.page { border: 1px solid var(--line-soft); border-radius: var(--radius-md); background: var(--surface-2); padding: var(--space-5); display: flex; flex-direction: column; gap: 2px; }
.page-head { display: flex; justify-content: space-between; gap: var(--space-3); padding-bottom: var(--space-3); margin-bottom: var(--space-2); border-bottom: 1px solid var(--line-soft); }
.doc-title { font-family: var(--font-serif); font-size: var(--text-lg); font-weight: 600; }
.line-image { margin-bottom: var(--space-3); }
.sheet { position: relative; border: 1px solid var(--line-soft); line-height: 0; }
.sheet img { width: 100%; height: auto; }
.mark { position: absolute; box-sizing: border-box; border: 2px solid var(--flag-line); border-radius: 4px; background: rgba(255, 213, 79, 0.25); pointer-events: none; }
.pager { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); margin-top: var(--space-3); }
.pager .btn:disabled { color: var(--placeholder); cursor: default; }
.line { display: grid; grid-template-columns: 28px minmax(0, 1fr); gap: var(--space-3); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); }
.line.hit { background: var(--flag-bg); box-shadow: inset 0 0 0 1.5px var(--flag-line); }
.line-no { font-size: 11px; color: var(--placeholder); text-align: right; padding-top: 2px; }
.line-text { font-family: var(--font-mono); font-size: var(--text-sm); overflow-wrap: anywhere; }
</style>
