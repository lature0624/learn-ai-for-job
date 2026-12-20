<!-- M16 結算頭圖（2026-12-13）：得分環從 0 轉到實際分數，過關時放光。系統要求減少動態效果時直接顯示。 -->
<template>
  <div :class="['hero', tone]">
    <div v-if="tone === 'pass'" class="rays" />
    <svg v-if="score !== null" class="ring" viewBox="0 0 120 120">
      <circle cx="60" cy="60" r="52" class="bg" /><circle cx="60" cy="60" r="52" class="fg" :stroke-dasharray="C" :stroke-dashoffset="C * (1 - shown / 100)" />
    </svg>
    <div v-if="score !== null" class="num">{{ Math.round(shown) }}</div>
    <div class="t">{{ title }}</div>
    <div v-if="sub" class="s">{{ sub }}</div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { browserEnv, shouldAnimate } from '../utils/sfx.js'

const props = defineProps({ tone: { type: String, default: 'wait' }, score: { type: Number, default: null }, title: { type: String, default: '' }, sub: { type: String, default: '' } })
const C = 2 * Math.PI * 52
const shown = ref(0)
let raf = 0
onMounted(() => {
  if (props.score === null) return
  if (!shouldAnimate(browserEnv()) || typeof requestAnimationFrame !== 'function') { shown.value = props.score; return }
  const t0 = performance.now()
  const step = (now) => {
    const k = Math.min(1, (now - t0) / 900)
    shown.value = props.score * (1 - (1 - k) ** 3)
    if (k < 1) raf = requestAnimationFrame(step)
  }
  raf = requestAnimationFrame(step)
})
onBeforeUnmount(() => raf && cancelAnimationFrame(raf))
</script>

<style scoped>
.hero { position: relative; overflow: hidden; display: flex; flex-direction: column; align-items: center; padding: 26px 16px 22px; color: #fff; background: radial-gradient(circle at 50% 20%, #2a3a66, #0d1428 75%); }
.hero.pass { background: radial-gradient(circle at 50% 25%, #1f6f52, #0b1f2a 78%); }
.hero.fail { background: radial-gradient(circle at 50% 20%, #5b3550, #141226 78%); }
.rays { position: absolute; left: 50%; top: 90px; width: 560px; height: 560px; margin: -280px 0 0 -280px; background: repeating-conic-gradient(rgba(255,226,150,.16) 0 9deg, transparent 9deg 22deg); border-radius: 50%; animation: spin 24s linear infinite; -webkit-mask: radial-gradient(circle, #000 10%, transparent 65%); mask: radial-gradient(circle, #000 10%, transparent 65%); }
@keyframes spin { to { transform: rotate(360deg); } }
.ring { width: 120px; height: 120px; transform: rotate(-90deg); position: relative; } .ring circle { fill: none; stroke-width: 9; } .bg { stroke: rgba(255,255,255,.14); } .fg { stroke: #ffd166; stroke-linecap: round; }
.num { position: absolute; top: 26px; height: 120px; display: flex; align-items: center; font-size: 38px; font-weight: 800; font-variant-numeric: tabular-nums; }
.t { position: relative; margin-top: 10px; text-align: center; text-wrap: balance; font-size: 24px; font-weight: 800; } .s { position: relative; margin-top: 4px; font-size: 13px; color: #d5deee; text-align: center; line-height: 1.6; }
@media (prefers-reduced-motion: reduce) { .rays { animation: none; } }
</style>
