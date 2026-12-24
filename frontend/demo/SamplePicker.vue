<script setup>
import { sampleFiles } from './data.js'

defineProps({ disabled: Boolean })
const emit = defineEmits(['pick'])
const SAMPLES = [
  { id: 'scan', title: 'Office scans', hint: 'Tilted, blurred and noisy' },
  { id: 'problem', title: 'Papers that do not fit', hint: 'Four problems to find' },
  { id: 'photo', title: 'Phone photos', hint: 'Real form layout, at an angle' },
  { id: 'locked', title: 'Locked PDF', hint: 'Must be refused' },
]
</script>

<template>
  <div class="samples">
    <button v-for="s in SAMPLES" :key="s.id" type="button" :disabled="disabled" @click="emit('pick', { files: () => sampleFiles(s.id) })">
      <span class="name">{{ s.title }}</span><span class="hint">{{ s.hint }}</span>
    </button>
  </div>
  <p class="note">Tap a sample set. The real service read these made-up documents beforehand; this page cannot read your own files.</p>
</template>

<style scoped>
.samples { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); }
.samples button {
  min-height: 64px; padding: var(--space-3) var(--space-4); text-align: left; cursor: pointer; color: var(--ink);
  display: flex; flex-direction: column; gap: 2px; border: 1px solid var(--field-line); border-radius: var(--radius-lg); background: var(--surface);
}
.name { font-size: var(--text-md); font-weight: 600; }
.hint, .note { font-size: var(--text-xs); color: var(--muted); }
</style>
