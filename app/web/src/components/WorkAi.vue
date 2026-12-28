<!-- 用途：M19-11 48 小時作品題「交给你的 AI」（2026-12-29）：複製一句話給已連接的 AI，它經 MCP 傳成品、寫說明；每 5 秒看一次有沒有交來，
     用戶點「用这一版」才填進草稿。沒有連接時可整段複製任務，做好後在下面自己上傳。 -->
<template>
  <view class="card">
    <text class="h2">交给你的 AI</text>
    <template v-if="fresh">
      <text class="li">AI 交了第 {{ ai.n }} 版：{{ sum.files }} 个成品文件，说明 {{ sum.note }} 字</text>
      <text v-if="ai.say" class="small">{{ ai.say }}</text>
      <view class="btn primary sm" @click="emit('use', ai)">用这一版</view>
    </template>
    <text v-else-if="ai" class="small">已用第 {{ ai.n }} 版。请往下逐项验收，不满意就让 AI 改了再交。</text>
    <template v-if="grants === null || grants.length">
      <text class="line">{{ ASK_AI }}</text>
      <view :class="['btn', 'sm', fresh ? 'ghost' : 'primary']" @click="copy(ASK_AI)">复制</view>
    </template>
    <view v-else class="btn primary sm" @click="toLink">连接我的 AI</view>
    <text class="alt" @click="copy(workPrompt(a))">没有连接？复制任务给任何 AI</text>
  </view>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { call } from '../utils/session.js'
import { ASK_AI } from '../utils/mcp.js'
import { aiFresh, aiSummary, workPrompt } from '../utils/work.js'

const props = defineProps({ a: { type: Object, required: true }, used: { type: Number, default: 0 }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['use', 'work'])
const ai = computed(() => (props.a.work && props.a.work.draft_ai) || null)
const fresh = computed(() => aiFresh(props.a.work, props.used))
const sum = computed(() => aiSummary(ai.value))
const grants = ref(null)
let timer = null
let asking = false

const copy = (data) => uni.setClipboardData({ data, showToast: false, success: () => uni.showToast({ title: '已复制', icon: 'none' }) })
const toLink = () => uni.navigateTo({ url: '/pages/mcp/index' })
async function loadGrants() { try { grants.value = (await call('GET', 'mcp/grants')).grants } catch (e) { /* 取不到時照常顯示複製那句話 */ } }
async function poll() {
  if (asking || props.locked || document.hidden) return
  asking = true
  try {
    if (grants.value && !grants.value.length) await loadGrants()
    const d = await call('GET', `test/attempts/${props.a.id}/uploads?script=hans`)
    if (!props.locked) emit('work', d.work)
  } catch (e) { /* 下次再看 */ } finally { asking = false }
}
onMounted(() => { loadGrants(); timer = setInterval(poll, 5000) })
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.h2 { font-size: 15px; font-weight: 700; } .li { font-size: 14px; line-height: 1.6; } .small { font-size: 12px; line-height: 1.6; color: var(--mut); }
.line { padding: 12px; border-radius: 10px; border: 1px solid var(--line); font-size: 14px; line-height: 1.6; }
.btn { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 22px; font-size: 15px; } .btn.primary { background: var(--gold); color: var(--ink); font-weight: 700; } .btn.ghost { border: 1px solid var(--gold); color: var(--link); }
.alt { min-height: 40px; line-height: 40px; text-align: center; font-size: 14px; color: var(--link); }
</style>
