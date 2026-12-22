import { reactive } from 'vue'
import { api } from './api.js'

export const session = reactive({ user: null, mode: null, known: false })

export async function loadSession() {
  if (session.known) return
  try {
    Object.assign(session, await api.session())
  } catch (e) {
    if (e.status !== 401) throw e
  }
  session.known = true
}

export async function signIn(user, password) {
  Object.assign(session, await api.signIn(user, password), { known: true })
}

export async function signOut() {
  await api.signOut()
  session.user = null
}
