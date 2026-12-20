<!-- M17-12b 留存曲線（B0-5，2026-12-14）：本條和平時的逐秒留存，可拖時間線；作答和講評共用。標籤用定位的 div（uni-app 的 SVG 不顯示 text）。 -->
<template>
  <div class="rc">
    <div ref="box" class="box" data-op="curve" @pointerdown.prevent="down">
      <div v-for="(s, i) in spans" :key="`s${i}`" class="span" :style="{ left: x(s.a), width: x(s.b - s.a) }"></div>
      <svg viewBox="0 0 300 150" preserveAspectRatio="none">
        <path v-if="usual" :d="pathOf(usual, 300, 150)" fill="none" stroke="#9fb0cc" stroke-width="2" stroke-dasharray="5 4" vector-effect="non-scaling-stroke" />
        <path :d="pathOf(curve, 300, 150)" fill="none" stroke="#38bdf8" stroke-width="3" vector-effect="non-scaling-stroke" />
      </svg>
      <div v-for="v in [75, 50, 25]" :key="v" class="y" :style="{ top: `${100 - v}%` }"><span>{{ v }}%</span></div>
      <div v-for="(m, i) in marks" :key="`m${i}`" class="mk" :style="{ left: x(m.t) }"><b>{{ m.n }}</b></div>
      <div v-if="t !== null" class="head" :style="{ left: x(t) }"></div>
    </div>
    <div class="xs"><span>0 秒</span><span>{{ Math.round(total / 2) }} 秒</span><span>{{ total }} 秒</span></div>
    <div class="lg"><i></i>这条<template v-if="usual"><i class="u"></i>平时</template><template v-if="spans.length"><i class="s"></i>掉点</template></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { clampT, pathOf } from '../utils/simRecap.js'

const props = defineProps({ curve: { type: Array, required: true }, usual: { type: Array, default: null }, t: { type: Number, default: null }, marks: { type: Array, default: () => [] }, spans: { type: Array, default: () => [] } })
const emit = defineEmits(['seek'])
const box = ref(null)
const total = computed(() => props.curve.length - 1)
const x = (t) => `${(t / total.value) * 100}%`
let off = null
function down(ev) {
  if (props.t === null) return
  if (off) off()
  const at = (e) => { const r = box.value.getBoundingClientRect(); emit('seek', clampT(((e.clientX - r.left) / r.width) * total.value, total.value)) }
  at(ev)
  const up = () => { window.removeEventListener('pointermove', at); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null }
  off = up
  window.addEventListener('pointermove', at)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
onBeforeUnmount(() => { if (off) off() })
</script>

<style scoped>
.rc { user-select: none; -webkit-user-select: none; }
.box { position: relative; height: 170px; border-radius: 8px; background: #0e1628; overflow: hidden; touch-action: none; cursor: ew-resize; } svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
.y { position: absolute; left: 0; right: 0; border-top: 1px solid rgba(255,255,255,.12); pointer-events: none; } .y span { position: absolute; right: 4px; top: 1px; font-size: 12px; color: #9fb0cc; }
.head { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: #ffd166; pointer-events: none; } .head::after { content: ''; position: absolute; bottom: 0; left: -8px; width: 18px; height: 18px; border-radius: 50%; background: #ffd166; }
.mk { position: absolute; z-index: 1; top: 0; bottom: 0; width: 0; border-left: 2px dashed #ff7b7b; pointer-events: none; } .mk b { position: absolute; top: 4px; left: -11px; width: 22px; height: 22px; border-radius: 50%; background: #ff7b7b; color: #1a1f26; font-size: 13px; display: flex; align-items: center; justify-content: center; }
.span { position: absolute; top: 0; bottom: 0; background: rgba(255,123,123,.3); }
.xs { display: flex; justify-content: space-between; font-size: 12px; line-height: 1.8; opacity: .8; }
.lg { display: flex; align-items: center; font-size: 12px; } .lg i { width: 18px; height: 3px; margin: 0 6px 0 0; background: #38bdf8; } .lg i.u { margin-left: 14px; background: repeating-linear-gradient(90deg, #9fb0cc 0 5px, transparent 5px 8px); } .lg i.s { margin-left: 14px; height: 12px; background: rgba(255,123,123,.5); }
</style>
