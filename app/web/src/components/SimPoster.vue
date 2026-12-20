<!-- M16 海報排版（2026-12-13）：拖動文字、調字號、換顏色、逐格微調；靠近其他元素時吸附並顯示輔助線。
     外框公式與後端判分一致（utils/sim.js elBox）。作答中不顯示是否達標。 -->
<template>
  <div class="poster">
    <div ref="stage" class="stage" :style="{ background: data.bg }" @click.self="sel = ''">
      <img v-if="ART_READY" class="prod" :src="`static/sim/${data.product.img}.jpg`" alt="产品图" :style="boxStyle({ x: pb[0], y: pb[1], w: pb[2], h: pb[3] })" draggable="false" />
      <div v-else class="prod ph" :style="{ ...boxStyle({ x: pb[0], y: pb[1], w: pb[2], h: pb[3] }), fontSize: pb[2] * width / 180 + 'px' }">{{ PROD_EMOJI[data.product.img] }}</div>
      <div v-if="sel" class="safe" />
      <div v-for="k in KEYS" :key="k" :data-el="k" :class="['el', k, { sel: sel === k }]" :style="elStyle(k)" @pointerdown.prevent="down($event, k)">{{ data.text[k] }}</div>
      <div v-if="guide !== null" class="guide" :style="{ left: guide + '%' }" />
    </div>

    <div class="panel">
      <div class="chips"><div v-for="k in KEYS" :key="k" :class="['chip', { on: sel === k }]" @click="sel = k">{{ data.names[k] }}</div></div>
      <template v-if="sel">
        <div class="line"><span>字号 {{ e.size }}</span>
          <div class="bt" @click="size(-0.5)">A−</div><div class="bt" @click="size(0.5)">A＋</div></div>
        <div class="line"><span>微调</span>
          <div class="bt" @click="nudge(-0.5, 0)">←</div><div class="bt" @click="nudge(0.5, 0)">→</div><div class="bt" @click="nudge(0, -0.5)">↑</div><div class="bt" @click="nudge(0, 0.5)">↓</div></div>
        <div class="line"><span>{{ sel === 'cta' ? '按钮底色' : '文字颜色' }}</span>
          <div v-for="c in data.colors" :key="c" :class="['sw', { on: e.color === c }]" :style="{ background: c }" @click="color(c)" /></div>
      </template>
      <div v-else class="tip">点海报上的文字选中它，按住可以直接拖动。</div>
    </div>

    <div class="spec"><div class="dh">客户规范</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ART_READY, PROD_EMOJI, elBox, snapX } from '../utils/sim.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const KEYS = ['title', 'sub', 'price', 'cta']
const stage = ref(null)
const width = ref(340)
const sel = ref('')
const guide = ref(null)
const pb = computed(() => props.data.product.box)
const e = computed(() => props.ans.els[sel.value])
const r1 = (v) => Math.round(v * 100) / 100
let drag = null
let ro = null

const boxStyle = (b) => ({ left: `${b.x}%`, top: `${(b.y / props.data.h) * 100}%`, width: `${b.w}%`, height: `${(b.h / props.data.h) * 100}%` })
function elStyle(k) {
  const x = props.ans.els[k]
  return { ...boxStyle(elBox(k, props.data.text[k], x)), fontSize: `${(x.size * width.value) / 100}px`,
    ...(k === 'cta' ? { background: x.color, color: '#fff', borderRadius: `${(x.size * width.value) / 250}px` } : { color: x.color }) }
}

function down(ev, k) {
  sel.value = k
  if (props.locked) return
  const x = props.ans.els[k]
  drag = { k, px: ev.clientX, py: ev.clientY, x: x.x, y: x.y }
  emit('fx', 'tap')
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function move(ev) {
  if (!drag) return
  const u = 100 / width.value
  const x = props.ans.els[drag.k]
  const box = elBox(drag.k, props.data.text[drag.k], x)
  const others = KEYS.filter((k) => k !== drag.k).map((k) => elBox(k, props.data.text[k], props.ans.els[k]))
  const s = snapX(drag.x + (ev.clientX - drag.px) * u, box.w, others)
  if (s.guide !== null && guide.value !== s.guide) emit('fx', 'snap')
  guide.value = s.guide
  x.x = Math.min(98, Math.max(-box.w + 2, s.x))
  x.y = r1(Math.min(props.data.h - 2, Math.max(-box.h + 2, drag.y + (ev.clientY - drag.py) * u)))
}
function up() {
  drag = null
  guide.value = null
  window.removeEventListener('pointermove', move)
  window.removeEventListener('pointerup', up)
  window.removeEventListener('pointercancel', up)
}
function size(d) {
  if (props.locked) return
  e.value.size = Math.min(props.data.size_max, Math.max(props.data.size_min, e.value.size + d))
  emit('fx', 'tap')
}
function nudge(dx, dy) { if (!props.locked) { e.value.x = r1(e.value.x + dx); e.value.y = r1(e.value.y + dy); emit('fx', 'tap') } }
function color(c) { if (!props.locked) { e.value.color = c; emit('fx', 'tap') } }

onMounted(() => {
  const m = () => { if (stage.value) width.value = stage.value.clientWidth || 340 }
  m()
  if (typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(m); ro.observe(stage.value) }
})
onBeforeUnmount(() => { up(); if (ro) ro.disconnect() })
</script>

<style scoped>
.poster { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.stage { position: relative; width: 100%; max-width: 420px; margin: 0 auto; aspect-ratio: 100 / 140; border-radius: 6px; overflow: hidden; box-shadow: 0 16px 40px rgba(0,0,0,.55); user-select: none; }
.prod { position: absolute; object-fit: cover; border-radius: 4px; background: #eceff1; pointer-events: none; }
.prod.ph { display: flex; align-items: center; justify-content: center; }
.el { position: absolute; line-height: 1.25; white-space: nowrap; font-weight: 600; cursor: grab; touch-action: none; display: flex; align-items: center; box-sizing: border-box; font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; }
.el.title { font-weight: 800; } .el.sub { font-weight: 500; } .el.cta { justify-content: center; }
.el::after { content: ''; position: absolute; inset: -8px; }
.el.sel { outline: 2px solid #38bdf8; outline-offset: 2px; z-index: 3; }
.guide { position: absolute; top: 0; bottom: 0; width: 0; border-left: 1px dashed #ff4fa3; z-index: 4; pointer-events: none; }
.safe { position: absolute; inset: 4.2857% 6%; border: 1px dashed rgba(56,189,248,.55); pointer-events: none; }
.panel, .spec { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 10px; }
.spec { gap: 4px; } .dh { font-weight: 700; } .li { line-height: 1.7; color: #cfd8ea; }
.chips, .line { display: flex; align-items: center; gap: 8px; } .line span { width: 64px; }
.chip { flex: 1; min-height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 10px; border: 1px solid rgba(255,255,255,.28); cursor: pointer; }
.chip.on { background: #38bdf8; border-color: #38bdf8; color: #06283d; font-weight: 700; }
.bt { flex: 1; min-height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.14); font-size: 15px; cursor: pointer; }
.sw { width: 34px; height: 34px; border-radius: 50%; border: 2px solid rgba(255,255,255,.4); box-sizing: border-box; cursor: pointer; } .sw.on { box-shadow: 0 0 0 3px #38bdf8; }
.tip { color: #cfd8ea; }
</style>
