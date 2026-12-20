<!-- M16 萬用表排故（2026-12-13）：電路板上點測試點放紅黑表筆，切換電壓／電阻檔和電源，讀數由服務端按電路算出；
     帶電測電阻會警告。選故障元件和類型作為診斷。measure 由頁面傳入（正式題或訓練場接口）。 -->
<template>
  <div class="bench">
    <div v-if="data.boards.length > 1" class="tabs">
      <div v-for="(b, i) in data.boards" :key="i" :class="['tab', { on: i === n }]" @click="n = i">第 {{ i + 1 }} 块板{{ diag(i) ? ' ✓' : '' }}</div>
    </div>
    <div class="symptom">🔧 {{ bd.symptom }}</div>

    <div :class="['pcb', { live: power }]">
      <img class="bimg" :src="boardSrc" alt="电路板" draggable="false" />
      <svg class="wires" viewBox="0 0 360 240">
        <path v-if="red !== null" :d="wire(red, 250)" stroke="#ff4d4d" /><path v-if="black !== null" :d="wire(black, 110)" stroke="#222831" />
      </svg>
      <div v-for="(p, i) in PTS" :key="i" :class="['tp', { red: red === i, black: black === i }]"
           :style="{ left: p[0] / 3.6 + '%', top: p[1] / 2.4 + '%' }" :data-tp="i" @click="place(i)"><i /><b>{{ data.points[i] }}</b></div>
      <div :class="['led', power ? bd.led : 'off']" />
    </div>

    <div :class="['meter', { shake }]">
      <div class="lcd"><span class="unit">{{ mode === 'V' ? 'DC V' : 'Ω' }}</span><span class="num">{{ reading }}</span></div>
      <div class="knobs">
        <div :class="['knob', { on: mode === 'V' }]" @click="setMode('V')">V⎓ 电压</div>
        <div :class="['knob', { on: mode === 'R' }]" @click="setMode('R')">Ω 电阻</div>
        <div :class="['knob', 'pw', { on: power }]" @click="togglePower">⏻ {{ power ? '已通电' : '已断电' }}</div>
      </div>
      <div class="probes">
        <div :class="['probe', 'r', { on: hand === 'red' }]" @click="hand = 'red'">红表笔 {{ red === null ? '未放' : data.points[red] }}</div>
        <div :class="['probe', 'k', { on: hand === 'black' }]" @click="hand = 'black'">黑表笔 {{ black === null ? '未放' : data.points[black] }}</div>
      </div>
      <div :class="['tip', { again: failed }]" @click="failed && read()">{{ failed ? '没连上，没有读到数值。点这里重测' : note || '先点红或黑表笔，再点电路板上的测试点；两支都放好就自动读数。' }}</div>
    </div>

    <div v-if="mine.length" class="log">
      <div :class="['lh', { bad: data.acts_limit && mine.length > data.acts_limit }]">本板测量 {{ mine.length }}{{ data.acts_limit ? ` / ${data.acts_limit}` : '' }} 次</div>
      <div v-for="(a, i) in mine.slice(-6).reverse()" :key="i" class="lr"><span>{{ a.mode === 'V' ? '电压' : '电阻' }} {{ data.points[a.a] }} → {{ data.points[a.b] }}{{ a.mode === 'V' && !a.power ? '（断电）' : '' }}</span><b :class="{ bad: a.unsafe }">{{ a.text }}</b></div>
    </div>

    <div class="diag">
      <div class="dh">诊断：哪个元件坏了？</div>
      <div class="chips"><div v-for="p in data.parts" :key="p.code" :class="['chip', { on: ans.boards[n].part === p.code }]" @click="pick('part', p.code)">{{ p.name }}</div></div>
      <div class="dh">故障类型</div>
      <div class="chips"><div v-for="f in data.faults" :key="f.code" :class="['chip', { on: ans.boards[n].fault === f.code }]" @click="pick('fault', f.code)">{{ f.name }}</div></div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { actKey } from '../utils/sim.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, acts: { type: Array, required: true },
  measure: { type: Function, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
// 測試點座標（與 boardSvg 同一坐標系 360×240），序號與後端節點一致
const PTS = [[115, 205], [32, 40], [118, 40], [205, 40], [205, 108], [205, 160], [305, 112]]
const n = ref(0)
const mode = ref('V')
const power = ref(true)
const red = ref(null)
const black = ref(null)
const hand = ref('red')
const reading = ref('– – –')
const note = ref('')
const failed = ref(false) // 測量請求沒到服務器：可點提示重測
const shake = ref(false)
const bd = computed(() => props.data.boards[n.value])
const mine = computed(() => props.acts.filter((a) => a.board === n.value))
const diag = (i) => props.ans.boards[i].part && props.ans.boards[i].fault
let seq = 0

const boardSvg = computed(() => {
  const L = bd.value.labels
  const res = (x, y, name, val) => `<rect x="${x - 8}" y="${y}" width="16" height="36" rx="4" fill="#d9b382" stroke="#8a6a3f"/><rect x="${x - 8}" y="${y + 7}" width="16" height="4" fill="#7a3b12"/><rect x="${x - 8}" y="${y + 15}" width="16" height="4" fill="#1f2937"/><rect x="${x - 8}" y="${y + 23}" width="16" height="4" fill="#b91c1c"/><text x="${x + 14}" y="${y + 17}" class="t">${name}</text><text x="${x + 14}" y="${y + 30}" class="s">${val}Ω</text>`
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 240" width="1080" height="720"><style>.t{fill:#eafff2;font:700 12px sans-serif}.s{fill:#a7e3c0;font:11px sans-serif}</style>
<defs><pattern id="pg" width="12" height="12" patternUnits="userSpaceOnUse"><circle cx="6" cy="6" r=".7" fill="#1c7a4a"/></pattern></defs>
<rect width="360" height="240" rx="12" fill="#0d5a36"/><rect width="360" height="240" rx="12" fill="url(#pg)"/>
${[[12, 12], [348, 12], [12, 228], [348, 228]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="5" fill="#c9a24a"/><circle cx="${x}" cy="${y}" r="2.6" fill="#0a1020"/>`).join('')}
<g fill="none" stroke="#d8a94e" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"><path d="M32 100V40H305V58M205 40V58M205 94V122M205 148V205M305 94V130M305 166V205M32 150V205H305"/></g>
<rect x="14" y="92" width="36" height="66" rx="5" fill="#20262f" stroke="#59636f"/><rect x="24" y="86" width="16" height="7" rx="2" fill="#c9ccd1"/><text x="32" y="122" class="t" text-anchor="middle">+</text><text x="32" y="140" class="s" text-anchor="middle">${bd.value.vcc}V</text>
<rect x="55" y="31" width="42" height="18" rx="8" fill="#e8eef2" fill-opacity=".9" stroke="#8d99a5"/><path d="M60 40h32" stroke="#64748b" stroke-width="1.5"/><text x="76" y="25" class="t" text-anchor="middle">F1</text>
<rect x="141" y="30" width="42" height="20" rx="3" fill="#1f2937" stroke="#94a3b8"/><rect x="160" y="33" width="18" height="14" rx="2" fill="#ef4444"/><text x="162" y="25" class="t" text-anchor="middle">S1</text>
${res(205, 58, 'R1', L.R1)}${res(305, 58, 'R2', L.R2)}${res(305, 130, 'R3', L.R3)}
<path d="M194 122h22v14a11 11 0 0 1-22 0z" fill="#ff6b6b" fill-opacity=".55" stroke="#ffc2c2"/><text x="224" y="138" class="t">D1</text><text x="213" y="190" class="s">W1</text><text x="258" y="115" class="s">输出</text></svg>`
})

const boardSrc = computed(() => `data:image/svg+xml,${encodeURIComponent(boardSvg.value)}`)

/** 表筆線：從板下緣到測試點的曲線。 */
function wire(i, fromX) {
  const [x, y] = PTS[i]
  return `M${fromX} 240 C ${fromX} ${Math.min(225, y + 70)}, ${x} ${y + 60}, ${x} ${y}`
}

async function read() {
  note.value = ''
  failed.value = false
  if (red.value === null || black.value === null) { reading.value = '– – –'; return }
  const q = { board: n.value, mode: mode.value, power: power.value, a: red.value, b: black.value }
  const my = ++seq
  if (q.mode === 'V' && !q.power) { reading.value = '0.00 V'; return } // 斷電時電壓必為 0，不算一次測量
  let r = props.acts.find((x) => actKey(x) === actKey(q))
  if (!r) {
    if (props.locked) return
    reading.value = '· · ·'
    try { r = await props.measure(q) } catch (e) { if (my === seq) { reading.value = '– – –'; note.value = e.message; failed.value = !!e.net } return }
  }
  if (my !== seq) return
  reading.value = r.text
  if (r.unsafe) {
    note.value = `⚠️ ${r.note || '带电测电阻很危险，先断电。'}`
    shake.value = true
    setTimeout(() => { shake.value = false }, 450)
    emit('fx', 'warn')
  } else emit('fx', 'beep')
}

function place(i) {
  if (hand.value === 'red') { red.value = i; if (black.value === null) hand.value = 'black' } else { black.value = i; if (red.value === null) hand.value = 'red' }
  emit('fx', 'tap')
  read()
}
function setMode(m) { if (mode.value !== m) { mode.value = m; emit('fx', 'tap'); read() } }
function togglePower() { power.value = !power.value; emit('fx', 'tap'); read() }
function pick(k, v) { if (!props.locked) { props.ans.boards[n.value][k] = v; emit('fx', 'tap') } }
watch(n, () => { seq++; red.value = null; black.value = null; hand.value = 'red'; reading.value = '– – –'; note.value = ''; failed.value = false; power.value = true; mode.value = 'V' })
</script>

<style scoped>
.lh.bad { color: #ffb199; }
.bench { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; }
.tab { flex: 1; min-height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.08); font-size: 14px; }
.tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.symptom { padding: 10px 12px; border-radius: 10px; background: rgba(255,209,102,.14); border: 1px solid rgba(255,209,102,.4); font-size: 14px; line-height: 1.6; }
.pcb { position: relative; border-radius: 14px; box-shadow: 0 12px 30px rgba(0,0,0,.5); }
.pcb.live { box-shadow: 0 0 0 2px rgba(90,220,150,.5), 0 12px 30px rgba(0,0,0,.5); }
.bimg { display: block; width: 100%; aspect-ratio: 3 / 2; }
.wires { position: absolute; left: 0; top: 0; width: 100%; height: 100%; pointer-events: none; }
.wires path { fill: none; stroke-width: 4; stroke-linecap: round; }
.tp { position: absolute; width: 44px; height: 44px; margin: -22px 0 0 -22px; display: flex; align-items: center; justify-content: center; cursor: pointer; z-index: 2; }
.tp i { width: 16px; height: 16px; border-radius: 50%; background: radial-gradient(circle at 35% 30%, #fff3c4, #d8a94e 60%, #8a6a1f); border: 2px solid #fff4d0; box-sizing: border-box; }
.tp b { position: absolute; top: 31px; font-size: 10px; color: #fff; background: rgba(6,30,18,.75); padding: 0 4px; border-radius: 4px; }
.tp.red i { box-shadow: 0 0 0 4px #ff4d4d; }
.tp.black i { box-shadow: 0 0 0 4px #11161d; }
.led { position: absolute; left: 56.9%; top: 54%; width: 26px; height: 26px; margin: -13px 0 0 -13px; border-radius: 50%; pointer-events: none; }
.led.on { background: rgba(255,90,90,.95); box-shadow: 0 0 26px 14px rgba(255,80,80,.75); }
.led.dim { background: rgba(255,90,90,.4); box-shadow: 0 0 10px 3px rgba(255,80,80,.3); }
.meter { padding: 12px; border-radius: 16px; background: linear-gradient(180deg, #f2b632, #d89614); color: #1a1f26; display: flex; flex-direction: column; gap: 10px; }
.meter.shake { animation: shake .4s; }
@keyframes shake { 20%, 60% { transform: translateX(-6px); } 40%, 80% { transform: translateX(6px); } }
.tip.again { font-weight: 700; text-decoration: underline; min-height: 44px; display: flex; align-items: center; cursor: pointer; }
.lcd { display: flex; align-items: baseline; justify-content: space-between; padding: 8px 14px; border-radius: 8px; background: #b9cdb0; box-shadow: inset 0 2px 8px rgba(0,0,0,.35); font-family: ui-monospace, Menlo, Consolas, monospace; }
.unit { font-size: 13px; } .num { font-size: 32px; font-weight: 700; letter-spacing: 1px; }
.knobs, .probes { display: flex; gap: 8px; }
.knob, .probe { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; font-size: 13px; background: #2a2f38; color: #cfd6e2; cursor: pointer; text-align: center; }
.knob.on { background: #0f766e; color: #fff; font-weight: 700; } .knob.pw.on { background: #b42318; }
.probe { border: 3px solid transparent; box-sizing: border-box; } .probe.r { background: #b42318; color: #fff; } .probe.k { background: #11161d; }
.probe.on { border-color: #fff; font-weight: 700; }
.tip { font-size: 12px; line-height: 1.5; }
.log, .diag { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.07); font-size: 13px; }
.lh, .dh { font-weight: 700; margin-bottom: 6px; } .dh + .chips { margin-bottom: 12px; }
.lr { display: flex; justify-content: space-between; line-height: 1.9; } .lr b { font-family: ui-monospace, Menlo, monospace; } .lr .bad { color: #ff9b8f; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { min-height: 40px; padding: 0 12px; display: flex; align-items: center; border-radius: 10px; border: 1px solid rgba(255,255,255,.28); font-size: 13px; cursor: pointer; }
.chip.on { background: #ffd166; border-color: #ffd166; color: #1a1f26; font-weight: 700; }
@media (prefers-reduced-motion: reduce) { .meter.shake { animation: none; } }
</style>
