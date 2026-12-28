<!-- 用途：M19-4 協作題練習（2026-12-20）：和考試同一套流程，不計分、可重複；交完看逐項講評，再來一題或去考試。參數 skill＝技能編號。 -->
<template>
  <view class="page">
    <view v-if="err" class="err"><text>{{ err }}</text><text v-if="!p" class="alt" @click="start()">重试</text></view>
    <template v-if="p">
      <view class="top"><text class="h1">{{ p.mcp.title }}</text><text class="tag">练习</text></view>
      <view v-if="p.exam" class="err">你有一道协作题考试还没交卷，AI 现在领到的是考试题。</view>
      <template v-if="p.status === 'active'">
        <McpTask :key="p.id" :aid="p.id" :m="p.mcp" :base="`mcp/practice/${p.id}`" :locked="busy" @run="run" @refresh="refresh" />
        <text class="alt" @click="swap">换一题</text>
      </template>
      <template v-else>
        <text class="res">{{ p.result.passed ? '做对了！' : `做对 ${good} / ${p.result.checks.length}` }}</text>
        <SimChecks :checks="p.result.checks" />
        <view class="g-btn" @click="start()">再来一题</view>
        <view class="g-btn line" @click="toSkill">去考试</view>
      </template>
    </template>
    <view v-else-if="!err" class="alt">加载中…</view>
  </view>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { call, requireLogin } from '../../utils/session.js'
import { coopUrl } from '../../utils/mcp.js'
import McpTask from '../../components/McpTask.vue'
import SimChecks from '../../components/SimChecks.vue'

const skill = ref('')
const p = ref(null)
const err = ref('')
const busy = ref(false)
const good = computed(() => p.value.result.checks.filter((c) => c.ok).length)

// 換題和交卷後回到頂部，先看到標題和結果
watch(() => p.value && `${p.value.id}${p.value.status}`, () => nextTick(() => uni.pageScrollTo({ scrollTop: 0, duration: 0 })))

async function send(method, path, body) {
  if (busy.value) return
  busy.value = true
  err.value = ''
  try { p.value = (await call(method, `mcp/practice${path}?script=hans`, body)).practice } catch (e) { err.value = e.message }
  finally { busy.value = false }
}
const start = (fresh = false) => send('POST', '', { skill: skill.value, fresh })
const run = (step, body) => send('POST', `/${p.value.id}/${step}`, body)
/** 等 AI 交成果時定時查；用戶正在提交時不查，免得舊狀態蓋掉新狀態。 */
async function refresh() {
  const id = p.value.id
  if (busy.value) return
  try {
    const r = (await call('GET', `mcp/practice/${id}?script=hans`)).practice
    if (!busy.value && p.value.id === id && p.value.status === 'active') { p.value = r; err.value = '' }
  } catch (e) { err.value = e.message }
}
function swap() {
  uni.showModal({ title: '换一题', content: '这一题的进度会丢掉，确定换？', success: (x) => { if (x.confirm) start(true) } })
}
const toSkill = () => uni.redirectTo({ url: `/pages/skills/detail?code=${encodeURIComponent(skill.value)}` })

onLoad((q) => { skill.value = (q && q.skill) || '' })
onShow(() => { if (requireLogin(coopUrl(skill.value)) && !p.value) start() })
</script>

<style scoped>
.page { min-height: 100vh; box-sizing: border-box; max-width: 720px; margin: 0 auto; padding: 18px 16px 40px; background: var(--bg); color: var(--text); display: flex; flex-direction: column; gap: 14px; }
.top { display: flex; align-items: center; gap: 10px; } .h1 { flex: 1; font-size: 22px; font-weight: 900; } .tag { padding: 4px 10px; border-radius: 10px; background: var(--tint); font-size: 13px; font-weight: 700; }
.err { display: flex; flex-direction: column; color: #ffb199; font-size: 14px; line-height: 1.6; } .alt { min-height: 44px; line-height: 44px; text-align: center; font-size: 14px; color: var(--link); }
.res { text-align: center; font-size: 24px; font-weight: 900; }
</style>
