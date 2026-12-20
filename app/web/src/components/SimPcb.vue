<!-- M17-12b PCB 佈線（2026-12-13）：雙層板 1.5 mm 柵格，按住拖動畫線（也可點起點再點同行同列的終點），選線寬、換層、打過孔、擦除、撤銷，
     去耦電容三選一。飛線只提示還沒連的焊盤（高手關沒有）；間距、線寬是否達標交卷後才講。 -->
<template>
  <div class="pcbsim">
    <div ref="box" :class="['bd', mode]" @pointerdown.prevent="down">
      <svg :viewBox="`-1 -1 ${data.w + 1} ${data.h + 1}`">
        <rect x="-.94" y="-.94" :width="data.w + .88" :height="data.h + .88" rx=".45" fill="#0d4a34" stroke="#2f8f68" stroke-width=".06" />
        <g fill="#2a7a5a"><template v-for="y in data.h" :key="y"><circle v-for="x in data.w" :key="x" :cx="x - 1" :cy="y - 1" r=".055" /></template></g>
        <defs><pattern id="pcbban" width=".4" height=".4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width=".14" height=".4" fill="#ffb199" fill-opacity=".55" /></pattern></defs>
        <g v-for="h in holes" :key="h.k"><rect :x="h.x" :y="h.y" :width="h.w" :height="h.h" fill="url(#pcbban)" /><circle :cx="h.cx" :cy="h.cy" r=".62" fill="#c9a24a" /><circle :cx="h.cx" :cy="h.cy" r=".42" fill="#0a1020" /></g>
        <g v-if="zone"><rect :x="zone.x" :y="zone.y" :width="zone.w" :height="zone.h" fill="url(#pcbban)" stroke="#ffb199" stroke-width=".05" stroke-dasharray=".2 .15" /></g>

        <rect x="4.45" y="4.4" width="2.1" height="4.2" rx=".15" fill="#1b2230" stroke="#7b8794" stroke-width=".05" />

        <g v-for="z in [1 - layer, layer]" :key="z" :opacity="z === layer ? 1 : .55" stroke-linecap="round">
          <line v-for="e in ans.edges.filter((q) => q[3] === z)" :key="e.join()" v-bind="seg(e)" :stroke="LAYER[z]" :stroke-width="data.widths[e[4]] / data.pitch" />
        </g>
        <g v-for="(p, i) in pads" :key="`p${i}`">
          <circle v-if="p.th" :cx="p.x" :cy="p.y" r=".36" :fill="NET[p.net] || '#69737f'" stroke="#fff" stroke-width=".04" /><circle v-if="p.th" :cx="p.x" :cy="p.y" r=".23" fill="#0a1020" />
          <rect v-else :x="p.x - .33" :y="p.y - .33" width=".66" height=".66" rx=".08" :fill="NET[p.net] || '#69737f'" stroke="#fff" stroke-width=".03" />
        </g>
        <g v-if="ans.cap === null"><g v-for="(c, i) in data.caps" :key="`c${i}`"><rect v-bind="capBox(c)" fill="none" stroke="#fff" stroke-width=".05" stroke-dasharray=".16 .12" rx=".12" /></g></g>
        <rect v-else v-bind="capBox(data.caps[ans.cap])" fill="none" stroke="#fff" stroke-width=".05" rx=".12" />
        <g v-for="v in ans.vias" :key="`v${v.join()}`"><circle :cx="v[0]" :cy="v[1]" :r="data.via / 2 / data.pitch" fill="#e8d48a" stroke="#0a1020" stroke-width=".03" /><circle :cx="v[0]" :cy="v[1]" r=".12" fill="#0a1020" /></g>
        <g v-if="data.rats" stroke-width=".045" stroke-dasharray=".14 .12"><line v-for="(r, i) in rats" :key="`r${i}`" :x1="r.a.x" :y1="r.a.y" :x2="r.b.x" :y2="r.b.y" :stroke="NET[r.net]" /></g>
        <polyline v-if="path.length > 1" :points="path.map((p) => p.join()).join(' ')" fill="none" stroke="#fff" stroke-opacity=".7" :stroke-width="data.widths[w] / data.pitch" stroke-linecap="round" stroke-linejoin="round" />
        <circle v-if="cur" :cx="cur[0]" :cy="cur[1]" r=".5" fill="none" stroke="#ffd166" stroke-width=".09" />
      </svg>
      <div v-for="t in labels" :key="t.k" :class="['tx', t.c]" :style="{ left: ((t.x + 1) / (data.w + 1)) * 100 + '%', top: ((t.y + 1) / (data.h + 1)) * 100 + '%' }">{{ t.t }}</div>
    </div>
    <div class="nets"><span v-for="n in data.nets" :key="n"><i :style="{ background: NET[n] }">{{ LET[n] }}</i>{{ n }}</span><span><i class="nc" />空脚</span></div>

    <div class="panel">
      <div class="line"><span class="n">工具</span>
        <div :class="['bt', { on: mode === 'draw' }]" data-op="draw" @click="setMode('draw')">✏️ 走线</div><div :class="['bt', { on: mode === 'erase' }]" data-op="erase" @click="setMode('erase')">🧽 擦除</div><div :class="['bt', { off: !undo.length }]" data-op="undo" @click="back">↩ 撤销</div></div>
      <div class="line"><span class="n">走线层</span>
        <div v-for="z in [0, 1]" :key="z" :class="['bt', { on: layer === z }]" :data-op="`layer${z}`" @click="setLayer(z)"><i class="dot" :style="{ background: LAYER[z] }" />{{ z ? '底层' : '顶层' }}</div><div class="bt" data-op="via" @click="via">◎ 过孔换层</div></div>
      <div class="line"><span class="n">线宽 mm</span><div v-for="(x, i) in data.widths" :key="x" :class="['bt', { on: w === i }]" :data-op="`w${i}`" @click="w = i; $emit('fx', 'tap')">{{ x }}</div></div>
      <div v-if="data.cap === null" class="line"><span class="n">电容 C1</span><div v-for="(c, i) in data.caps" :key="i" :class="['bt', { on: ans.cap === i }]" :data-op="`cap${i}`" @click="setCap(i)">位置 {{ 'ABC'[i] }}</div></div>
      <div class="tip">{{ tip }}</div>
      <div v-if="data.via_max" class="tip">已用过孔 {{ ans.vias.length }} / {{ data.via_max }} 个</div>
    </div>

    <div class="spec"><div class="dh">打样规格</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="spec"><div class="dh">布线常识</div><div v-for="(s, i) in data.tips" :key="i" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { addPath, airwires, ends, eraseAt, padsOf, steps } from '../utils/simPcb.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const NET = { VCC: '#ffd166', GND: '#f4f7fb', SDA: '#e58bff', SCL: '#6fe3a5' }
const LET = { VCC: 'V', GND: 'G', SDA: 'D', SCL: 'C' } // 焊盤上的字母，不只靠顏色區分
const LAYER = ['#e5484d', '#3b82f6']
const box = ref(null)
const mode = ref('draw')
const layer = ref(0)
const w = ref(0)
const cur = ref(null)  // 筆尖：點一下放下，再點同行同列的點就連過去；過孔打在這裡
const tapped = ref(false) // 筆尖是點出來的才可點到點連線；拖線的終點只供打過孔，免得點別處時多出一段線
const path = ref([])   // 正在拖的路徑
const undo = ref([])
const hint = ref('')
let saved = false
const pads = computed(() => padsOf(props.data, props.ans.cap))
const rats = computed(() => (props.data.rats ? airwires(props.data, props.ans) : []))
const tip = computed(() => hint.value || (mode.value === 'erase' ? `在${layer.value ? '底层' : '顶层'}的线上点或拖，擦掉接到那一点的线和过孔。`
  : cur.value && !tapped.value ? '可以接着拖动画线；点“过孔换层”在黄圈处打孔。' : cur.value ? '再点同一行或同一列的点，会直接连过去；点“过孔换层”在黄圈处打孔。' : '从焊盘按住拖动画线；也可以先点起点，再点终点。'))
const holes = computed(() => props.data.holes.map(([x, y]) => ({ k: `${x}-${y}`, cx: x, cy: y, x: x ? x - 1.4 : -0.9, y: y ? y - 1.4 : -0.9, w: 2.3, h: 2.3 })))
const zone = computed(() => {
  const z = props.data.zone
  if (!z.length) return null
  const [xs, ys] = [z.map((p) => p[0]), z.map((p) => p[1])]
  const [x, y] = [Math.min(...xs) - 0.4, Math.min(...ys) - 0.4]
  return { x, y, w: Math.max(...xs) + 0.4 - x, h: Math.max(...ys) + 0.4 - y }
})
/** 插座名稱：放在焊盤旁的空處。 */
const names = computed(() => ['J1', 'J2'].map((n) => {
  const a = props.data.pads.filter((p) => p.part === n)
  const col = a[0].x === a[1].x
  return { n, x: col ? a[0].x : (a[0].x + a[1].x) / 2, y: (col ? Math.min(...a.map((p) => p.y)) : a[0].y) + (col || n === 'J1' ? -0.6 : 0.85) }
}))
/** 板上文字用疊加的 div：模板裡的 svg text 會被 uni-app 換成自己的組件而不顯示。 */
const labels = computed(() => [
  ...names.value.map((t) => ({ k: t.n, t: t.n, x: t.x, y: t.y })), { k: 'U1', t: 'U1', x: 5.5, y: 6.5 },
  ...(zone.value ? [{ k: 'z', t: '天线', c: 'ban', x: zone.value.x + zone.value.w / 2, y: zone.value.y + zone.value.h / 2 }] : []),
  ...(props.ans.cap === null ? props.data.caps.map((c, i) => ({ k: `c${i}`, t: 'ABC'[i], c: 'cap', x: (c[0].x + c[1].x) / 2, y: c[0].y }))
    : [{ k: 'C1', t: 'C1', x: (props.data.caps[props.ans.cap][0].x + props.data.caps[props.ans.cap][1].x) / 2, y: props.data.caps[props.ans.cap][0].y + (props.data.caps[props.ans.cap][0].y < 6 ? -0.78 : 0.82) }]),
  ...pads.value.filter((p) => p.net && !props.ans.vias.some((v) => v[0] === p.x && v[1] === p.y)).map((p) => ({ k: `p${p.x}-${p.y}`, t: LET[p.net], c: p.th ? 'pad th' : 'pad', x: p.x, y: p.y }))])
const seg = (e) => { const [a, b] = ends(e); return { x1: a[0], y1: a[1], x2: b[0], y2: b[1] } }
const capBox = (c) => ({ x: Math.min(c[0].x, c[1].x) - 0.48, y: c[0].y - 0.48, width: 1.96, height: 0.96 })

function keep() { undo.value = [...undo.value.slice(-49), JSON.stringify(props.ans)] }
function back() {
  if (props.locked || !undo.value.length) return
  Object.assign(props.ans, JSON.parse(undo.value[undo.value.length - 1]))
  undo.value = undo.value.slice(0, -1)
  cur.value = null
  emit('fx', 'tap')
}
function setMode(m) { mode.value = m; cur.value = null; hint.value = ''; emit('fx', 'tap') }
function setLayer(z) { layer.value = z; hint.value = ''; emit('fx', 'tap') }
function setCap(i) { if (props.locked || props.ans.cap === i) return; keep(); props.ans.cap = i; emit('fx', 'snap') }
function via() {
  if (props.locked) return
  if (!cur.value) { hint.value = '先在要打孔的位置点一下，出现黄圈后再按过孔。'; return }
  const [x, y] = cur.value
  const th = props.data.pads.some((p) => p.th && p.x === x && p.y === y) // 帶孔焊盤本身通兩層
  if (!th && !props.ans.vias.some((v) => v[0] === x && v[1] === y)) { keep(); props.ans.vias = [...props.ans.vias, [x, y]] }
  layer.value = 1 - layer.value
  hint.value = ''
  emit('fx', 'snap')
}

function at(ev) {
  const b = box.value.getBoundingClientRect()
  const k = (v, o, size, n) => Math.max(0, Math.min(n - 1, Math.round(((v - o) / size) * (n + 1) - 1)))
  return [k(ev.clientX, b.left, b.width, props.data.w), k(ev.clientY, b.top, b.height, props.data.h)]
}
function wipe(p) {
  const r = eraseAt(props.ans, p, layer.value)
  if (r.edges.length === props.ans.edges.length && r.vias.length === props.ans.vias.length) return
  if (!saved) { keep(); saved = true }
  Object.assign(props.ans, r)
  emit('fx', 'tap')
}
function down(ev) {
  if (props.locked) return
  hint.value = ''
  saved = false
  path.value = [at(ev)]
  if (mode.value === 'erase') wipe(path.value[0])
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', cancel)
}
function move(ev) {
  const p = at(ev)
  const last = path.value[path.value.length - 1]
  if (p[0] === last[0] && p[1] === last[1]) return
  if (mode.value === 'erase') { path.value = [p]; wipe(p); return }
  let out = path.value
  for (const q of steps(last, p).slice(1)) { // 往回拖就收回
    const i = out.findIndex((o) => o[0] === q[0] && o[1] === q[1])
    out = i >= 0 ? out.slice(0, i + 1) : [...out, q]
  }
  path.value = out
}
function up() {
  const pts = path.value
  cancel()
  if (mode.value === 'erase' || !pts.length || props.locked) return
  const end = pts[pts.length - 1]
  if (pts.length > 1) { lay(pts); cur.value = end; tapped.value = false; return }
  const c = cur.value
  if (c && c[0] === end[0] && c[1] === end[1]) cur.value = null
  else {
    if (c && tapped.value && (c[0] === end[0] || c[1] === end[1])) lay(steps(c, end))
    cur.value = end
    tapped.value = true
    emit('fx', 'tap')
  }
}
function lay(pts) { keep(); props.ans.edges = addPath(props.ans.edges, pts, layer.value, w.value); emit('fx', 'snap') }
function cancel() {
  path.value = []
  window.removeEventListener('pointermove', move)
  window.removeEventListener('pointerup', up)
  window.removeEventListener('pointercancel', cancel)
}
onBeforeUnmount(cancel)
</script>

<style scoped>
.pcbsim { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
/* 定位容器，讓標籤按百分比貼在板上 */
.bd { position: relative; width: 100%; max-width: 460px; margin: 0 auto; touch-action: none; user-select: none; cursor: crosshair; filter: drop-shadow(0 10px 20px rgba(0,0,0,.45)); } .bd svg { display: block; width: 100%; }
.bd.erase { cursor: cell; }
.tx { position: absolute; transform: translate(-50%, -50%); font-size: 12px; line-height: 1; font-weight: 700; color: #fff; text-shadow: 0 0 3px #062418; pointer-events: none; white-space: nowrap; } .tx.ban { padding: 3px 4px; border-radius: 4px; background: rgba(10,16,32,.75); font-size: 11px; color: #ffd9c9; } .tx.cap { font-size: 15px; } .tx.pad { color: #1a1f26; text-shadow: none; font-size: 11px; } .tx.pad.th { color: #fff; font-size: 10px; }
.nets { display: flex; flex-wrap: wrap; justify-content: center; gap: 6px 14px; font-size: 13px; } .nets span { display: flex; align-items: center; gap: 5px; } .nets i { width: 17px; height: 17px; border-radius: 4px; display: flex; align-items: center; justify-content: center; font: 700 11px/1 sans-serif; color: #1a1f26; } .nets .nc { background: #69737f; }
.panel, .spec { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 10px; }
.spec { gap: 4px; } .dh { font-weight: 700; } .li { line-height: 1.7; color: #cfd8ea; } .tip { color: #cfd8ea; line-height: 1.6; }
.line { display: flex; align-items: center; gap: 8px; } .line .n { width: 58px; flex-shrink: 0; }
.bt { flex: 1; min-height: 42px; display: flex; align-items: center; justify-content: center; gap: 5px; border-radius: 10px; background: rgba(255,255,255,.14); cursor: pointer; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.off { opacity: .45; }
.dot { width: 10px; height: 10px; border-radius: 50%; }
@media (max-width: 350px) { .line { gap: 5px; } .line .n { width: 50px; font-size: 12px; } .bt { font-size: 12px; } }
</style>
