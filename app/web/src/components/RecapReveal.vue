<!-- M17-12b 數據復盤的講評（2026-12-14）：曲線上標出真正的掉點和自己標的位置，列出原因、改法和各步對比。正式題結果頁和訓練場共用。 -->
<template>
  <div class="rv">
    <div class="h">留存曲线</div>
    <RecapCurve :curve="m.curve" :usual="m.usual" :marks="m.mine.map((t, i) => ({ t, n: i + 1 }))" :spans="m.drops" />
    <div class="lg">{{ m.mine.length ? '数字是你标的位置，红色区域是真正的掉点。' : '红色区域是真正的掉点，你没有标。' }}</div>
    <div v-for="(d, i) in m.drops" :key="i" class="one">
      <div class="fr"><StoryFrame :pic="segOf(d)" :cell="segOf(d).cell" /></div>
      <div class="tx"><b>第 {{ d.a }}～{{ d.b }} 秒</b><span>“{{ segOf(d).text }}”</span><span>原因：{{ d.cause }}</span><span>改法：{{ d.fix }}</span></div>
    </div>
    <template v-if="m.steps.length">
      <div class="h">各步和平时比</div>
      <div v-for="s in m.steps" :key="s.name" :class="['st', { low: s.low }]">
        <div class="n">{{ s.name }}{{ s.low ? ' · 偏低' : '' }}</div>
        <div class="bar"><i :style="{ width: bar(s, s.me) }"></i></div><em>这条 {{ s.me.toFixed(1) }}%</em>
        <div class="bar u"><i :style="{ width: bar(s, s.usual) }"></i></div><em>平时 {{ s.usual.toFixed(1) }}%</em>
      </div>
    </template>
  </div>
</template>

<script setup>
import RecapCurve from './RecapCurve.vue'
import StoryFrame from './StoryFrame.vue'
import { segAt } from '../utils/simRecap.js'

const props = defineProps({ m: { type: Object, required: true } })
const segOf = (d) => props.m.segs[segAt(props.m.segs, d.a + 0.5)]
const bar = (s, v) => `${(v / Math.max(s.me, s.usual)) * 100}%`
</script>

<style scoped>
.rv { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 14px; background: #fff; color: #1a1f26; }
.h { font-weight: 700; font-size: 15px; } .lg { font-size: 13px; line-height: 1.6; color: #4a5059; }
.one { display: flex; gap: 12px; } .fr { width: 76px; flex-shrink: 0; } .tx { display: flex; flex-direction: column; gap: 2px; } .tx b { font-size: 14px; } .tx span { font-size: 13px; line-height: 1.6; color: #4a5059; }
.st { display: grid; grid-template-columns: 1fr 92px; gap: 4px 10px; align-items: center; } .st .n { grid-column: 1 / 3; font-size: 13px; } .st.low .n { color: #b4232a; font-weight: 700; } .bar { height: 12px; border-radius: 6px; background: #edeff3; overflow: hidden; } .bar i { display: block; height: 100%; background: #0284c7; } .bar.u i { background: #9aa3b2; } .st.low .bar:not(.u) i { background: #d64545; } .st em { font-style: normal; font-size: 12px; color: #4a5059; }
</style>
