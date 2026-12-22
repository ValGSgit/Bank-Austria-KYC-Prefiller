<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { signIn } from '../session.js'

const route = useRoute()
const router = useRouter()
const user = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await signIn(user.value, password.value)
    const next = String(route.query.next || '/')
    router.replace(next.startsWith('/') && !next.startsWith('//') ? next : '/')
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
      <label for="user">Name</label>
      <input id="user" v-model="user" class="input" autocomplete="username" maxlength="80" required />
      <label for="password">Password</label>
      <input id="password" v-model="password" class="input" type="password" autocomplete="current-password" maxlength="200" required />
      <button class="btn btn-primary" :aria-disabled="String(busy)">Sign in</button>
    </form>
  </main>
</template>

<style scoped>
.login { display: flex; justify-content: center; }
form { width: 100%; max-width: 400px; display: flex; flex-direction: column; gap: var(--space-3); }
label { font-size: var(--text-sm); font-weight: 600; }
.btn { margin-top: var(--space-3); }
</style>
