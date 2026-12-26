import { reactive } from 'vue'
import { api } from './api.js'

export const session = reactive({ user: null, roles: [], mode: null, known: false })

// Only decides what is shown. The service checks every request itself.
export const may = (...roles) => roles.some((r) => session.roles.includes(r))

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
  const { continue_at: elsewhere } = await api.signOut()
  session.user = null
  if (elsewhere) window.location.assign(elsewhere) // the bank's sign-in server ends its session as well
  return Boolean(elsewhere)
}
