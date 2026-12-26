<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import { signIn } from '../session.js'

const PROBLEMS = {
  role: 'You are signed in at the bank, but have no role in this application. Ask for one of the KYC roles.',
  failed: 'The sign-in did not work. Try again. If it keeps failing, tell your IT support.',
}

const route = useRoute()
const router = useRouter()
const sso = ref(null) // null until the service has answered
const user = ref('')
const password = ref('')
const error = ref(PROBLEMS[route.query.problem] || '')
const busy = ref(false)

const target = computed(() => {
  const next = String(route.query.next || '/')
  return next.startsWith('/') && !next.startsWith('//') ? next : '/'
})

onMounted(async () => {
  try {
    sso.value = (await api.signInMethod()).sso
  } catch (e) {
    error.value = e.message
  }
})

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await signIn(user.value, password.value)
    router.replace(target.value)
  } catch (e) {
    error.value = e.message
    password.value = ''
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="wrap login">
    <form class="card" @submit.prevent="submit">
      <h1 class="display">Sign in</h1>
      <p v-if="error" role="alert" class="alert alert-error">{{ error }}</p>
      <template v-if="sso">
        <p class="muted">Use your bank account. This application never sees your password.</p>
        <a class="btn btn-primary" :href="api.ssoUrl(target)">Sign in with Bank Austria</a>
      </template>
      <template v-else-if="sso === false">
        <label for="user">Name</label>
        <input id="user" v-model="user" class="input" autocomplete="username" maxlength="80" required />
        <label for="password">Password</label>
        <input id="password" v-model="password" class="input" type="password" autocomplete="current-password" maxlength="200" required />
        <button class="btn btn-primary" :aria-disabled="String(busy)">Sign in</button>
      </template>
    </form>
  </main>
</template>

<style scoped>
.login { display: flex; justify-content: center; }
form { width: 100%; max-width: 400px; display: flex; flex-direction: column; gap: var(--space-3); }
label { font-size: var(--text-sm); font-weight: 600; }
.btn { margin-top: var(--space-3); }
</style>
