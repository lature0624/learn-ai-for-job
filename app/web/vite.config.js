// PathPilot 前端 Vite 配置（2026-11-30 M0-4）：uni 插件；開發時 /api 代理到本機 FastAPI 8710
import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'

export default defineConfig({
  plugins: [uni()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8710' },
  },
})
