import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './api'
import { useUserStore } from './stores/user'
import './style.css'

const pinia = createPinia()

// 401 → 清除本地 token 并跳登录（规范 §4：登录态失效跳转登录并清除本地 token）
setUnauthorizedHandler(() => {
  useUserStore(pinia).logout()
  const current = router.currentRoute.value
  if (current.name === 'login') return
  void router.replace({ name: 'login', query: { redirect: current.fullPath } })
})

createApp(App).use(pinia).use(router).mount('#app')
