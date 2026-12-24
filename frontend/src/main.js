import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import CasesView from './views/CasesView.vue'
import LoginView from './views/LoginView.vue'
import ReviewView from './views/ReviewView.vue'
import { loadSession, session } from './session.js'
import '@fontsource-variable/inter/wght.css'
import '@fontsource-variable/source-serif-4/wght.css'
import '@fontsource-variable/jetbrains-mono/wght.css'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: (to, from, saved) => saved || { top: 0 },
  routes: [
    { path: '/sign-in', name: 'sign-in', component: LoginView },
    { path: '/', name: 'cases', component: CasesView },
    { path: '/cases/:id', name: 'review', component: ReviewView, props: true },
  ],
})

router.beforeEach(async (to) => {
  if (to.name === 'sign-in') return true
  try {
    await loadSession()
  } catch {
    return true // the page itself shows that the service cannot be reached
  }
  return session.user ? true : { name: 'sign-in', query: { next: to.fullPath } }
})

createApp(App).use(router).mount('#app')
