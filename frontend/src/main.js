import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import CasesView from './views/CasesView.vue'
import ReviewView from './views/ReviewView.vue'
import '@fontsource-variable/inter/wght.css'
import '@fontsource-variable/source-serif-4/wght.css'
import '@fontsource-variable/jetbrains-mono/wght.css'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'cases', component: CasesView },
    { path: '/cases/:id', name: 'review', component: ReviewView, props: true },
  ],
})

createApp(App).use(router).mount('#app')
