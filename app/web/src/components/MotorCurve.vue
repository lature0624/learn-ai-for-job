<!-- M17-12b 電機角度曲線（C1-4，2026-12-14）：目標虛線＋±1° 帶、一到兩條實際曲線；作答和講評共用。標籤用定位的 div（uni-app 的 SVG 不顯示 text）。 -->
<template>
  <div class="mc">
    <div class="box">
      <svg viewBox="0 0 320 180" preserveAspectRatio="none">
        <rect v-for="(g, i) in targets" :key="`b${i}`" :x="x0(i)" :width="x1(i) - x0(i)" :y="y(g + 1)" :height="y(g - 1) - y(g + 1)" fill="rgba(255,209,102,.35)" />
        <path :d="goal" fill="none" stroke="#ffd166" stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke" />
        <path v-for="(l, i) in lines" :key="`l${i}`" :d="pathOf(l.pts, v0, v1, total, 320, 180)" fill="none" :stroke="l.color" :stroke-width="l.thin ? 1.5 : 2.5" :stroke-dasharray="l.dash ? '4 3' : ''" vector-effect="non-scaling-stroke" />
      </svg>
      <div v-for="v in [0, 30, 60, 90]" :key="v" class="y" :style="{ top: `${y(v) / 1.8}%` }"><span>{{ v }}°</span></div>
      <div v-if="push" class="mk" :style="{ left: `${(push / sec) * 100}%` }"><span>推</span></div>
    </div>
    <div class="xs"><span v-for="n in Math.floor(sec) + 1" :key="n" :style="{ left: `${((n - 1) / sec) * 100}%` }">{{ n - 1 }}{{ n === Math.floor(sec) + 1 ? ' 秒' : '' }}</span><em>秒</em></div>
    <div class="lg"><span v-for="l in lines.filter((z) => z.name)" :key="l.name"><i :style="{ background: l.color }"></i>{{ l.name }}</span><span><i class="g"></i>目标 ±1°</span></div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { pathOf } from '../utils/simMotor.js'

const props = defineProps({ targets: { type: Array, required: true }, hold: { type: Number, required: true }, sec: { type: Number, required: true }, total: { type: Number, required: true }, lines: { type: Array, required: true }, push: { type: Number, default: null } })
const v0 = -35
const v1 = 135
const y = (v) => ((v1 - v) / (v1 - v0)) * 180
const x0 = (i) => ((i * props.hold) / props.sec) * 320
const x1 = (i) => (i === 2 ? 320 : x0(i + 1))
const goal = computed(() => props.targets.map((g, i) => `${i ? 'L' : `M0 ${y(0).toFixed(1)}L`}${x0(i).toFixed(1)} ${y(g).toFixed(1)}L${x1(i).toFixed(1)} ${y(g).toFixed(1)}`).join(''))
</script>

<style scoped>
.box { position: relative; height: 180px; border-radius: 8px; background: #0e1628; overflow: hidden; } svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
.y { position: absolute; left: 0; right: 0; border-top: 1px solid rgba(255,255,255,.12); pointer-events: none; } .y span { position: absolute; left: 2px; top: 1px; padding: 0 3px; border-radius: 3px; background: rgba(14,22,40,.8); font-size: 12px; line-height: 1.3; color: #b9c6de; }
.mk { position: absolute; top: 0; bottom: 0; border-left: 2px dashed #ff7b7b; } .mk span { position: absolute; top: 2px; left: 4px; font-size: 12px; color: #ff9d9d; }
.xs { position: relative; height: 20px; margin-right: 0; font-size: 12px; line-height: 20px; opacity: .8; } .xs span { white-space: nowrap; position: absolute; transform: translateX(-50%); } .xs span:first-child { transform: none; } .xs span:last-of-type { transform: translateX(-100%); } .xs em { display: none; }
.lg { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; } .lg span { display: flex; align-items: center; } .lg i { width: 18px; height: 3px; margin-right: 6px; } .lg i.g { height: 8px; background: rgba(255,209,102,.6); }
</style>
