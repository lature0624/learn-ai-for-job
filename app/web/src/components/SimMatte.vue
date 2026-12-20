<!-- M17-12b 摳圖合成（A0-1，2026-12-14）：第一步選照片、用鋼筆點描邊（按住可拖，放大鏡跟著看）；第二步在場景裡擺放，調大小、翻轉、色調、影子。
     兩步可以來回切換，成品實時更新。作答中不提示對錯；場景照地址是加密編號。 -->
<template>
  <div class="matte">
    <div class="tabs">
      <div :class="['tab', { on: step === 0 }]" data-op="step-0" @click="go(0)">① 抠图</div>
      <div :class="['tab', { on: step === 1 }]" data-op="step-1" @click="go(1)">② 合成</div>
    </div>

    <template v-if="step === 0">
      <div v-if="can('photo')" class="panel">
        <div class="dh">选一张和场景角度一致的照片</div>
        <div class="pick">
          <div class="sc"><img class="im" :src="data.scene" alt="场景照" draggable="false" /><span>场景</span></div>
          <div v-for="(p, i) in data.photos" :key="p.src" :class="['ph', { on: ans.photo === i }]" :data-op="`photo-${i}`" @click="pickPhoto(i)"><img class="im" :src="p.src" :alt="`照片 ${ABC[i]}`" draggable="false" /><span>{{ ABC[i] }}{{ ans.cuts[i].outer.length ? ' · 已描' : '' }}</span></div>
        </div>
      </div>
      <div v-if="data.hole" class="row"><div v-for="k in ['outer', 'hole']" :key="k" :class="['bt', { on: which === k }]" :data-op="k" @click="swap(k)">{{ k === 'outer' ? '外轮廓' : '把手中间' }}（{{ cut[k].length }} 点）</div></div>
      <div class="wrap">
        <div ref="box" class="stage" @pointerdown.prevent="down">
          <img v-if="!fail" class="pic" :src="photoSrc" alt="产品照" draggable="false" @error="fail = true" />
          <div v-else class="load" @pointerdown.stop @click="retry">照片没加载出来，点这里重试</div>
          <svg class="ov" viewBox="0 0 1000 1000">
            <path v-for="k in ['outer', 'hole']" :key="k" :d="pathD(lines[k], 1000, cut[k].length > 2)" :fill="cut[k].length > 2 ? (k === 'outer' ? 'rgba(45,140,255,.16)' : 'rgba(255,90,90,.22)') : 'none'" :stroke="k === 'outer' ? '#1477ff' : '#e0313f'" :stroke-width="which === k ? 4 : 2.5" />
          </svg>
          <div v-for="(p, i) in pts" :key="i" :class="['dot', { on: i === sel, sm: p[2] }]" :style="{ left: p[0] * 100 + '%', top: p[1] * 100 + '%' }"></div>
          <div v-if="drag && pts[sel]" class="lens" :style="{ ...loupe(pts[sel]), backgroundImage: `url(${photoSrc})` }"><i class="h"></i><i class="v"></i></div>
        </div>
      </div>
      <div class="row"><div :class="['bt', { on: smooth }]" data-op="smooth" @click="kind(1)">● 圆滑点</div><div :class="['bt', { on: !smooth }]" data-op="corner" @click="kind(0)">■ 尖角点</div><div :class="['bt', { off: sel < 0 }]" data-op="del" @click="del">删除选中点</div></div>
      <div class="row"><div v-for="(v, k) in NUDGE" :key="k" :class="['bt', { off: sel < 0 }]" :data-op="`n-${k}`" @click="nudge(v)">{{ v[2] }}</div><div class="bt" data-op="clear" @click="clear">清空</div></div>
      <div class="li tipx">沿边缘依次点一圈，按住点可以拖动，点在线上会插入新点。每圈最多 {{ data.pts_max }} 点。</div>
    </template>

    <template v-else>
      <div class="view">
        <div ref="scn" class="cam" :style="{ aspectRatio: `${data.w} / ${data.h}` }" @pointerdown.prevent="grab">
          <div ref="cv" class="cv"></div>
          <div v-if="state !== 'ok'" class="load" @pointerdown.stop @click="state === 'fail' && load()">{{ state === 'fail' ? '图片没加载出来，点这里重试' : '图片加载中…' }}</div>
          <div v-if="can('shadow') && done" class="tip" :style="{ left: tip.x * 100 + '%', top: tip.y * 100 + '%' }"></div>
        </div>
      </div>
      <div v-if="!done" class="warn" data-op="back" @click="go(0)">还没抠图，现在带着灰色背景。点这里回去描边。</div>
      <div class="li tipx">拖动产品摆位置{{ can('shadow') ? '；拖动黄点调影子的方向和长短' : '' }}。</div>
      <div class="panel">
        <div class="line"><span class="n">大小</span><div class="bt" data-op="size-" @click="scale(1 / 1.04)">缩小</div><div class="bt" data-op="size+" @click="scale(1.04)">放大</div></div>
        <div v-if="can('flip')" class="line"><span class="n">方向</span><div :class="['bt', { on: !ans.flip }]" data-op="flip-0" @click="set('flip', false)">原图</div><div :class="['bt', { on: ans.flip }]" data-op="flip-1" @click="set('flip', true)">左右翻转</div></div>
        <template v-if="can('color')">
          <div class="line"><span class="n">冷暖 <b>{{ sign(ans.temp) }}</b></span><div class="bt" data-op="temp-" @click="bump('temp', -1, data.temps)">偏冷</div><div class="bt" data-op="temp+" @click="bump('temp', 1, data.temps)">偏暖</div></div>
          <div class="line"><span class="n">明暗 <b>{{ sign(ans.bright) }}</b></span><div class="bt" data-op="bright-" @click="bump('bright', -1, data.brights)">压暗</div><div class="bt" data-op="bright+" @click="bump('bright', 1, data.brights)">提亮</div></div>
        </template>
        <template v-if="can('shadow')">
          <div class="line"><span class="n">影子边缘</span><div :class="['bt', { on: !ans.soft }]" data-op="soft-0" @click="set('soft', false)">清楚</div><div :class="['bt', { on: ans.soft }]" data-op="soft-1" @click="set('soft', true)">柔和</div></div>
          <div class="line"><span class="n">影子浓淡 <b>{{ data.darks[ans.dark] }}%</b></span><div class="bt" data-op="dark-" @click="bump('dark', -1, [0, data.darks.length - 1])">变浅</div><div class="bt" data-op="dark+" @click="bump('dark', 1, [0, data.darks.length - 1])">变深</div></div>
        </template>
      </div>
    </template>

    <div class="panel"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">资料和提示</div><div v-for="s in [...data.facts, ...data.tips]" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { compose, curve, cutout, insertAt, loadImg, loupe, movePoint, nearPoint, pathD, tipAt, tipFrom, toPhoto } from '../utils/simMatte.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const ABC = 'ABC'
const NUDGE = { l: [-0.002, 0, '←'], r: [0.002, 0, '→'], u: [0, -0.002, '↑'], d: [0, 0.002, '↓'] }
const step = ref(0)
const which = ref('outer')
const sel = ref(-1)
const smooth = ref(1)
const drag = ref(false)
const fail = ref(false)
const tries = ref(0)
const state = ref('load')
const box = ref(null)
const scn = ref(null)
const cv = ref(null)
const can = (g) => props.data.edit.includes(g)
const cut = computed(() => props.ans.cuts[props.ans.photo])
const pts = computed(() => cut.value[which.value])
const lines = computed(() => ({ outer: curve(cut.value.outer), hole: curve(cut.value.hole) }))
const done = computed(() => cut.value.outer.length > 2)
const photoSrc = computed(() => props.data.photos[props.ans.photo].src + (tries.value ? `?r=${tries.value}` : ''))
const tip = computed(() => tipAt(props.data, props.ans))
const sign = (v) => (v > 0 ? `+${v}` : `${v}`)
let el = null // 原生畫布：模板裡寫 canvas 會被 uni-app 換成自己的組件
let raf = 0
let made = { key: '', cv: null }
let dead = false
let off = null // 正在進行的拖動的解除函數

function go(i) { step.value = i; sel.value = -1; emit('fx', 'tap'); if (i) nextTick(load) }
function pickPhoto(i) { if (props.locked || props.ans.photo === i) return; props.ans.photo = i; sel.value = -1; which.value = 'outer'; fail.value = false; emit('fx', 'snap') }
function swap(k) { which.value = k; sel.value = -1; emit('fx', 'tap') }
function retry() { tries.value += 1; fail.value = false }

/** 綁定一次拖動：move 收到指針事件，鬆手自動解除。 */
function track(move, end) {
  if (off) off()
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null; if (end) end() }
  off = up
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
/** 按下：選中附近的點，或在線上插入／接在最後新增；接著可以拖動微調（相對移動，手指不擋住點）。 */
function down(ev) {
  if (props.locked || fail.value) return
  const r = box.value.getBoundingClientRect(), p = toPhoto(ev.clientX, ev.clientY, r)
  let i = nearPoint(pts.value, p, 10 / r.width)
  if (i < 0) {
    if (pts.value.length >= props.data.pts_max) { uni.showToast({ title: `每圈最多 ${props.data.pts_max} 点`, icon: 'none' }); return }
    i = insertAt(pts.value, p, 8 / r.width)
    pts.value.splice(i, 0, [...p, smooth.value])
  } else smooth.value = pts.value[i][2]
  sel.value = i
  drag.value = true
  emit('fx', 'tap')
  let [x, y] = [ev.clientX, ev.clientY]
  track((e) => { if (pts.value[sel.value]) movePoint(pts.value[sel.value], (e.clientX - x) / r.width, (e.clientY - y) / r.height); x = e.clientX; y = e.clientY }, () => { drag.value = false })
}
function kind(v) { smooth.value = v; if (!props.locked && sel.value >= 0) pts.value[sel.value][2] = v; emit('fx', 'tap') }
function del() { if (props.locked || sel.value < 0) return; pts.value.splice(sel.value, 1); sel.value = Math.min(sel.value, pts.value.length) - 1; emit('fx', 'tap') }
function nudge(v) { if (props.locked || sel.value < 0) return; movePoint(pts.value[sel.value], v[0], v[1]); emit('fx', 'tap') }
function clear() {
  if (props.locked || !pts.value.length) return
  uni.showModal({ title: '清空这一圈？', content: `会删掉已经描好的 ${pts.value.length} 个点。`, confirmText: '清空', success: (r) => { if (r.confirm) { pts.value.splice(0); sel.value = -1 } } })
}

function set(k, v) { if (props.locked) return; props.ans[k] = v; emit('fx', 'snap') }
function bump(k, d, [a, b]) { const v = props.ans[k] + d; if (v >= a && v <= b) set(k, v) }
function scale(k) { const [a, b] = props.data.size; set('size', Math.round(Math.min(b, Math.max(a, props.ans.size * k)) * 1e4) / 1e4) }
/** 合成圖上按下：靠近黃點拖影子，其餘拖產品。 */
function grab(ev) {
  if (props.locked || state.value !== 'ok') return
  const r = scn.value.getBoundingClientRect(), a = props.ans, t = tip.value
  const shadow = can('shadow') && done.value && Math.hypot(ev.clientX - r.left - t.x * r.width, ev.clientY - r.top - t.y * r.height) < 24
  const from = shadow ? { ...t } : { x: a.x, y: a.y }
  track((e) => {
    const x = from.x + (e.clientX - ev.clientX) / r.width, y = from.y + (e.clientY - ev.clientY) / r.height
    if (shadow) a.tip = tipFrom(props.data, a, x, y)
    else { a.x = Math.round(Math.min(1.1, Math.max(-0.1, x)) * 1e4) / 1e4; a.y = Math.round(Math.min(1.2, Math.max(0, y)) * 1e4) / 1e4 }
  }, () => emit('fx', 'snap'))
}

let pics = null
async function load() {
  state.value = 'load'
  try {
    const i = props.ans.photo
    const [scene, photo] = await Promise.all([loadImg(props.data.scene, tries.value), loadImg(props.data.photos[i].src, tries.value)])
    if (dead || step.value !== 1) return
    pics = { scene, photo }
    if (!el) { el = Object.assign(document.createElement('canvas'), { width: props.data.w, height: props.data.h }); el.style.cssText = 'display:block;width:100%;height:100%' }
    cv.value.appendChild(el)
    state.value = 'ok'
    redraw()
  } catch { tries.value += 1; state.value = 'fail' }
}
function draw() {
  raf = 0
  if (!pics || !el || step.value !== 1) return
  const a = props.ans, key = JSON.stringify([a.photo, cut.value, a.temp, a.bright])
  if (made.key !== key) made = { key, cv: cutout(pics.photo, cut.value, a.temp, a.bright) }
  compose(el.getContext('2d'), props.data, a, pics.scene, made.cv)
}
const redraw = () => { if (!raf) raf = requestAnimationFrame(draw) }
watch(() => props.ans, redraw, { deep: true })
onBeforeUnmount(() => { dead = true; if (off) off(); if (raf) cancelAnimationFrame(raf) })
</script>

<style scoped>
.matte { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .row, .line { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.pick { display: grid; grid-template-columns: 4fr 3fr 3fr 3fr; gap: 8px; } .pick span { display: block; text-align: center; font-size: 12px; line-height: 20px; white-space: nowrap; }
.sc, .ph { min-width: 0; } .im { display: block; width: 100%; height: 82px; object-fit: cover; border-radius: 8px; box-sizing: border-box; pointer-events: none; } .ph { cursor: pointer; border-radius: 10px; } .ph .im { border: 3px solid transparent; } .ph.on .im { border-color: #ffd166; } .ph.on span { color: #ffd166; font-weight: 700; }
.wrap { display: flex; justify-content: center; }
.stage { position: relative; width: min(100%, 58vh); min-width: 280px; aspect-ratio: 1; border-radius: 12px; overflow: hidden; background: #17203a; touch-action: none; cursor: crosshair; user-select: none; -webkit-user-select: none; }
.pic, .ov { position: absolute; inset: 0; display: block; width: 100%; height: 100%; pointer-events: none; }
.load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 14px; color: #cfd8ea; }
.dot { position: absolute; width: 10px; height: 10px; margin: -5px 0 0 -5px; box-sizing: border-box; background: #fff; border: 2px solid #1477ff; pointer-events: none; } .dot.sm { border-radius: 50%; } .dot.on { background: #ffd166; border-color: #1a1f26; width: 14px; height: 14px; margin: -7px 0 0 -7px; }
.lens { position: absolute; border-radius: 50%; box-sizing: border-box; border: 3px solid #fff; box-shadow: 0 4px 16px rgba(0,0,0,.5); background-repeat: no-repeat; background-color: #17203a; background-origin: border-box; pointer-events: none; } .lens i { position: absolute; background: #e0313f; } .lens .h { left: 38%; right: 38%; top: calc(50% - .5px); height: 1px; } .lens .v { top: 38%; bottom: 38%; left: calc(50% - .5px); width: 1px; }
.view { position: sticky; top: var(--window-top, 0px); z-index: 5; border-radius: 12px; overflow: hidden; background: #05070d; box-shadow: 0 10px 24px rgba(0,0,0,.45); }
.cam { position: relative; width: 100%; touch-action: none; cursor: grab; user-select: none; -webkit-user-select: none; } .cv { position: absolute; inset: 0; }
.tip { position: absolute; width: 20px; height: 20px; margin: -10px 0 0 -10px; box-sizing: border-box; border-radius: 50%; background: #ffd166; border: 3px solid #1a1f26; pointer-events: none; }
.warn { padding: 10px 12px; border-radius: 10px; background: #5a2a1c; color: #ffd9c9; font-size: 13px; line-height: 1.6; cursor: pointer; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 13px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.off { opacity: .45; }
.line .n { width: 104px; flex-shrink: 0; font-size: 13px; } .n b { color: #ffd166; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; font-size: 13px; } .tipx { margin-top: -4px; }
@media (max-width: 350px) { .line .n { width: 92px; } .bt { font-size: 12px; } .row, .line { gap: 6px; } .im { height: 66px; } }
</style>
