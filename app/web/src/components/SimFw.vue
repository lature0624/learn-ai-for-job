<!-- M17-12b 固件調試（2026-12-13）：虛擬控制板上按鍵試運行，燈、波形、串口日誌實時變化；下方改引腳、消抖、狀態表和數值。
     按鍵每次都帶真實抖動（utils/simFw.js 逐毫秒運行，算法與後端判分一致）。作答中不顯示是否達標。 -->
<template>
  <div class="fw">
    <div class="view">
      <div class="top">
      <svg class="brd" viewBox="0 0 320 150">
        <rect x="2" y="2" width="316" height="146" rx="10" fill="#0f5a3c" stroke="#2f8f66" />
        <g fill="none" stroke="#d9b45b" stroke-width="2.4">
          <path :d="data.wire === 'gnd' ? 'M52 88 V128 H140' : 'M52 46 V20 H140'" /><path :d="data.wire === 'gnd' ? 'M52 46 V36 H128' : 'M52 88 V100 H128'" />
          <path d="M194 66 H226" /><path :d="ledLow ? 'M270 66 H296 V20 H200' : 'M270 66 H296 V128 H200'" />
        </g>
        <rect x="128" y="26" width="66" height="90" rx="4" fill="#15181d" />
        <circle cx="248" cy="66" :r="18 + 22 * lum" fill="#ffe27a" :opacity="lum * 0.5" /><circle cx="248" cy="66" r="16" fill="#4a4636" /><circle cx="248" cy="66" r="16" fill="#fff1b0" :opacity="lum" />
      </svg>
      <!-- uni-app 會把 SVG 裡的 text 換成自己的組件而不顯示，標籤用定位的 div -->
      <div v-for="l in labels" :key="l.s + l.x + l.y" :class="['lb', l.c]" :style="{ left: l.x / 3.2 + '%', top: l.y / 1.5 + '%' }">{{ l.s }}</div>
      <div :class="['key', { dn: pressed }]" data-op="key" @pointerdown.prevent="down" @contextmenu.prevent><span>按我</span></div>
      <div class="lit">{{ lum ? `灯亮 ${Math.round(lum * 100)}%` : '灯灭' }}</div>
      </div>
      <svg class="strip" viewBox="0 0 320 44" preserveAspectRatio="none"><path :d="live" fill="none" stroke="#5adc96" stroke-width="1.6" vector-effect="non-scaling-stroke" /></svg>
      <div class="log"><template v-if="data.log"><div v-for="(l, i) in log" :key="l.k" :style="{ opacity: 1 - i * 0.25 }">{{ l.s }}</div><div v-if="!log.length">串口：等待按键…</div></template><div v-else>串口坏了，没有日志，靠灯和波形判断。</div></div>
    </div>

    <div class="panel">
      <div class="dh">示波器：最短的一次按压（每格 {{ grid }} 毫秒，亮线每 5 格）</div>
      <svg class="scope" viewBox="0 0 340 90" preserveAspectRatio="none">
        <path v-for="i in Math.floor(total / grid)" :key="i" :d="`M${i * grid / total * 340} 0V90`" :stroke="i % 5 ? 'rgba(140,194,255,.38)' : 'rgba(140,194,255,.95)'" vector-effect="non-scaling-stroke" />
        <path :d="scopePath(data.cap, data.wire, 340, 90)" fill="none" stroke="#ffd166" stroke-width="2" vector-effect="non-scaling-stroke" />
      </svg>
      <div class="tip">{{ data.bounce ? `触点抖动时，电平最长保持 ${data.bounce} 毫秒；真正按住的部分只有 ${data.hold} 毫秒。` : '两头的窄脉冲是触点抖动，中间最宽的一段才是真正按住。数格子估出各有多长。' }}</div>
      <div v-if="data.bat" class="line"><span class="n">电池电压 <b>{{ volt.toFixed(1) }} V</b></span><div class="bt" data-op="v-" @click="volt = Math.max(2.6, r1(volt - 0.1))">− 0.1</div><div class="bt" data-op="v+" @click="volt = Math.min(4.2, r1(volt + 0.1))">＋ 0.1</div></div>
    </div>

    <div class="panel">
      <div class="dh">引脚和时间</div>
      <div class="line"><span class="n">按键内部电阻</span><div v-for="(n, k) in PULL_NAME" :key="k" :class="['bt', { on: ans.pull === k }]" :data-op="`pull-${k}`" @click="set('pull', k)">{{ n }}</div></div>
      <div class="line"><span class="n">读到什么算按下</span><div v-for="k in [0, 1]" :key="k" :class="['bt', { on: ans.act === k }]" :data-op="`act-${k}`" @click="set('act', k)">{{ k ? '高电平 1' : '低电平 0' }}</div></div>
      <div class="n">消抖时间（毫秒）：电平要连续稳定这么久才算数</div>
      <div class="grid"><div v-for="d in data.debs" :key="d" :class="['bt', { on: ans.deb === d }]" :data-op="`deb-${d}`" @click="set('deb', d)">{{ d }}</div></div>
      <template v-if="data.led"><div class="n">长按时间（毫秒）</div>
        <div class="grid g3"><div v-for="d in data.longs" :key="d" :class="['bt', { on: ans.long === d }]" :data-op="`long-${d}`" @click="set('long', d)">{{ d }}</div></div></template>
    </div>

    <div class="panel">
      <div class="dh">状态转移表</div>
      <div class="tip">点格子，选出在这种状态下收到操作后，灯要变成什么状态。</div>
      <div class="tb" :style="{ gridTemplateColumns: `52px repeat(${data.events.length}, 1fr)` }">
        <div class="th">现在</div><div v-for="e in data.events" :key="e" class="th">{{ EVENT_NAME[e] }}</div>
        <template v-for="(s, i) in data.states" :key="s">
          <div :class="['th', { now: view.state === i }]">{{ s }}</div>
          <div v-for="(e, j) in data.events" :key="e" :class="['bt', 's' + ans.table[i][j], { same: ans.table[i][j] === i }]" :data-op="`t${i}-${j}`" @click="cell(i, j)">{{ ans.table[i][j] === i ? '不变' : '→ ' + data.states[ans.table[i][j]] }}</div>
        </template>
      </div>
    </div>

    <div v-if="data.led" class="panel">
      <div class="dh">数值</div>
      <div class="tip">定时器一个周期 {{ data.led.top }} 拍，计数小于比较值时 LED 引脚输出高电平。灯的另一端接 {{ ledLow ? '3.3V，引脚输出低电平时灯才亮' : 'GND，引脚输出高电平时灯才亮' }}。</div>
      <div v-for="k in [0, 1]" :key="k" class="line"><span class="n">{{ data.states[k + 1] }}比较值</span><input class="in" type="number" :value="String(ans.cmp[k])" :disabled="locked" :data-op="`cmp-${k}`" :maxlength="5" @input="num($event, (v) => { ans.cmp[k] = v })" /></div>
      <template v-if="data.bat">
        <div class="tip">电池经 {{ data.bat.r1 }}k（上）和 {{ data.bat.r2 }}k（下）分压后接到 ADC。ADC 是 {{ data.bat.bits }} 位，{{ data.bat.vref }} V 对应 {{ data.bat.max }}。读数低于门限就关灯。</div>
        <div class="line"><span class="n">电量门限</span><input class="in" type="number" :value="String(ans.adc)" :disabled="locked" data-op="adc" :maxlength="5" @input="num($event, (v) => { ans.adc = v })" /></div>
      </template>
    </div>

    <div class="spec"><div class="dh">客户需求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="spec"><div class="dh">固件常识</div><div v-for="(s, i) in data.tips" :key="i" class="li">· {{ s }}</div></div>
    <div class="spec"><div class="dh">对应的程序</div><div class="code">{{ codeOf(data, ans) }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { EVENT_NAME, PULL_NAME, boot, bounceOf, brightness, codeOf, holdLack, scopePath, tick } from '../utils/simFw.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const r1 = (v) => Math.round(v * 10) / 10
const total = computed(() => props.data.cap.reduce((n, s) => n + s[1], 0))
const ledLow = computed(() => !!(props.data.led && props.data.led.low))
const labels = computed(() => {
  const g = props.data.wire === 'gnd'
  const end = (gnd, x) => ({ s: gnd ? 'GND' : '3.3V', x, y: gnd ? 128 : 20, c: gnd ? 'g' : 'v' })
  return [{ s: 'MCU', x: 161, y: 71, c: 'm' }, { s: 'KEY', x: 108, y: g ? 47 : 89, c: '' }, { s: 'LED', x: 209, y: 55, c: '' }, end(g, 140), end(!ledLow.value, 182)]
})
const grid = computed(() => (total.value > 120 ? 10 : 5)) // 每格毫秒
const volt = ref(3.9)
const pressed = ref(false)
const view = reactive({ state: 0 })
const log = ref([])
const live = ref('')
const lum = computed(() => brightness(props.data, props.ans, view.state))
const WIN = 2000 // 滾動波形顯示最近 2 秒
let core = boot()
let queue = []   // 待播放的抖動片段 [是否接通, 毫秒]
let contact = 0
let solid = 0    // 抖動過後已穩定按住的毫秒
let wave = []    // 電平變化 [時刻, 電平]
let last = 0
let raf = 0
let seq = 0

function run(now) {
  const ms = Math.min(100, Math.round(now - last))
  last = now
  for (let i = 0; i < ms; i++) {
    let on = contact
    if (queue.length) { on = queue[0][0]; if (--queue[0][1] <= 0) queue.shift() } else solid += contact
    const from = core.state
    const ev = tick(core, props.data, props.ans, on, volt.value)
    if (!wave.length || wave[wave.length - 1][1] !== core.raw) wave.push([core.t, core.raw])
    if (ev) {
      const s = props.data.states
      const what = ev === 'low' ? '电量低' : EVENT_NAME[ev]
      if (ev !== 'idle' || from !== core.state) log.value = [{ k: ++seq, s: `${(core.t / 1000).toFixed(2)}s ${what}：${s[from]} → ${s[core.state]}` }, ...log.value].slice(0, 3)
    }
  }
  while (wave.length > 1 && wave[1][0] < core.t - WIN) wave.shift()
  view.state = core.state
  let d = ''
  wave.forEach(([t, v], i) => {
    const x = (n) => (Math.max(0, n - core.t + WIN) / WIN * 320).toFixed(1)
    const y = v ? 6 : 38
    d += `${d ? 'L' : 'M'}${x(t)} ${y}L${x(i + 1 < wave.length ? wave[i + 1][0] : core.t)} ${y}`
  })
  live.value = d
  raf = requestAnimationFrame(run)
}

function down() {
  if (pressed.value) return
  pressed.value = true
  contact = 1
  solid = 0
  queue.push(...bounceOf(props.data, true))
  emit('fx', 'tap')
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function up() {
  window.removeEventListener('pointerup', up)
  window.removeEventListener('pointercancel', up)
  if (!pressed.value) return
  pressed.value = false
  // 點得很快時抖動會佔掉大半時間：補足到示波器那次的最短按壓，否則設置正確也會漏認
  const lack = holdLack(props.data, queue.length ? 0 : solid)
  if (lack) queue.push([1, lack])
  contact = 0
  queue.push(...bounceOf(props.data, false))
}
function set(k, v) { if (!props.locked) { props.ans[k] = v; emit('fx', 'tap') } }
function cell(i, j) { if (!props.locked) { props.ans.table[i][j] = (props.ans.table[i][j] + 1) % props.data.states.length; emit('fx', 'tap') } }
function num(ev, put) { if (!props.locked) put(Math.min(99999, Math.max(0, Math.round(Number(ev.detail ? ev.detail.value : ev.target.value)) || 0))) }

// 改引腳設置等於重新燒錄：從關燈狀態重新運行
watch(() => [props.ans.pull, props.ans.act, props.ans.deb, props.ans.long], () => { core = boot(); wave = []; log.value = [] })
onMounted(() => { last = performance.now(); raf = requestAnimationFrame(run) })
onBeforeUnmount(() => { cancelAnimationFrame(raf); up() })
</script>

<style scoped>
.fw { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.view { position: sticky; top: var(--window-top, 0px); z-index: 5; padding: 8px; border-radius: 14px; background: #0d1424; box-shadow: 0 10px 24px rgba(0,0,0,.45); }
.top { position: relative; max-width: 400px; margin: 0 auto; } .brd { display: block; width: 100%; }
.key { position: absolute; left: 16.25%; top: 44.7%; width: 48px; height: 48px; margin: -24px 0 0 -24px; border-radius: 50%; background: #c9ced6; border: 5px solid #5b636e; box-sizing: border-box; color: #1a1f26; font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; cursor: pointer; touch-action: none; user-select: none; -webkit-user-select: none; box-shadow: 0 4px 0 #343a42; }
.key.dn { transform: translateY(3px); box-shadow: 0 1px 0 #343a42; background: #ffd166; }
.lit { position: absolute; left: 77.5%; top: 70%; transform: translate(-50%, -50%); white-space: nowrap; font-size: 12px; color: #fff; }
.lb { position: absolute; transform: translate(-50%, -50%); font-size: 11px; line-height: 1.3; color: #fff; pointer-events: none; white-space: nowrap; } .lb.m { color: #9aa5b5; } .lb.g, .lb.v { padding: 1px 5px; border-radius: 4px; background: #1c3d63; font-weight: 700; } .lb.v { background: #8c2f22; }
.strip { display: block; width: 100%; height: 34px; margin-top: 6px; border-radius: 6px; background: #05080f; }
.log { height: 48px; margin-top: 6px; overflow: hidden; font: 12px/16px ui-monospace, Menlo, Consolas, monospace; color: #9fe8b8; }
.panel, .spec { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 10px; }
.spec { gap: 4px; } .dh { font-weight: 700; } .li { line-height: 1.7; color: #cfd8ea; } .tip { color: #cfd8ea; line-height: 1.6; }
.scope { display: block; width: 100%; height: 110px; border-radius: 8px; background: #05080f; }
.line { display: flex; align-items: center; gap: 8px; } .line .n { width: 96px; flex-shrink: 0; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; } .grid.g3 { grid-template-columns: repeat(3, 1fr); }
.bt { flex: 1; min-height: 42px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.14); cursor: pointer; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.tb { display: grid; gap: 8px; } .th { display: flex; align-items: center; justify-content: center; border-radius: 8px; color: #cfd8ea; } .th.now { background: rgba(90,220,150,.28); color: #fff; font-weight: 700; }
.tb .bt { background: rgba(140,194,255,.28); } .tb .bt.same { background: rgba(255,255,255,.1); color: #cfd8ea; }
.in { flex: 1; height: 42px; padding: 0 12px; border-radius: 10px; background: #fff; color: #1a1f26; font-size: 16px; box-sizing: border-box; }
.code { white-space: pre-wrap; word-break: break-all; font: 12px/1.7 ui-monospace, Menlo, Consolas, monospace; color: #9fe8b8; }
</style>
