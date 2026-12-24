<script setup>
import { nextTick, ref } from 'vue'
import App from '../src/App.vue'
import HowItWorks from './HowItWorks.vue'
import Proof from './ProofPage.vue'
import TimeIt from './TimeIt.vue'

const TABS = [['try', 'Try it'], ['how', 'How'], ['proof', 'Proof'], ['time', 'Time it']]
const tab = ref('try')
const scrolled = {}

async function open(id) {
  scrolled[tab.value] = window.scrollY
  tab.value = id
  await nextTick()
  window.scrollTo(0, scrolled[id] || 0)
}
</script>

<template>
  <nav class="tabs" aria-label="Page">
    <button v-for="[id, label] in TABS" :key="id" :aria-current="tab === id ? 'page' : undefined" @click="open(id)">{{ label }}</button>
  </nav>
  <div v-show="tab === 'try'"><App /></div>
  <HowItWorks v-if="tab === 'how'" />
  <Proof v-if="tab === 'proof'" />
  <TimeIt v-if="tab === 'time'" />
</template>

<style scoped>
.tabs { position: sticky; top: 0; z-index: 10; display: flex; justify-content: center; background: var(--surface); border-bottom: 1px solid var(--line); }
.tabs button {
  flex: 1 1 0; max-width: 200px; min-height: 48px; border: 0; border-bottom: 3px solid transparent; background: transparent;
  color: var(--muted); font-size: var(--text-md); font-weight: 600; cursor: pointer;
}
.tabs button[aria-current] { color: var(--ink); border-bottom-color: var(--brand); }
</style>

<style>
.text-page { max-width: 760px; }
.text-page p, .text-page li { font-size: var(--text-lg); line-height: 1.5; }
.text-page h2 { font-size: 20px; font-weight: 600; margin-bottom: var(--space-3); }
.text-page .lead { color: var(--ink-2); margin-top: var(--space-3); }
.text-page section p + p { margin-top: var(--space-3); }
.text-page .fine { font-size: var(--text-sm); color: var(--muted); }
@media (max-width: 640px) { .text-page.wrap { padding: var(--space-6) var(--space-5) var(--space-10); } }
</style>
