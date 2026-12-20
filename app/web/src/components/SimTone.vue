<!-- M17-12b 調色與裁切（A0-4，2026-12-14）：① 校正：轉正照片，對照樣片調冷暖、明暗、對比、飽和（進階關點圖可看紅綠藍讀數）；
     ② 封面、③ 橫幅：拖動和縮放照片來裁切，橫幅要給標題留位並選標題顏色。三步可來回切換，作答中不提示對錯。 -->
<template>
  <div class="tone">
    <div class="tabs"><div v-for="(n, i) in tabs" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <div class="view">
      <div ref="stage" :class="['stage', { crop: step > 0 }]" :style="{ width: step ? '100%' : 'min(100%, 35vh)', aspectRatio: step ? (step === 1 ? '1 / 1' : '4 / 3') : '3 / 2' }" @pointerdown.prevent="down">
        <div ref="cv" class="cv"></div>
        <template v-if="step === 0"><div v-for="y in (data.grid ? [25, 50, 75] : [])" :key="y" class="hl" :style="{ top: y + '%' }"></div><div v-if="spot[0]" class="dot" :style="at(spot[0])"></div></template>
        <div v-else class="fr" :style="box">
          <template v-if="data.grid"><i v-for="k in ['v1', 'v2', 'h1', 'h2']" :key="k" :class="k"></i></template>
          <div v-if="step === 2" class="zone" :style="zone"><b :style="{ color: ans.ink < 0 ? '#8C949C' : data.inks[ans.ink] }">{{ ans.ink < 0 ? '标题放这里' : '新品上市' }}</b></div>
        </div>
        <div v-if="state !== 'ok'" class="load" @pointerdown.stop @click="state === 'fail' && load()">{{ state === 'fail' ? '图片没加载出来，点这里重试' : '图片加载中…' }}</div>
      </div>
      <template v-if="step === 0 && color">
        <div class="cap"><span>上：你的照片<b v-if="data.pick">{{ rgb(0) }}</b></span><span>下：样片<b v-if="data.pick">{{ rgb(1) }}</b></span></div>
        <div ref="sample" class="stage" style="width: min(100%, 35vh); aspect-ratio: 3 / 2" data-op="sample" @pointerdown.prevent="look($event, 1)"><div ref="cv2" class="cv"></div><div v-if="spot[1]" class="dot" :style="at(spot[1])"></div></div>
      </template>
    </div>

    <template v-if="step === 0">
      <div v-if="data.pick" class="li">点一下照片或样片，看那个位置的红、绿、蓝数值。白色的地方最容易看出偏色。</div>
      <div class="panel">
        <div class="line"><span class="n">角度 <b>{{ sign(ans.rot) }}°</b></span><div class="bt" data-op="rot-" @click="turn(-0.5)">↺ 逆时针</div><div class="bt" data-op="rot+" @click="turn(0.5)">↻ 顺时针</div></div>
        <template v-if="color"><div v-for="c in COLORS" :key="c[0]" class="line"><span class="n">{{ c[1] }} <b>{{ sign(ans[c[0]]) }}</b></span><div class="bt" :data-op="`${c[0]}-`" @click="bump(c[0], -1)">{{ c[2] }}</div><div class="bt" :data-op="`${c[0]}+`" @click="bump(c[0], 1)">{{ c[3] }}</div></div></template>
      </div>
    </template>
    <template v-else>
      <div class="li">拖动照片移动位置，框里的部分就是成品。</div>
      <div class="panel">
        <div class="line"><span class="n">缩放</span><div class="bt" data-op="zoom-" @click="zoom(-1)">缩小</div><div class="bt" data-op="zoom+" @click="zoom(1)">放大</div></div>
        <div class="line"><span class="n">微调</span><div v-for="v in NUDGE" :key="v[2]" class="bt" :data-op="`n${v[2]}`" @click="nudge(v)">{{ v[2] }}</div></div>
        <div v-if="step === 2" class="line"><span class="n">标题颜色</span><div v-for="(c, i) in data.inks" :key="c" :class="['co', { on: ans.ink === i }]" :data-op="`ink-${i}`" :style="{ background: c }" @click="set('ink', i)"></div></div>
      </div>
    </template>

    <div class="panel"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { loadImg } from '../utils/simMatte.js'
import { COLORS, frameIn, mkCanvas, paint, pan, pickAt, toned, zoomBy } from '../utils/simTone.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const NUDGE = [[-4, 0, '←'], [4, 0, '→'], [0, -4, '↑'], [0, 4, '↓']]
const step = ref(0)
const stage = ref(null)
const sample = ref(null)
const cv = ref(null)
const cv2 = ref(null)
const state = ref('load')
const size = ref([300, 300])
const spot = ref([null, null]) // 取色點（0～1）：照片、樣片
const val = ref([null, null])
const color = computed(() => props.data.edit.includes('color'))
const tabs = computed(() => (color.value ? ['① 校正', '② 封面', '③ 横幅'] : ['① 拉直', '② 封面']))
const which = computed(() => (step.value === 2 ? 'banner' : 'cover'))
const fr = computed(() => frameIn(size.value[0], size.value[1], props.data[which.value].ar, 0.05))
const box = computed(() => ({ left: `${fr.value.x}px`, top: `${fr.value.y}px`, width: `${fr.value.w}px`, height: `${fr.value.h}px` }))
const zone = computed(() => { const [a, b, c, d] = props.data.banner.zone; return { left: `${a * 100}%`, top: `${b * 100}%`, width: `${(c - a) * 100}%`, height: `${(d - b) * 100}%` } })
const sign = (v) => (v > 0 ? `+${v}` : `${v}`)
const at = (p) => ({ left: `${p[0] * 100}%`, top: `${p[1] * 100}%` })
const rgb = (i) => (val.value[i] ? `红 ${val.value[i][0]} 绿 ${val.value[i][1]} 蓝 ${val.value[i][2]}` : '点图取色')
let el = null // 原生畫布：模板裡寫 canvas 會被 uni-app 換成自己的組件
let el2 = null
let img = null
let made = { key: '', cv: null }
let raf = 0
let off = null
let ro = null
let tries = 0
let dead = false

function go(i) { step.value = i; emit('fx', 'tap'); nextTick(fit) }
function set(k, v) { if (props.locked) return; props.ans[k] = v; emit('fx', 'snap') }
function bump(k, d) { const v = props.ans[k] + d, [a, b] = props.data.range; if (v >= a && v <= b) set(k, v) }
function turn(d) { const v = props.ans.rot + d, [a, b] = props.data.rots; if (v >= a && v <= b) set('rot', v) }
function zoom(d) { if (props.locked) return; zoomBy(props.ans[which.value], d, props.data.wr); emit('fx', 'tap') }
/** 微調：照片往箭頭方向移動。 */
function nudge(v) { if (props.locked) return; const c = props.ans[which.value]; pan(c, { ...c }, v[0], v[1], fr.value.w); emit('fx', 'tap') }
function down(ev) {
  if (state.value !== 'ok') return
  if (step.value === 0) { look(ev, 0); return }
  if (props.locked) return
  const c = props.ans[which.value], from = { ...c }
  if (off) off()
  const move = (m) => pan(c, from, m.clientX - ev.clientX, m.clientY - ev.clientY, fr.value.w)
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null; emit('fx', 'snap') }
  off = up
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
/** 點圖取色（只有進階關有）。 */
function look(ev, i) {
  if (!props.data.pick || state.value !== 'ok') return
  const r = (i ? sample : stage).value.getBoundingClientRect()
  spot.value[i] = [(ev.clientX - r.left) / r.width, (ev.clientY - r.top) / r.height]
  read()
  emit('fx', 'tap')
}
function read() { [el, el2].forEach((c, i) => { const p = spot.value[i]; if (c && p && step.value === 0) val.value[i] = pickAt(c, p[0] * c.width, p[1] * c.height) }) }

async function load() {
  state.value = 'load'
  try {
    const got = await Promise.all([loadImg(props.data.src, tries), color.value ? loadImg(props.data.ref, tries) : null])
    if (dead) return
    img = got[0]
    el = mkCanvas(10, 10)
    el.style.cssText = 'display:block;width:100%;height:100%'
    cv.value.appendChild(el)
    if (got[1]) { el2 = toned(got[1], {}, 720); el2.style.cssText = el.style.cssText }
    state.value = 'ok'
    fit()
  } catch { tries += 1; state.value = 'fail' }
}
/** 步驟或版面變化後重量尺寸；樣片的容器只在第一步存在，回來時重新掛上。 */
function fit() {
  if (!stage.value) return
  size.value = [stage.value.clientWidth || 300, stage.value.clientHeight || 300]
  if (el2 && cv2.value && el2.parentNode !== cv2.value) cv2.value.appendChild(el2)
  redraw()
}
function draw() {
  raf = 0
  if (!el || !img) return
  const a = props.ans, full = step.value > 0, w = full ? img.width : 720, key = [w, a.temp, a.expo, a.con, a.sat].join()
  if (made.key !== key) made = { key, cv: toned(img, a, w) }
  const k = full ? Math.min(2, window.devicePixelRatio || 1) : 720 / size.value[0]
  const W = Math.round(size.value[0] * k), H = Math.round(size.value[1] * k)
  if (el.width !== W || el.height !== H) { el.width = W; el.height = H }
  const f = full ? Object.fromEntries(Object.entries(fr.value).map(([n, v]) => [n, v * k])) : { x: 0, y: 0, w: W, h: H }
  paint(el.getContext('2d', { willReadFrequently: true }), made.cv, full ? a[which.value] : { x: 0, y: 0, w: 1 }, a.rot, f, props.data.ph)
  read()
}
const redraw = () => { if (!raf) raf = requestAnimationFrame(draw) }
watch(() => props.ans, redraw, { deep: true })
onMounted(() => { load(); window.addEventListener('resize', fit); if (typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(fit); ro.observe(stage.value) } })
onBeforeUnmount(() => { dead = true; if (off) off(); if (ro) ro.disconnect(); if (raf) cancelAnimationFrame(raf); window.removeEventListener('resize', fit) })
</script>

<style scoped>
.tone { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .line { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.view { position: sticky; top: var(--window-top, 0px); z-index: 5; display: flex; flex-direction: column; align-items: center; gap: 4px; padding-bottom: 4px; background: #0b1224; border-radius: 10px; }
.stage { position: relative; overflow: hidden; border-radius: 8px; background: #05070d; user-select: none; -webkit-user-select: none; } .stage.crop { max-width: 52vh; touch-action: none; cursor: grab; } .cv { position: absolute; inset: 0; }
.hl { position: absolute; left: 0; right: 0; height: 1px; background: rgba(255,255,255,.55); pointer-events: none; }
.dot { position: absolute; width: 14px; height: 14px; margin: -7px 0 0 -7px; box-sizing: border-box; border-radius: 50%; border: 2px solid #fff; box-shadow: 0 0 0 1.5px #1a1f26; pointer-events: none; }
.cap { width: min(100%, 35vh); display: flex; justify-content: space-between; gap: 8px; font-size: 12px; line-height: 18px; } .cap span { display: flex; flex-direction: column; } .cap b { color: #ffd166; font-weight: 600; white-space: nowrap; }
.fr { position: absolute; box-sizing: border-box; outline: 2px solid #fff; box-shadow: 0 0 0 999px rgba(5,7,13,.66); pointer-events: none; } .fr i { position: absolute; background: rgba(255,255,255,.5); } .v1, .v2 { top: 0; bottom: 0; width: 1px; } .h1, .h2 { left: 0; right: 0; height: 1px; } .v1 { left: 33.33%; } .v2 { left: 66.67%; } .h1 { top: 33.33%; } .h2 { top: 66.67%; }
.zone { position: absolute; box-sizing: border-box; border: 1.5px dashed #ffd166; display: flex; align-items: center; justify-content: center; } .zone b { font-size: 20px; white-space: nowrap; }
.load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 14px; color: #cfd8ea; background: #17203a; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; font-size: 13px; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 13px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; }
.line .n { width: 84px; flex-shrink: 0; font-size: 13px; } .n b { color: #ffd166; }
.co { flex: 1; height: 44px; border-radius: 10px; box-sizing: border-box; border: 2px solid rgba(255,255,255,.35); cursor: pointer; } .co.on { border-color: #fff; box-shadow: 0 0 0 3px #ffd166; }
@media (max-width: 350px) { .line .n { width: 74px; font-size: 12px; } .bt { font-size: 12px; } .line { gap: 6px; } .zone b { font-size: 17px; } }
</style>
