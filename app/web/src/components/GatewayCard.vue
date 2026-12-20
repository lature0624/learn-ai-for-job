<!-- M11-4 考試 AI 通道卡片（2026-12-06）：作答中顯示；領取臨時令牌（明文只顯示一次，可複製）、Base URL、可用模型、
     用量進度、最近請求記錄、撤銷。後端開關 GATEWAY_OPEN 關閉時整張卡不顯示。不影響分數。 -->
<template>
  <view v-if="show" class="card">
    <view class="row">
      <text class="h2">考试 AI 通道</text>
      <text class="small" @click="fold = !fold">{{ fold ? '展开' : '收起' }}</text>
    </view>
    <template v-if="!fold">
      <text class="small">{{ GW_NOTE }}</text>
      <view class="kv"><text>Base URL</text><text class="mono">{{ st.base_url }}</text></view>
      <view class="row">
        <text class="link sm" @click="copy(st.base_url, 'Base URL')">复制 Base URL</text>
        <text class="link sm" @click="sample = !sample">{{ sample ? '收起示例' : '接入示例' }}</text>
      </view>
      <text v-if="sample" class="mono pre">{{ curlSample(st.base_url, (st.models || [])[0], '') }}</text>
      <template v-if="tok">
        <view class="kv"><text>令牌（只显示这一次）</text><text class="mono">{{ showTok ? tok : maskToken(tok) }}</text></view>
        <view class="row">
          <text class="link sm" @click="copy(tok, '令牌')">复制令牌</text>
          <text class="link sm" @click="showTok = !showTok">{{ showTok ? '隐藏' : '显示' }}</text>
        </view>
      </template>
      <template v-if="st.active">
        <view class="kv"><text>可用模型</text><text class="mono">{{ (st.models || []).join('、') || '暂无' }}</text></view>
        <view class="kv"><text>已用</text><text>{{ u.reqText }} · {{ u.tokText }}</text></view>
        <view class="bar"><view :class="['fill', { low: u.low }]" :style="{ width: u.pct + '%' }" /></view>
        <text v-if="!tok" class="small">令牌已领取（不再显示）。忘了可以重新领取，旧令牌会失效，用量不清零。</text>
      </template>
      <text v-if="err" class="small err-t">{{ err }}</text>
      <view :class="['btn', 'ghost', { off: busy }]" @click="issue">{{ st.active ? '重新领取令牌' : '领取令牌' }}</view>
      <template v-if="st.active">
        <view class="row">
          <text class="link sm" @click="load">刷新记录</text>
          <text class="link sm" @click="revoke">停用令牌</text>
        </view>
        <view v-for="(r, i) in rows" :key="i" class="log">
          <text class="small">{{ r.when }} · {{ r.model }} · <text :class="{ 'err-t': !r.ok }">{{ r.status }}</text> · {{ r.tokens }} tokens</text>
          <text v-if="r.q" class="small q">问：{{ r.q }}</text>
          <text v-if="r.a" class="small">答：{{ r.a }}</text>
        </view>
        <text v-if="!rows.length" class="small">还没有请求记录。</text>
      </template>
    </template>
  </view>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { call } from '../utils/session.js'
import { GW_NOTE, curlSample, gwVisible, logRow, maskToken, usageView } from '../utils/gateway.js'

const props = defineProps({ attemptId: { type: Number, required: true }, status: { type: String, default: '' } })
const st = ref(null)
const tok = ref('') // 明文令牌只存在內存，不落盤
const showTok = ref(false)
const fold = ref(false)
const sample = ref(false)
const err = ref('')
const busy = ref(false)
const show = computed(() => gwVisible(st.value, props.status))
const u = computed(() => usageView(st.value))
const rows = computed(() => ((st.value && st.value.logs) || []).slice(0, 10).map(logRow))
const base = () => `test/attempts/${props.attemptId}/gateway`

async function load() {
  try {
    st.value = await call('GET', `${base()}?script=hans`)
    err.value = ''
  } catch (e) { st.value = null } // 未開放或查不到：整卡不顯示
}
watch(() => props.attemptId, () => { tok.value = ''; load() }, { immediate: true })

async function issue() {
  if (busy.value) return
  busy.value = true
  try {
    const r = await call('POST', `${base()}?script=hans`)
    tok.value = r.token
    showTok.value = false
    await load()
  } catch (e) { err.value = e.message } finally { busy.value = false }
}

function revoke() {
  uni.showModal({
    title: '停用令牌',
    content: '停用后工具里的令牌立即失效，可以重新领取。',
    success: async (m) => {
      if (!m.confirm) return
      try { await call('DELETE', `${base()}?script=hans`); tok.value = ''; await load() } catch (e) { err.value = e.message }
    },
  })
}

function copy(text, what) {
  uni.setClipboardData({ data: text, success: () => uni.showToast({ title: `已复制${what}`, icon: 'none' }) })
}
</script>

<style scoped>
.card { margin: 10px 16px 0; padding: 14px; background: var(--panel); border-radius: 12px; border: 1px solid var(--line); display: flex; flex-direction: column; gap: 6px; }
.h2 { font-size: 15px; font-weight: 700; }
.row { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.small { font-size: 12px; color: var(--mut); line-height: 1.6; }
.kv { display: flex; flex-direction: column; font-size: 13px; color: var(--text); }
.mono { font-family: ui-monospace, Menlo, monospace; font-size: 12px; word-break: break-all; color: var(--text); }
.pre { white-space: pre-wrap; background: var(--sunk); padding: 6px; border-radius: 6px; }
.bar { height: 6px; background: var(--sunk); border-radius: 3px; overflow: hidden; }
.fill { height: 100%; background: var(--gold); }
.fill.low { background: var(--bad); }
.log { border-top: 1px solid var(--line); padding-top: 4px; display: flex; flex-direction: column; }
.q { color: var(--text); }
.err-t { color: var(--bad); }
.btn { width: 100%; text-align: center; padding: 8px 0; border-radius: 22px; font-size: 14px; box-sizing: border-box; margin-top: 4px; }
.btn.ghost { border: 1px solid var(--gold); color: var(--link); background: var(--panel); }
.btn.off { opacity: 0.5; }
.link { font-size: 13px; color: var(--link); text-align: center; }
.link.sm { font-size: 12px; }
</style>
