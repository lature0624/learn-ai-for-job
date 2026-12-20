<!-- M16 選擇題沉浸作答（2026-12-13）：一屏一題、場景背景、進度格、切題動畫；M16-3 看圖作答（題內圖片可放大，選項為「图 N」時直接點圖也能選）。
     M17-12：逐題限時，到時間自動提交當前所選；答完不能返回。題目由服務端一次只下發一題，計時以服務端為準。 -->
<template>
  <view class="ec">
    <view class="cells"><view v-for="i in run.total" :key="i" :class="['cell', { done: i - 1 < run.n, cur: i - 1 === run.n }]">{{ i }}</view></view>
    <view :class="['qt', { low: sec <= 5 }]"><view class="qbar"><view class="qf" :style="{ width: pct + '%' }"></view></view><text class="qsec">{{ sec }} 秒</text></view>
    <view :key="run.n" class="qcard">
      <text class="tag">{{ TYPE_NAME[it.type] || '' }}{{ it.type === 'multi' ? ' · 可选多个' : '' }}</text>
      <text class="q">{{ it.q }}</text>
      <ChoiceImages v-if="it.images" :images="it.images" :picked="picked" :pickable="byImg" @pick="tap" />
      <view v-for="(o, j) in byImg ? [] : it.options" :key="j" :class="['copt', { on: picked.includes(j) }]" @click="tap(j)">
        <view class="lt">{{ 'ABCDEF'[j] }}</view><text class="ot">{{ o }}</text>
      </view>
    </view>
    <view class="nav">
      <view :class="['nb main submit', { off: !picked.length || sent }]" @click="picked.length && send()">{{ run.n < run.total - 1 ? '提交，下一题' : '提交并交卷' }}</view>
    </view>
  </view>
</template>

<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import ChoiceImages from './ChoiceImages.vue'
import { imgIsOption, toggle, TYPE_NAME } from '../utils/practice.js'
import { store } from '../utils/session.js'
import { loadSfx, playFx } from '../utils/sfx.js'

const props = defineProps({ run: { type: Object, required: true }, fails: { type: Number, default: 0 } })
const emit = defineEmits(['answer'])
const it = computed(() => props.run.item)
const byImg = computed(() => imgIsOption(it.value))
const picked = ref([])
const ms = ref(0)
const sent = ref(false)
let got = 0
// 每次收到服務端的新狀態（換題或提交失敗後刷新）：重設倒計時；換題才清空所選
watch(() => props.run, (r, old) => {
  if (!old || old.n !== r.n) picked.value = []
  got = Date.now(); ms.value = r.left_ms; sent.value = false
}, { immediate: true })
const sec = computed(() => Math.ceil(ms.value / 1000))
const pct = computed(() => Math.max(0, Math.min(100, ms.value / (props.run.limit_sec * 10))))
const timer = setInterval(() => {
  ms.value = Math.max(0, props.run.left_ms - (Date.now() - got))
  if (ms.value <= 0) send()
}, 200)
watch(() => props.fails, () => setTimeout(() => { sent.value = false }, 2000)) // 網絡失敗：2 秒後可再交（時間已到則自動重交）
onUnmounted(() => clearInterval(timer))
function send() { if (!sent.value) { sent.value = true; playFx('tap', loadSfx(store)); emit('answer', props.run.n, picked.value) } }
function tap(j) { if (!sent.value) { picked.value = toggle(it.value.type, picked.value, j); playFx('snap', loadSfx(store)) } }
</script>

<style scoped>
.ec { display: flex; flex-direction: column; gap: 14px; }
.cells { display: flex; gap: 6px; } .cell { flex: 1; height: 32px; border-radius: 8px; display: flex; align-items: center; justify-content: center; font-size: 13px; color: #cbd5ea; background: rgba(255,255,255,.12); }
.cell.done { background: #2f6bff; color: #fff; } .cell.cur { box-shadow: 0 0 0 2px #ffd166; }
.qcard { padding: 18px 16px; border-radius: 18px; background: rgba(18,26,48,.82); border: 1px solid rgba(255,255,255,.16); display: flex; flex-direction: column; gap: 12px; animation: in .28s ease-out; }
@keyframes in { from { opacity: 0; transform: translateX(28px); } to { opacity: 1; transform: none; } }
.tag { align-self: flex-start; font-size: 12px; color: #1a1f26; background: #ffd166; padding: 2px 10px; border-radius: 10px; font-weight: 700; }
.q { font-size: 18px; line-height: 1.6; font-weight: 700; color: #fff; }
.copt { display: flex; align-items: center; gap: 12px; min-height: 52px; padding: 10px 12px; box-sizing: border-box; border-radius: 14px; background: rgba(255,255,255,.08); border: 1px solid rgba(255,255,255,.14); color: #e8edf8; transition: transform .12s, background .12s; }
.copt:active { transform: scale(.98); } .copt.on { background: #2459c4; border-color: #8cb4ff; }
.lt { width: 28px; height: 28px; flex-shrink: 0; border-radius: 8px; background: rgba(255,255,255,.16); display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 14px; } .copt.on .lt { background: #ffd166; color: #1a1f26; } .ot { font-size: 15px; line-height: 1.5; }
.qt { display: flex; align-items: center; gap: 10px; } .qbar { flex: 1; height: 8px; border-radius: 4px; overflow: hidden; background: rgba(255,255,255,.16); } .qf { height: 100%; background: #ffd166; transition: width .2s linear; } .qsec { min-width: 46px; text-align: right; font-size: 18px; font-weight: 700; color: #ffd166; font-variant-numeric: tabular-nums; } .qt.low .qf { background: #ff7a6b; } .qt.low .qsec { color: #ff9d92; }
.nav { display: flex; gap: 10px; } .nb { flex: 1; min-height: 48px; border-radius: 14px; display: flex; align-items: center; justify-content: center; background: rgba(255,255,255,.14); color: #fff; font-size: 15px; } .nb.main { flex: 2; background: #ffd166; color: #1a1f26; font-weight: 700; } .nb.off { opacity: .35; }
@media (prefers-reduced-motion: reduce) { .qcard { animation: none; } }
</style>
