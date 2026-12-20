<!-- M17-12b 電機調參（C1-4，2026-12-14）：① 上電檢查：算每圈計數、點動看方向、定輸出上限；② 調 P、I、D，運行三個角度看手臂和曲線，空載帶載都要試；
     ③ 軟限位、斷線停機、急停（可以試按）。作答中只給讀數不判對錯；入門關只有 ②；高手關不給讀數，還會被推一下。 -->
<template>
  <div class="motor">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 上电检查', '② 调参数', '③ 安全']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <div class="view">
      <svg viewBox="0 0 320 190">
        <path d="M60 150A100 100 0 0 1 260 150" fill="none" stroke="rgba(255,255,255,.16)" stroke-width="1.5" transform="translate(-30 -10)" />
        <g v-for="d in ticks" :key="d" :transform="`rotate(${-d} 130 140)`"><path :d="d % 30 ? 'M226 140H232' : 'M222 140H232'" stroke="rgba(255,255,255,.5)" stroke-width="1.5" /></g>
        <g v-for="d in data.stops" :key="`s${d}`" :transform="`rotate(${-d} 130 140)`"><rect x="198" y="136" width="18" height="8" rx="2" fill="#ff7b7b" /></g>
        <g v-if="step === 1" :transform="`rotate(${-goalNow} 130 140)`"><path d="M130 140H232" stroke="#ffd166" stroke-width="1.5" stroke-dasharray="4 4" /></g>
        <rect x="96" y="150" width="68" height="34" rx="6" fill="#3a465e" /><rect x="80" y="180" width="100" height="8" rx="3" fill="#56647f" />
        <g :transform="`rotate(${-angle} 130 140)`">
          <rect x="130" y="131" width="78" height="18" rx="9" fill="#38bdf8" /><rect x="130" y="131" width="78" height="7" rx="3.5" fill="rgba(255,255,255,.28)" />
          <path d="M204 133l14 -7v5l-9 5zM204 147l14 7v-5l-9 -5z" fill="#cfd8ea" />
          <rect v-if="load" x="212" y="129" width="22" height="22" rx="3" fill="#ffb454" />
        </g>
        <circle cx="130" cy="140" r="17" fill="#22304d" stroke="#9fb0cc" stroke-width="3" /><circle cx="130" cy="140" r="5" fill="#9fb0cc" />
      </svg>
      <div v-for="d in [0, 45, 90]" :key="`t${d}`" class="deg" :style="{ left: `${(130 + 112 * Math.cos(d * Math.PI / 180)) / 3.2}%`, top: `${(140 - 112 * Math.sin(d * Math.PI / 180)) / 1.9}%` }">{{ d }}°</div>
      <div class="rd"><b data-op="deg">{{ Math.abs(angle) < .05 ? '0.0' : angle.toFixed(1) }}°</b><span>量角器上的角度</span><template v-if="step === 1 && res"><b class="p">{{ readNow.toFixed(1) }}°</b><span>程序读到的角度</span></template></div>
      <div v-if="note" :class="['note', { bad: noteBad }]" data-op="note">{{ note }}</div>
    </div>

    <template v-if="step === 0">
      <div class="panel">
        <div class="dh">编码器每圈计数</div>
        <div class="li">编码器装在电机尾部，电机转一圈是 {{ data.enc.lines }} 线，程序按 4 倍频计数。电机经 1:{{ data.enc.ratio }} 减速箱{{ data.enc.belt > 1 ? `，再经 1:${data.enc.belt} 同步带` : '' }}带动手臂。手臂转一整圈，程序会数到多少？</div>
        <input class="in" type="number" :value="ans.count ? String(ans.count) : ''" :disabled="locked" data-op="count" :maxlength="6" placeholder="计数" @input="count" />
      </div>
      <div class="panel">
        <div class="dh">编码器方向</div>
        <div class="li">手臂往上抬，程序里的角度应该增加。先点动一下，看计数是增加还是减少。</div>
        <div class="bt big" data-op="jog" @click="doJog">点动：输出 25%，0.35 秒</div>
        <div v-if="jogged" class="sum" data-op="jogged">手臂往上抬了 <b>{{ jogged.deg.toFixed(1) }}°</b>，编码器计数变化 <b>{{ jogged.count > 0 ? '+' : '' }}{{ jogged.count }}</b></div>
        <div class="two"><div v-for="x in [[1, '保持原样'], [-1, '把方向反过来']]" :key="x[0]" :class="['op', { on: ans.dir === x[0] }]" :data-op="`dir-${x[0]}`" @click="set('dir', x[0])">{{ x[1] }}</div></div>
      </div>
      <div class="panel">
        <div class="dh">输出上限</div>
        <div class="li">满输出又被卡住时，电机电流是 {{ data.amp.stall }} A，和输出成正比。驱动和电机最多承受 {{ data.amp.max }} A。上限太低会没力气，太高会烧驱动。</div>
        <div class="five"><div v-for="v in data.lims" :key="v" :class="['bt', { on: ans.lim === v }]" :data-op="`lim-${v}`" @click="set('lim', v)">{{ v }}%</div></div>
      </div>
    </template>

    <template v-if="step === 1">
      <div class="panel">
        <div v-if="data.loads > 1" class="two"><div v-for="(n, i) in ['空载', data.load]" :key="n" :class="['op', { on: load === i }]" :data-op="`load-${i}`" @click="pickLoad(i)">{{ n }}</div></div>
        <div :class="['bt', 'big', { dim: !can }]" data-op="run" @click="start">{{ !can ? '先填好计数、选好方向' : playing ? '跳到结尾' : '运行三个角度' }}</div>
        <MotorCurve :targets="data.targets" :hold="HOLD_SEC" :sec="totalSec(data)" :total="total" :push="data.back ? PUSH_SEC : null" :lines="lines" />
        <div class="dh sm">电机输出（上下限 ±{{ cfg.lim }}%）</div>
        <svg class="out" viewBox="0 0 320 50" preserveAspectRatio="none"><path d="M0 25H320" stroke="rgba(255,255,255,.2)" vector-effect="non-scaling-stroke" /><path v-if="res" :d="pathOf(uShown, -cfg.lim, cfg.lim, res.uu.length, 320, 50)" fill="none" stroke="#5adc96" stroke-width="1.5" vector-effect="non-scaling-stroke" /></svg>
        <div v-if="!hard && res && !playing" class="mt" data-op="metrics"><div v-for="x in metrics" :key="x[0]"><span>{{ x[0] }}</span><b>{{ x[1] }}</b></div></div>
        <div v-if="hard" class="li">这一关不给读数，要自己从曲线上看。</div>
      </div>
      <div class="panel">
        <div v-for="k in KNOBS" :key="k.id" class="knob">
          <div class="kn"><b>{{ k.name }}</b><span>{{ k.tip }}</span><em :data-op="`val-${k.id}`">{{ ans[k.id] }}</em></div>
          <div class="kb"><div v-for="s in [-10, -1, 1, 10]" :key="s" class="bt" :data-op="`${k.id}${s > 0 ? '+' : ''}${s}`" @click="turn(k.id, s)">{{ s > 0 ? '+' : '−' }}{{ +(Math.abs(s) * data.range[k.id][2]).toFixed(2) }}</div></div>
          <div class="bar"><i :style="{ width: `${(ans[k.id] / data.range[k.id][1]) * 100}%` }"></i></div>
        </div>
        <div :class="['bt', 'big', { dim: !can }]" data-op="run2" @click="start">{{ !can ? '先填好计数、选好方向' : playing ? '跳到结尾' : '用这组参数运行' }}</div>
      </div>
      <div v-if="tries.length" class="panel">
        <div class="dh">试过的参数</div>
        <div class="li">点一行可以换回那组参数。</div>
        <div v-for="t in tries" :key="t.k" class="try" :data-op="`try-${t.k}`" @click="back(t)"><b>P {{ t.kp }}　I {{ t.ki }}　D {{ t.kd }}</b><span>{{ t.text }}</span></div>
      </div>
    </template>

    <template v-if="step === 2">
      <div class="panel"><div class="dh">软限位</div><div class="li">程序只允许手臂在这个范围里走。红色是机械挡块，在 {{ data.stops[0] }}° 和 {{ data.stops[1] }}°。</div><div class="two"><div v-for="x in data.soft" :key="x.id" :class="['op', { on: ans.soft === x.id }]" :data-op="x.id" @click="set('soft', x.id)">{{ x.lo }}° 到 {{ x.hi }}°</div></div></div>
      <div class="panel"><div class="dh">断线停机</div><div class="li">多久没收到上位机的指令，就自动停下？</div><div class="two"><div v-for="x in data.wd" :key="x" :class="['op', { on: ans.wd === x }]" :data-op="`wd-${x}`" @click="set('wd', x)">{{ x ? `${x} 毫秒` : '不设' }}</div></div></div>
      <div class="panel"><div class="dh">按下急停后怎么做</div><div v-for="x in data.stop" :key="x.id" :class="['op', { on: ans.stop === x.id }]" :data-op="x.id" @click="set('stop', x.id)">{{ x.text }}</div><div :class="['bt', 'red', { dim: !ans.stop }]" data-op="estop" @click="doStop">按一下急停试试</div></div>
    </template>

    <div class="panel"><div class="dh">客户要求 · {{ data.name }}</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">调参常识</div><div v-for="s in TIPS" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import MotorCurve from './MotorCurve.vue'
import { HOLD_SEC, PUSH_SEC, cfgOf, estop, jog, measure, pathOf, ready, run, show, stepVal, thin, totalSec } from '../utils/simMotor.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const THIN = 8 // 曲線每 8 步取一點（20 毫秒）
const KNOBS = [{ id: 'kp', name: 'P', tip: '离目标越远，推得越用力' }, { id: 'ki', name: 'I', tip: '还差一点时，慢慢补上' }, { id: 'kd', name: 'D', tip: '动得越快，刹得越重' }]
const TIPS = ['先加 P，让手臂走得快；开始来回摆，就加 D 把它刹住', '停稳后还差一点点，是重力在往下拉，要加 I', '三个值都不是越大越好：太大会发抖，还会发热',
  '每台电机和驱动都不一样，别人的参数不能照搬', '离目标 10° 以内 I 才开始起作用，免得一路累积冲过头', '真机第一次运行要低速、空载，手放在急停上，人离开手臂能碰到的范围']
const full = computed(() => props.data.edit.includes('enc'))
const hard = computed(() => props.data.level === 3)
const step = ref(full.value ? 0 : 1)
const load = ref(0)
const angle = ref(0)
const at = ref(0)          // 播放到第幾步
const playing = ref(false)
const res = ref(null)
const prev = ref([])       // 上一次的曲線，淡色對照
const tries = ref([])
const jogged = ref(null)
const note = ref('')
const noteBad = ref(false)
const cfg = computed(() => cfgOf(props.data, props.ans))
const can = computed(() => ready(cfg.value))
const total = computed(() => Math.ceil((totalSec(props.data) * 400) / THIN))
const goalNow = computed(() => props.data.targets[Math.min(2, Math.floor(at.value / 400 / HOLD_SEC))])
const readNow = computed(() => (res.value ? res.value.read[Math.min(res.value.read.length - 1, Math.floor(at.value / 2))] : 0))
const upto = (list, n) => list.slice(0, Math.floor(at.value / n) + 1)
const uShown = computed(() => upto(res.value.uu, 4))
const lines = computed(() => {
  const out = []
  if (prev.value.length) out.push({ pts: prev.value, color: '#7f8ba3', thin: true, name: '上一次' })
  if (res.value) {
    if (full.value) out.push({ pts: upto(res.value.rr, THIN), color: '#c084fc', thin: true, dash: true, name: '程序读到的' })
    out.push({ pts: upto(res.value.pts, THIN), color: '#38bdf8', name: '真实角度' })
  }
  return out
})
const metrics = computed(() => { const m = res.value.m; return [['冲过头', show(m.over, '°')], ['到位时间', show(m.settle, ' 秒', 2)], ['停稳误差', show(m.err, '°', 2)], ['输出抖动', show(m.jit, '%', 0)]] })
let raf = 0
let seq = 0

function play(len, frame, done) {
  cancelAnimationFrame(raf)
  const t0 = performance.now()
  const loop = (now) => {
    const k = Math.max(0, Math.floor((now - t0) / 1000 * 400))
    if (k >= len - 1) { frame(len - 1); done(); return }
    frame(k)
    raf = requestAnimationFrame(loop)
  }
  raf = requestAnimationFrame(loop)
}
function halt() { cancelAnimationFrame(raf); playing.value = false; note.value = ''; noteBad.value = false }
function clear() { halt(); res.value = null; at.value = 0; angle.value = 0 }
function go(i) { clear(); prev.value = []; step.value = i; emit('fx', 'tap') }
function pickLoad(i) { clear(); prev.value = []; load.value = i; emit('fx', 'tap') }

function finish() {
  const r = res.value
  cancelAnimationFrame(raf)
  playing.value = false
  at.value = r.th.length - 1
  angle.value = r.th[at.value]
  if (r.hit >= 0) { note.value = '撞到挡块，已断电保护'; noteBad.value = true }
  const { kp, ki, kd } = r.used
  const m = r.m
  const text = `${load.value ? '带载' : '空载'}　${r.hit >= 0 ? '撞到挡块' : hard.value ? '' : `冲 ${show(m.over, '°')}，到位 ${show(m.settle, ' 秒', 2)}，差 ${show(m.err, '°', 2)}，抖 ${show(m.jit, '%', 0)}`}`
  tries.value = [{ k: ++seq, kp, ki, kd, text }, ...tries.value].slice(0, 5)
  emit('fx', r.hit >= 0 ? 'warn' : 'tap')
}
function start() {
  if (!can.value) return
  if (playing.value) { finish(); return }
  halt()
  if (res.value) prev.value = res.value.pts
  const r = run(props.data, cfg.value, load.value)
  res.value = { ...r, m: measure(props.data, r), pts: thin(r.th, THIN), rr: thin(r.read, THIN / 2), uu: thin(r.u, 2), used: { kp: props.ans.kp, ki: props.ans.ki, kd: props.ans.kd } }
  playing.value = true
  emit('fx', 'tap')
  play(r.th.length, (k) => {
    at.value = k
    angle.value = r.th[k]
    if (r.hit >= 0 && k >= r.hit) { note.value = '撞到挡块，已断电保护'; noteBad.value = true }
  }, finish)
}
function doJog() {
  const r = jog(props.data)
  halt()
  jogged.value = null
  emit('fx', 'tap')
  play(r.th.length, (k) => { angle.value = r.th[k] }, () => { jogged.value = r })
}
function doStop() {
  const x = props.data.stop.find((s) => s.id === props.ans.stop)
  if (!x) return
  const r = estop(props.data, x.act)
  halt()
  emit('fx', 'tap')
  play(r.th.length, (k) => { angle.value = r.th[k] }, () => { note.value = r.live ? '电机还通着电' : '电机已断电' })
}
function set(k, v) { if (!props.locked) { props.ans[k] = v; emit('fx', 'tap') } }
function turn(k, n) { set(k, stepVal(props.ans[k], n * props.data.range[k][2], props.data.range[k])) }
function back(t) { if (!props.locked) { Object.assign(props.ans, { kp: t.kp, ki: t.ki, kd: t.kd }); emit('fx', 'tap') } }
function count(ev) { if (!props.locked) props.ans.count = Math.min(999999, Math.max(0, Math.round(Number(ev.detail ? ev.detail.value : ev.target.value)) || 0)) }
const ticks = computed(() => { const out = []; for (let d = Math.ceil(props.data.stops[0] / 15) * 15; d <= props.data.stops[1]; d += 15) out.push(d); return out })
onBeforeUnmount(() => cancelAnimationFrame(raf))
</script>

<style scoped>
.motor { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; white-space: nowrap; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.view { position: relative; border-radius: 14px; background: #0d1424; overflow: hidden; } .view svg { display: block; width: 100%; max-height: 260px; }
.view .deg { position: absolute; transform: translate(-50%, -50%); font-size: 12px; color: #cfd8ea; } @media (min-width: 440px) { .view { max-width: 438px; width: 100%; margin: 0 auto; } }
.rd { line-height: 1.35; position: absolute; right: 10px; top: 8px; text-align: right; display: flex; flex-direction: column; } .rd b { font-size: 20px; color: #38bdf8; font-variant-numeric: tabular-nums; } .rd b.p { margin-top: 6px; font-size: 16px; color: #d0a5ff; } .rd span { font-size: 12px; color: #b9c6de; }
.note { position: absolute; left: 10px; top: 10px; padding: 4px 10px; border-radius: 8px; background: #38bdf8; color: #06121f; font-size: 13px; font-weight: 700; } .note.bad { background: #ff7b7b; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .dh.sm { font-size: 13px; font-weight: 400; } .li { line-height: 1.7; color: #cfd8ea; }
.bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.on, .bt.big { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.big { font-size: 15px; } .bt.red { background: #e5484d; color: #fff; font-weight: 700; font-size: 15px; } .bt.dim { opacity: .5; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); font-weight: 700; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .five { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; }
.in { width: 140px; height: 44px; padding: 0 12px; box-sizing: border-box; border-radius: 10px; background: #fff; color: #1a1f26; font-size: 16px; }
.sum { font-size: 14px; line-height: 1.7; } .sum b { color: #ffd166; }
.out { display: block; width: 100%; height: 50px; border-radius: 8px; background: #05080f; }
.mt { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; text-align: center; } .mt div { padding: 6px 2px; border-radius: 8px; background: rgba(255,255,255,.1); } .mt span { display: block; font-size: 12px; color: #b9c6de; } .mt b { font-size: 14px; }
.knob { display: flex; flex-direction: column; gap: 6px; } .knob + .knob { margin-top: 8px; } .kn { display: flex; align-items: baseline; gap: 10px; } .kn b { font-size: 18px; } .kn span { flex: 1; color: #cfd8ea; } .kn em { font-style: normal; font-size: 20px; font-weight: 700; color: #ffd166; font-variant-numeric: tabular-nums; }
.kb { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; } .bar { height: 4px; border-radius: 2px; background: rgba(255,255,255,.14); } .bar i { display: block; height: 100%; border-radius: 2px; background: #ffd166; }
.try { min-height: 44px; padding: 6px 10px; box-sizing: border-box; border-radius: 8px; background: rgba(255,255,255,.08); line-height: 1.5; cursor: pointer; } .try b { display: block; font-size: 14px; } .try span { font-size: 12px; color: #b9c6de; }
</style>
