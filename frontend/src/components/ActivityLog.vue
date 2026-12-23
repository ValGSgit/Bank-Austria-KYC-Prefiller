<script setup>
import { computed } from 'vue'
import { actionText } from '../wording.js'

const props = defineProps({ audit: { type: Array, required: true }, fields: { type: Array, required: true } })

const entries = computed(() => {
  const label = Object.fromEntries(props.fields.map((f) => [f.id, f.label]))
  return props.audit.toReversed().map((entry) => ({
    time: new Date(entry.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
    who: entry.actor,
    what: actionText(entry, label[entry.field]),
  }))
})
</script>

<template>
  <section class="card activity" aria-label="Activity">
    <div class="row-between"><h2 class="title">Activity</h2><span class="muted small">Audit log, newest first</span></div>
    <ol>
      <li v-for="(e, i) in entries" :key="i"><span class="mono muted">{{ e.time }}</span><span><strong>{{ e.who }}</strong> {{ e.what }}</span></li>
    </ol>
  </section>
</template>

<style scoped>
.activity { display: flex; flex-direction: column; gap: var(--space-4); }
ol { list-style: none; margin: 0; padding: 0; }
li { display: grid; grid-template-columns: 48px minmax(0, 1fr); gap: var(--space-3); padding: var(--space-3) 0; border-top: 1px solid var(--chip); font-size: var(--text-sm); color: var(--ink-2); overflow-wrap: anywhere; }
strong { color: var(--ink); font-weight: 600; }
</style>
