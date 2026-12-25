<script setup>
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { session, signOut } from './session.js'

const TAGS = { demo: 'Prototype for Bank Austria · sample data only', pilot: 'Pilot for Bank Austria', production: 'Bank Austria' }

const router = useRouter()
const initials = computed(() => (session.user || '').split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase())

async function leave() {
  if (!(await signOut())) router.push({ name: 'sign-in' })
}
</script>

<template>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <RouterLink to="/" class="product">KYC Pre-fill</RouterLink>
        <span v-if="session.mode" class="tag">{{ TAGS[session.mode] }}</span>
      </div>
      <span v-if="session.user" class="user">
        <span class="avatar" aria-hidden="true">{{ initials }}</span><span class="name">{{ session.user }}</span>
        <button v-if="session.mode !== 'demo'" class="leave" @click="leave">Sign out</button>
      </span>
    </div>
  </header>
  <RouterView />
</template>

<style scoped>
.topbar { background: var(--header); color: #fff; border-bottom: 3px solid var(--brand); }
.topbar-inner {
  max-width: 1360px; margin: 0 auto; padding: var(--space-3) var(--space-8); min-height: 60px; box-sizing: border-box;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-4);
}
.brand { display: flex; align-items: baseline; gap: var(--space-3); flex-wrap: wrap; }
.product { color: #fff; text-decoration: none; font-weight: 600; font-size: var(--text-lg); letter-spacing: 0.01em; }
.product:hover { color: #fff; }
.tag { font-size: var(--text-xs); color: var(--header-muted); }
.user { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-sm); color: var(--header-ink); }
.leave { min-height: 44px; border: 0; background: transparent; color: var(--header-ink); font-size: var(--text-sm); text-decoration: underline; cursor: pointer; }
.avatar {
  width: 32px; height: 32px; border-radius: 50%; background: #3a3a3c; color: #fff;
  display: flex; align-items: center; justify-content: center; font-size: var(--text-xs); font-weight: 600;
}
@media (max-width: 640px) {
  .topbar-inner { padding: var(--space-2) var(--space-5); flex-wrap: nowrap; gap: var(--space-3); }
  .brand { flex-direction: column; gap: 2px; }
  .user { flex: none; }
  .user .name { display: none; }
}
</style>
