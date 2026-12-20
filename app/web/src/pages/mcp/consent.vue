<!-- 用途：M19 AI 工具連接的授權確認頁（2026-12-20）：由 /api/mcp/authorize 跳來，帶簽過名的 req；登錄後同意或拒絕，再跳回工具。 -->
<template>
  <view class="page">
    <template v-if="info">
      <text class="h1">让「{{ info.client }}」连接 Transkill？</text>
      <view class="box">
        <text class="li ok">✓ 看你正在做的协作题和材料</text>
        <text class="li ok">✓ 替你交成果</text>
        <text class="li">✕ 看不到手机号和个人资料</text>
        <text class="li">✕ 不能替你验收和交卷</text>
      </view>
      <text class="p">同意后会回到：{{ info.to }}。不是你自己发起的，请点拒绝。</text>
      <view :class="['g-btn', { off: busy }]" @click="answer(true)">同意</view>
      <view :class="['no', { off: busy }]" @click="answer(false)">拒绝</view>
    </template>
    <text v-if="over" class="p">可以回到你的 AI 工具了。</text>
    <text v-if="err" class="err">{{ err }}</text>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'

const req = ref('')
const info = ref(null)
const err = ref('')
const busy = ref(false)
const over = ref(false)

async function answer(allow) {
  if (busy.value) return
  busy.value = true
  try {
    const r = await call('POST', 'mcp/consent', { req: req.value, allow })
    info.value = null
    over.value = true
    window.location.href = r.to
  } catch (e) { err.value = e.message } finally { busy.value = false }
}
onLoad((q) => { try { req.value = decodeURIComponent((q && q.req) || '') } catch (e) { req.value = '' } })
onShow(async () => {
  if (over.value || !requireLogin(`/pages/mcp/consent?req=${encodeURIComponent(req.value)}`)) return
  try { info.value = await call('POST', 'mcp/request', { req: req.value }); err.value = '' } catch (e) { err.value = e.message }
})
</script>

<style scoped>
.page { min-height: 100vh; box-sizing: border-box; padding: 28px 16px; background: var(--bg); color: var(--text); display: flex; flex-direction: column; gap: 16px; }
.h1 { font-size: 24px; font-weight: 900; line-height: 1.35; word-break: break-word; } .p { font-size: 14px; line-height: 1.6; color: var(--mut); }
.box { padding: 16px; border-radius: 18px; background: var(--panel); display: flex; flex-direction: column; gap: 12px; } .li { font-size: 16px; color: var(--mut); } .li.ok { color: var(--text); }
.no { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 14px; background: var(--tint); font-weight: 700; } .off { opacity: .5; } .err { color: #ffb199; }
</style>
