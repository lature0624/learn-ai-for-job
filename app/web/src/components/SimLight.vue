<!-- M16-4 布光（2026-12-13）：俯視圖上拖三盞燈，調高度、功率、距離、柔硬，取景框實時顯示石膏像的明暗和影子。
     成像＝每盞燈的預渲染照明圖按功率和距離疊加（utils/simLight.js），測光公式與後端判分一致。作答中不顯示是否達標。 -->
<template>
  <div class="light">
    <div class="view">
      <div class="cam">
        <div ref="box" class="cv" />
        <div v-if="state !== 'ok'" class="load" @click="state === 'fail' && load()">{{ state === 'fail' ? '画面没加载出来，点这里重试' : '画面加载中…' }}</div>
        <div class="rec">● {{ data.use }}</div>
      </div>
      <div class="side">
        <div class="lcd">
          <div class="lt">相机光圈</div><div class="num">F{{ data.f }}</div>
        </div>
        <div v-if="data.meter" class="lcd mt">
          <div class="lt">测光表</div>
          <div class="mr"><span>左脸</span><b>{{ m.left }}</b></div><div class="mr"><span>右脸</span><b>{{ m.right }}</b></div><div class="mr"><span>相差</span><b>{{ m.gap ? `${m.gap} 档` : '超出量程' }}</b></div>
        </div>
        <div v-else class="lcd mt"><div class="lt">测光表</div><div class="mr">坏了，靠推算</div></div>
        <div :class="['bt', 'solo', { on: solo }]" @click="solo = !solo; $emit('fx', 'tap')">{{ solo ? '看全部灯' : `只看${data.names[sel]}` }}</div>
      </div>
    </div>

    <div ref="plan" class="plan">
      <svg class="bg" viewBox="0 0 300 250">
        <path d="M150 236 L92 0 H208 Z" fill="rgba(140,194,255,.10)" />
        <circle v-for="r in data.ds" :key="r" cx="150" cy="112" :r="r * PLAN.scale" fill="none" stroke="rgba(255,255,255,.12)" />
        <path v-for="k in KEYS" v-show="L[k].on" :key="k" :d="beam(k)" :fill="COLOR[k]" :fill-opacity="sel === k ? 0.34 : 0.16" />
        <ellipse cx="150" cy="112" rx="21" ry="10" fill="#8d99a5" /><circle cx="150" cy="112" r="11" fill="#e6ddd0" /><path d="M146 121 L150 128 L154 121 Z" fill="#e6ddd0" />
        <path d="M139 230h22v14h-22z M145 224h10v7h-10z" fill="#8cc2ff" />
      </svg>
      <div class="lb up">背后</div><div class="lb dn">相机</div>
      <div v-for="k in KEYS" :key="k" :data-lamp="k" :class="['lamp', { sel: sel === k, off: !L[k].on, fix: !can(k) }]" :style="pos(k)" @pointerdown.prevent="down($event, k)">{{ data.names[k][0] }}</div>
    </div>

    <div class="panel">
      <div class="chips"><div v-for="k in KEYS" :key="k" :class="['chip', { on: sel === k }]" @click="sel = k; $emit('fx', 'tap')"><i :style="{ background: COLOR[k] }" />{{ data.names[k] }}{{ can(k) ? '' : ' 🔒' }}</div></div>
      <div v-if="!can(sel)" class="tip">这盏灯已经架好，这一关不用动。</div>
      <template v-else>
        <div class="line"><span class="n">方位 <b>{{ azText(e.az) }}</b></span><div class="bt" data-op="az-" @click="set('az', turn(e.az, -15))">← 左转</div><div class="bt" data-op="az+" @click="set('az', turn(e.az, 15))">右转 →</div></div>
        <div class="line"><span class="n">距离 <b>{{ e.d }} 米</b></span><div class="bt" data-op="d-" @click="step('d', data.ds, -1)">近一点</div><div class="bt" data-op="d+" @click="step('d', data.ds, 1)">远一点</div></div>
        <div class="line"><span class="n">功率 <b>{{ e.p }}%</b></span><div class="bt" data-op="p-" @click="step('p', data.ps, -1)">− 半档</div><div class="bt" data-op="p+" @click="step('p', data.ps, 1)">＋ 半档</div></div>
        <div class="line"><span class="n">高度</span><div v-for="h in data.els" :key="h" :class="['bt', { on: e.el === h }]" :data-op="`el${h}`" @click="set('el', h)">{{ EL[h] }}</div></div>
        <div class="line"><span class="n">灯光</span><div :class="['bt', { on: e.soft }]" data-op="soft" @click="set('soft', true)">柔光箱</div><div :class="['bt', { on: !e.soft }]" data-op="hard" @click="set('soft', false)">裸灯</div><div class="bt" data-op="on" @click="set('on', !e.on)">{{ e.on ? '关灯' : '开灯' }}</div></div>
      </template>
    </div>

    <div class="spec"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="spec"><div class="dh">布光常识</div><div v-for="(s, i) in data.tips" :key="i" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { PLAN, TILE, azText, compose, fromXY, gainOf, lampX, lampXY, meter, seenAt, tileOf, toLinear, turn } from '../utils/simLight.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const KEYS = ['key', 'fill', 'back']
const COLOR = { key: '#ffd166', fill: '#7cc4ff', back: '#ff8fab' }
const EL = { 0: '平齐', 40: '斜上方', 75: '头顶' }
const box = ref(null)
let cv = null // 原生畫布：模板裡寫 canvas 會被 uni-app 換成自己的組件，拿不到 2d 上下文
const plan = ref(null)
const sel = ref('key')
const solo = ref(false)
const state = ref('load')
const L = computed(() => props.ans.lights)
const e = computed(() => L.value[sel.value])
const m = computed(() => meter(L.value))
const can = (k) => props.data.edit.includes(k)
let imgs = null
let base = null
let raf = 0
let drag = null
let dead = false
const cache = new Map()

function pos(k) { const p = lampXY(L.value[k]); return { left: `${(p.x / PLAN.w) * 100}%`, top: `${(p.y / PLAN.h) * 100}%`, background: COLOR[k] } }
/** 光束：從燈到人物的扇形，柔光較寬。 */
function beam(k) {
  const p = lampXY(L.value[k])
  const [dx, dy] = [PLAN.x - p.x, PLAN.y - p.y]
  const n = Math.hypot(dx, dy) || 1
  const w = L.value[k].soft ? 20 : 11
  return `M${p.x} ${p.y} L${PLAN.x - (dy / n) * w} ${PLAN.y + (dx / n) * w} L${PLAN.x + (dy / n) * w} ${PLAN.y - (dx / n) * w} Z`
}

function set(k, v) { if (!props.locked && can(sel.value) && e.value[k] !== v) { e.value[k] = v; emit('fx', 'tap') } }
function step(k, list, d) { const i = list.indexOf(e.value[k]) + d; if (i >= 0 && i < list.length) set(k, list[i]) }
function down(ev, k) {
  sel.value = k
  if (props.locked || !can(k)) return
  drag = k
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function move(ev) {
  if (!drag || !plan.value) return
  const b = plan.value.getBoundingClientRect()
  const r = fromXY(((ev.clientX - b.left) / b.width) * PLAN.w, ((ev.clientY - b.top) / b.height) * PLAN.h, props.data.ds)
  const x = L.value[drag]
  if (r.az !== x.az || r.d !== x.d) { x.az = r.az; x.d = r.d; emit('fx', 'snap') }
}
function up() {
  drag = null
  window.removeEventListener('pointermove', move)
  window.removeEventListener('pointerup', up)
  window.removeEventListener('pointercancel', up)
}

function grab(img, col, row) {
  const c = document.createElement('canvas')
  c.width = TILE.w
  c.height = TILE.h
  const g = c.getContext('2d', { willReadFrequently: true })
  g.drawImage(img, col * TILE.w, row * TILE.h, TILE.w, TILE.h, 0, 0, TILE.w, TILE.h)
  return toLinear(g.getImageData(0, 0, TILE.w, TILE.h).data)
}
function tile(t) {
  const k = `${t.file}${t.col}-${t.row}`
  if (!cache.has(k)) {
    if (cache.size > 24) cache.delete(cache.keys().next().value) // 每格約 280KB，只留最近 24 格
    cache.set(k, grab(imgs[t.file], t.col, t.row))
  }
  return cache.get(k)
}
function draw() {
  raf = 0
  if (!imgs || !cv) return
  const list = KEYS.filter((k) => L.value[k].on && (!solo.value || k === sel.value)).map((k) => L.value[k])
  const g = cv.getContext('2d')
  const out = g.createImageData(TILE.w, TILE.h)
  compose(out.data, base, list.map((x) => { const t = tileOf(x); return { px: tile(t), gain: gainOf(x, props.data.f), flip: t.flip } }),
    list.filter(seenAt).map((x) => ({ kind: seenAt(x), x: lampX(x) })))
  g.putImageData(out, 0, 0)
}
const redraw = () => { if (!raf) raf = requestAnimationFrame(draw) }

async function load() {
  state.value = 'load'
  const one = (n) => new Promise((ok, no) => { const i = new Image(); i.crossOrigin = 'anonymous';  i.onload = () => ok(i); i.onerror = no; i.src = `static/sim/light_${n}.jpg` })
  try {
    const [b, soft, hard] = await Promise.all(['base', 'soft', 'hard'].map(one))
    if (dead) return
    base = grab(b, 0, 0)
    imgs = { soft, hard }
    state.value = 'ok'
    redraw()
  } catch { state.value = 'fail' }
}
watch([() => props.ans.lights, solo, sel], redraw, { deep: true })
onMounted(() => {
  cv = document.createElement('canvas')
  cv.width = TILE.w
  cv.height = TILE.h
  cv.style.cssText = 'display:block;width:100%;height:100%;object-fit:cover'
  box.value.appendChild(cv)
  load()
})
onBeforeUnmount(() => { dead = true; up(); if (raf) cancelAnimationFrame(raf) })
</script>

<style scoped>
.light { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.view { position: sticky; top: var(--window-top, 0px); z-index: 5; display: flex; gap: 10px; padding: 8px; border-radius: 14px; background: #0d1424; box-shadow: 0 10px 24px rgba(0,0,0,.45); }
.cam { position: relative; flex: 0 0 57%; aspect-ratio: 4 / 5; border-radius: 8px; overflow: hidden; background: #05080f; max-height: 340px; }
.cv { width: 100%; height: 100%; }
.load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 13px; color: #cfd8ea; text-align: center; padding: 10px; }
.rec { position: absolute; left: 8px; top: 6px; font-size: 11px; color: #ff8a8a; text-shadow: 0 1px 3px #000; }
.side { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.lcd { padding: 8px 10px; border-radius: 8px; background: #b9c8a8; color: #1c2614; font-size: 13px; } .lt { font-size: 11px; color: #3c4a30; } .num { font-size: 22px; font-weight: 800; }
.mr { display: flex; justify-content: space-between; line-height: 1.75; white-space: nowrap; } .bt.solo { flex: 0 0 42px; margin-top: auto; }
.plan { position: relative; width: 100%; max-width: 420px; margin: 0 auto; aspect-ratio: 300 / 250; border-radius: 14px; background: #141d33; overflow: hidden; user-select: none; }
.bg { position: absolute; inset: 0; width: 100%; height: 100%; }
.lb { position: absolute; font-size: 11px; color: #a9b4c8; pointer-events: none; } .lb.up { left: 10px; top: 8px; } .lb.dn { left: 10px; bottom: 8px; }
.lamp { position: absolute; width: 32px; height: 32px; margin: -16px 0 0 -16px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 800; color: #1a1f26; cursor: grab; touch-action: none; box-shadow: 0 2px 8px rgba(0,0,0,.5); }
.lamp::after { content: ''; position: absolute; inset: -6px; border-radius: 50%; }
.lamp.sel { z-index: 2; outline: 3px solid #fff; } .lamp.off { opacity: .45; } .lamp.fix { cursor: default; }
.panel, .spec { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 10px; }
.spec { gap: 4px; } .dh { font-weight: 700; } .li { line-height: 1.7; color: #cfd8ea; } .tip { color: #cfd8ea; line-height: 1.6; }
.chips, .line { display: flex; align-items: center; gap: 8px; } .line .n { width: 92px; flex-shrink: 0; } .n b { font-size: 13px; color: #ffd166; }
.chip { flex: 1; min-height: 42px; display: flex; align-items: center; justify-content: center; gap: 6px; border-radius: 10px; border: 1px solid rgba(255,255,255,.28); cursor: pointer; white-space: nowrap; } .chip i { width: 10px; height: 10px; border-radius: 50%; }
.chip.on { background: #fff; border-color: #fff; color: #1a1f26; font-weight: 700; }
.bt { flex: 1; min-height: 42px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.14); font-size: 13px; cursor: pointer; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
@media (max-width: 350px) { .line .n { width: 76px; } .n b { font-size: 12px; } .line, .chips { gap: 6px; } .bt, .chip { font-size: 12px; } }
</style>
