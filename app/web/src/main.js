// Transkill 前端入口（2026-11-30 M0-4）
import { createSSRApp } from 'vue'
import App from './App.vue'

/** uni-app 要求導出 createApp */
export function createApp() {
  const app = createSSRApp(App)
  return { app }
}
