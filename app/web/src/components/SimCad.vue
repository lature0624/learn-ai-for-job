<!-- M17-12b 外殼建模（C0-4，2026-12-13）：按電路板圖紙填拉伸、抽殼、螺絲柱、開口的尺寸，3D 外殼實時變化，可轉動、剖開、放入電路板試裝（高手關不能試裝）。
     3D 用原生 WebGL（utils/simCad.js 生成網格）；作答中不顯示是否達標。 -->
<template>
  <div class="cad">
    <div class="view">
      <div ref="box" class="cv" @pointerdown.prevent="down"><div v-if="fail" class="load">这个浏览器不能显示 3D 预览，可以照图纸填尺寸，不影响判分。</div>
        <template v-else><div v-for="t in marks" :key="t.s" class="mk" :style="{ left: t.x + '%', top: t.y + '%' }">{{ t.s }}</div></template>
      </div>
      <div class="bar">
        <div v-for="v in VIEWS" :key="v.n" class="bt" :data-op="`view-${v.k}`" @click="look(v)">{{ v.n }}</div>
        <div :class="['bt', { on: cutaway }]" data-op="cutaway" @click="cutaway = !cutaway; $emit('fx', 'tap')">剖开</div>
        <div v-if="data.fit" :class="['bt', { on: fit }]" data-op="fit" @click="fit = !fit; $emit('fx', 'snap')">试装</div>
      </div>
    </div>

    <div class="panel">
      <div class="dh">电路板图纸（单位 mm）</div>
      <template v-for="d in sheets" :key="d.tip">
        <div class="dw">
          <svg :viewBox="`0 0 ${d.w} ${d.h}`"><template v-for="(q, i) in d.shapes" :key="i"><line v-if="q.t === 'line'" v-bind="q" /><rect v-else-if="q.t === 'rect'" v-bind="q" /><circle v-else v-bind="q" /></template></svg>
          <!-- uni-app 不顯示 SVG 裡的 text，尺寸數字用定位的 div -->
          <div v-for="(q, i) in d.texts" :key="`t${i}`" :class="['dt', q.a, { r: q.r }]" :style="{ left: q.x / d.w * 100 + '%', top: q.y / d.h * 100 + '%' }">{{ q.s }}</div>
        </div>
        <div class="tip">{{ d.tip }}</div>
      </template>
      <div class="li">· 四个孔的直径都是 {{ data.board.hole }}</div>
      <div v-for="p in data.ports" :key="p.name" class="li">· {{ p.name }}：宽 {{ p.w }}、高 {{ p.h }}，贴着板面，插口朝{{ faceName(p.f) }}</div>
    </div>

    <div v-for="g in groups" :key="g.n" class="panel">
      <div class="dh">{{ g.n }}</div>
      <div v-if="g.tip" class="tip">{{ g.tip }}</div>
      <div v-if="g.cut" class="line"><span class="n">开在哪一面</span><div v-for="f in data.faces" :key="f.code" :class="['bt', { on: g.cut.f === f.code }]" :data-op="`${g.id}-${f.code}`" @click="pick(g.cut, 'f', f.code)">{{ f.name }}</div></div>
      <div v-for="r in g.rows" :key="r.k" class="line">
        <span class="n">{{ r.n }}</span>
        <div v-if="isFixed(r, g)" class="fx">{{ g.obj[r.k] }} mm（已定好）</div>
        <template v-else-if="r.k === 'd' && !g.cut"><div v-for="d in data.drills" :key="d" :class="['bt sm', { on: ans.d === d }]" :data-op="`d-${d}`" @click="pick(ans, 'd', d)">{{ d }}</div></template>
        <template v-else>
          <div class="bt st" @click="step(g, r, -0.5)">−</div>
          <input class="in" type="digit" :value="txt[g.id + r.k] ?? String(g.obj[r.k])" :disabled="locked" :data-op="g.id + r.k" :maxlength="6" @input="type(g, r, $event)" @blur="delete txt[g.id + r.k]" />
          <div class="bt st" @click="step(g, r, 0.5)">＋</div>
        </template>
      </div>
      <div v-if="g.vol" class="tip">当前塑料用量约 {{ (volume(ans) / 1000).toFixed(1) }} cm³</div>
    </div>

    <div class="spec"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="spec"><div class="dh">建模常识</div><div v-for="(s, i) in data.tips" :key="i" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { camera, drawSide, drawTop, mesh, project, volume } from '../utils/simCad.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const VIEWS = [{ k: 'iso', n: '立体', yaw: -0.55, pitch: 0.65 }, { k: 'top', n: '俯视', yaw: 0, pitch: Math.PI / 2 }, { k: 'front', n: '正面', yaw: 0, pitch: 0 }]
const box = ref(null)
const fail = ref(false)
const cutaway = ref(false)
const fit = ref(false)
const eye = reactive({ yaw: -0.55, pitch: 0.65 })
const aspect = ref(1.5)
const txt = reactive({}) // 正在輸入的原文，避免「3.」被改成「3」
const sheets = computed(() => [{ ...drawTop(props.data), tip: '从上往下看，图的下方是前面。黑色方块是最高的元件。' }, { ...drawSide(props.data), tip: '从前面看：元件高度从板面量起，下方是焊脚。' }])
const faceName = (f) => props.data.faces.find((x) => x.code === f).name
const isFixed = (r, g) => !g.cut && !!props.data.fixed && r.k in props.data.fixed
const groups = computed(() => [
  { id: '', n: '① 拉伸外形', obj: props.ans, rows: [{ k: 'L', n: '长（左右）' }, { k: 'W', n: '宽（前后）' }, { k: 'H', n: '总高' }] },
  { id: '', n: '② 抽壳', obj: props.ans, rows: [{ k: 't', n: '壁厚' }], vol: props.data.level > 1 },
  { id: '', n: '③ 螺丝柱：画一根，再阵列成四根', tip: '位置从外壳的左前角量到第一根柱（左前那根）的中心。', obj: props.ans,
    rows: [{ k: 'x', n: '离左边 X' }, { k: 'y', n: '离前边 Y' }, { k: 'dx', n: '左右间距' }, { k: 'dy', n: '前后间距' }, { k: 'h', n: '柱高' }, { k: 'D', n: '外径' }, { k: 'd', n: '底孔' }] },
  ...props.ans.cuts.map((c, i) => ({ id: `c${i}`, n: `${['④', '⑤'][i]} 拉伸切除：${props.data.ports[i].name}开口`, tip: '位置从外壳角量到开口中心；前后两面从左边量起，左右两面从前边量起。', cut: c, obj: c,
    rows: [{ k: 'p', n: '离角距离' }, { k: 'z', n: '中心高度' }, { k: 'w', n: '开口宽' }, { k: 'h', n: '开口高' }] }))])
const cam = computed(() => camera([props.ans.L, props.ans.W, props.ans.H], eye.yaw, eye.pitch, aspect.value))
const marks = computed(() => {
  const { L, W, H } = props.ans
  return [['原点', [0, 0, 0]], ['X', [L * 1.06, 0, 0]], ['Y', [0, W * 1.08, H]]].map(([s, p]) => { const [x, y] = project(cam.value, p); return { s, x: Math.min(95, Math.max(5, x)), y: Math.min(95, Math.max(5, y)) } })
})

function put(o, k, v) { if (!props.locked) o[k] = Math.min(200, Math.max(0, Math.round((Number(v) || 0) * 100) / 100)) }
function type(g, r, ev) { const v = ev.detail ? ev.detail.value : ev.target.value; txt[g.id + r.k] = v; put(g.obj, r.k, v) }
function step(g, r, d) { delete txt[g.id + r.k]; put(g.obj, r.k, g.obj[r.k] + d); emit('fx', 'tap') }
function pick(o, k, v) { if (!props.locked) { o[k] = v; emit('fx', 'snap') } }
function look(v) { eye.yaw = v.yaw; eye.pitch = v.pitch; emit('fx', 'tap') }

let from = null
function down(ev) {
  from = [ev.clientX, ev.clientY, eye.yaw, eye.pitch]
  window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up)
}
function move(ev) {
  if (!from) return
  eye.yaw = from[2] + (ev.clientX - from[0]) * 0.01
  eye.pitch = Math.min(Math.PI / 2, Math.max(-0.5, from[3] + (ev.clientY - from[1]) * 0.01))
}
function up() {
  from = null
  window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up)
}

// ---- WebGL ----
const VS = `attribute vec3 p; attribute vec3 n; attribute vec3 c; uniform mat4 m; uniform float bias; varying vec3 vc; varying float vy; varying float face;
void main(){ gl_Position = m * vec4(p, 1.0); gl_Position.z -= bias; vy = p.y;
 vec3 q = vec3(m[0][2]*n.x + m[1][2]*n.y + m[2][2]*n.z, n.z, n.x); face = q.x;
 vc = c * (0.62 + 0.3 * max(0.0, n.z) + 0.16 * abs(n.x) + 0.04 * abs(n.y)); }`
const FS = `precision mediump float; varying vec3 vc; varying float vy; varying float face; uniform float clip; uniform vec4 tint;
void main(){ if (vy < clip || (tint.a < 1.0 && face > 0.0)) discard; gl_FragColor = tint.a > 1.5 ? vec4(tint.rgb, 1.0) : vec4(clip > -500.0 && face > 0.0001 ? vec3(0.95, 0.45, 0.3) : vc, tint.a); }`
let gl = null
let cv = null
let prog = null
let buf = null
let loc = {}
let parts = null
let raf = 0
let ro = null

function setup() {
  gl = cv.getContext('webgl', { antialias: true })
  if (!gl) { fail.value = true; return }
  prog = gl.createProgram()
  for (const [t, s] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, FS]]) {
    const h = gl.createShader(t)
    gl.shaderSource(h, s); gl.compileShader(h); gl.attachShader(prog, h)
  }
  gl.linkProgram(prog)
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { fail.value = true; gl = null; return }
  gl.useProgram(prog)
  for (const k of ['p', 'n', 'c']) loc[k] = gl.getAttribLocation(prog, k)
  for (const k of ['m', 'bias', 'clip', 'tint']) loc[k] = gl.getUniformLocation(prog, k)
  buf = { tri: gl.createBuffer(), glass: gl.createBuffer(), line: gl.createBuffer() }
}
function draw() {
  raf = 0
  if (!gl) return
  if (!parts) {
    parts = mesh(props.data, props.ans, fit.value && props.data.fit)
    for (const k of Object.keys(buf)) { gl.bindBuffer(gl.ARRAY_BUFFER, buf[k]); gl.bufferData(gl.ARRAY_BUFFER, parts[k], gl.DYNAMIC_DRAW) }
  }
  gl.viewport(0, 0, cv.width, cv.height)
  gl.clearColor(0.04, 0.07, 0.13, 1)
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
  gl.enable(gl.DEPTH_TEST)
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA)
  gl.uniformMatrix4fv(loc.m, false, cam.value)
  gl.uniform1f(loc.clip, cutaway.value ? props.ans.y : -1000) // 剖在第一排螺絲柱的中心
  const pass = (k, mode, stride, tint, bias) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buf[k])
    for (const [i, a] of ['p', 'n', 'c'].entries()) {
      if (i && stride === 3) { gl.disableVertexAttribArray(loc[a]); gl.vertexAttrib3f(loc[a], 0, 0, 0); continue }
      gl.enableVertexAttribArray(loc[a]); gl.vertexAttribPointer(loc[a], 3, gl.FLOAT, false, stride * 4, i * 12)
    }
    gl.uniform4f(loc.tint, ...tint); gl.uniform1f(loc.bias, bias)
    gl.drawArrays(mode, 0, parts[k].length / stride)
  }
  pass('tri', gl.TRIANGLES, 9, [0, 0, 0, 1], 0)
  pass('line', gl.LINES, 3, [0.05, 0.1, 0.2, 2], 0.0015)
  gl.enable(gl.BLEND)
  pass('glass', gl.TRIANGLES, 9, [0, 0, 0, 0.62], 0)
  gl.disable(gl.BLEND)
}
const redraw = () => { if (!raf) raf = requestAnimationFrame(draw) }
function resize() {
  const r = box.value.getBoundingClientRect()
  const dpr = Math.min(2, window.devicePixelRatio || 1)
  cv.width = Math.max(1, Math.round(r.width * dpr)); cv.height = Math.max(1, Math.round(r.height * dpr))
  aspect.value = r.width / Math.max(1, r.height)
  redraw()
}
watch([() => props.ans, fit], () => { parts = null; redraw() }, { deep: true })
watch([cam, cutaway], redraw)
onMounted(() => {
  cv = document.createElement('canvas') // 模板裡寫 canvas 會被 uni-app 換成自己的組件
  cv.style.cssText = 'display:block;width:100%;height:100%'
  box.value.appendChild(cv)
  setup()
  resize()
  if (window.ResizeObserver) { ro = new ResizeObserver(resize); ro.observe(box.value) }
})
onBeforeUnmount(() => {
  up()
  if (ro) ro.disconnect()
  if (raf) cancelAnimationFrame(raf)
  const x = gl && gl.getExtension('WEBGL_lose_context') // 及時釋放，反覆開局不會用完瀏覽器的上下文名額
  if (x) x.loseContext()
  gl = null
})
</script>

<style scoped>
.cad { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.view { position: sticky; top: var(--window-top, 0px); z-index: 5; padding: 8px; border-radius: 14px; background: #0d1424; box-shadow: 0 10px 24px rgba(0,0,0,.45); }
.cv { position: relative; height: 220px; border-radius: 8px; overflow: hidden; background: #0a1222; touch-action: none; cursor: grab; }
.load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; padding: 20px; text-align: center; font-size: 13px; color: #cfd8ea; }
.mk { position: absolute; z-index: 1; transform: translate(-50%, -50%); padding: 0 5px; border-radius: 4px; background: rgba(28,61,99,.85); font-size: 11px; line-height: 16px; color: #fff; pointer-events: none; white-space: nowrap; }
.bar { display: flex; gap: 6px; margin-top: 8px; font-size: 13px; }
.panel, .spec { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 10px; }
.spec { gap: 4px; } .dh { font-weight: 700; } .li { line-height: 1.7; color: #cfd8ea; } .tip { color: #cfd8ea; line-height: 1.6; }
.dw { position: relative; border-radius: 8px; background: #0f2f57; } .dw svg { display: block; width: 100%; }
.dt { position: absolute; transform: translate(-50%, -50%); font-size: 12px; line-height: 13px; padding: 0 1px; background: #0f2f57; color: #ffd166; white-space: nowrap; } .dt.e { transform: translate(-100%, -50%); } .dt.s { transform: translate(0, -50%); } .dt.r { transform: translate(-50%, -50%) rotate(-90deg); }
.line { display: flex; align-items: center; gap: 6px; } .line .n { width: 72px; flex-shrink: 0; }
.bt { flex: 1; min-height: 42px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.14); cursor: pointer; white-space: nowrap; user-select: none; -webkit-user-select: none; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.bt.st { flex: 0 0 46px; font-size: 18px; } .bar .bt { min-height: 38px; }
.fx { color: #9fe8b8; min-height: 30px; display: flex; align-items: center; }
.in { flex: 1; min-width: 0; height: 42px; padding: 0 12px; border-radius: 10px; background: #fff; color: #1a1f26; font-size: 16px; box-sizing: border-box; text-align: center; }
</style>
