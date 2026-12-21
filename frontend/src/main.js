import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import CasesView from './views/CasesView.vue'
import ReviewView from './views/ReviewView.vue'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'cases', component: CasesView },
    { path: '/cases/:id', name: 'review', component: ReviewView, props: true },
  ],
})

createApp(App).use(router).mount('#app')
