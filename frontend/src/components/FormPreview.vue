<script setup>
// The questionnaire the way it will be exported.
defineProps({
  caseId: { type: String, required: true },
  sections: { type: Array, required: true }, // [{ name, all: [fields] }]
  state: { type: String, required: true },
  approved: { type: Boolean, required: true },
})
</script>

<template>
  <article class="card preview" aria-label="Questionnaire preview">
    <header class="preview-head">
      <div><p class="eyebrow">KYC questionnaire · private customer</p><p class="preview-title">Know your customer</p></div>
      <p class="muted small right">Case {{ caseId }}<br />{{ state }}</p>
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
</template>

<style scoped>
.right { text-align: right; }
.preview { padding: var(--space-8) var(--space-10); display: flex; flex-direction: column; gap: var(--space-6); }
.preview-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--space-4); padding-bottom: var(--space-4); border-bottom: 2px solid var(--ink); }
.preview-title { font-family: var(--font-serif); font-size: 22px; font-weight: 600; margin-top: var(--space-1); }
.preview-group h3 { font-size: var(--text-sm); font-weight: 600; margin-bottom: var(--space-2); }
.preview-row { display: grid; grid-template-columns: minmax(140px, 220px) minmax(0, 1fr); gap: var(--space-4); padding: var(--space-2) 0; border-bottom: 1px solid var(--line-soft); font-size: var(--text-md); overflow-wrap: anywhere; }
.filled { font-weight: 500; }
.open { color: var(--flag-ink); font-style: italic; }

@media (max-width: 640px) {
  .preview { padding: var(--space-6); }
}
</style>
