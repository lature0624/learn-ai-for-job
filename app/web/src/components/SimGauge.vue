<!-- M17-12b 零件檢測台（C1-3，2026-12-14）：① 稱重：挑兩段穩定讀數校準，調濾波；② 標定：兩條線對準標準條；③ 識別：選光線、門檻、缺口上限，和卡尺對照；
     ④ 跑一批：機器先判，拿不準的用卡尺複核（次數有限，量測走服務端）。入門關只有 ③；高手關不顯示誤差和對錯。 -->
<template>
  <div class="gauge">
    <div v-if="all" class="tabs"><div v-for="(n, i) in names" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="at === 'scale'">
      <div class="panel">
        <div class="dh">两点校准</div>
        <div class="li">先空着秤，再放上 {{ data.cal }} 克砝码。各挑一段稳定的读数，程序就会换算成克。</div>
        <div ref="logBox" class="ch" data-op="log" @pointerdown.prevent="drag">
          <svg viewBox="0 0 420 150" preserveAspectRatio="none"><path :d="logPath" fill="none" stroke="#8fd3ff" stroke-width="1.2" vector-effect="non-scaling-stroke" /></svg>
          <div v-for="i in [0, 1]" :key="i" :class="['seg', `s${i}`, { cur: which === i }]" :data-op="`win-${i}`" :style="{ left: `${(ans.win[i] / 420) * 100}%`, width: `${(60 / 420) * 100}%` }"><span>{{ i ? '砝码' : '空载' }}</span></div>
        </div>
        <div class="two"><div v-for="i in [0, 1]" :key="i" :class="['op', { on: which === i }]" :data-op="`which-${i}`" @click="which = i">{{ i ? `放 ${data.cal} 克` : '空载' }}：{{ cal[i].toFixed(0) }}</div></div>
        <div class="four"><div v-for="n in [-20, -5, 5, 20]" :key="n" class="bt" :data-op="`win${n}`" @click="moveWin(n)">{{ n < 0 ? '←' : '→' }} {{ Math.abs(n) }}</div></div>
        <div class="li">点图上的位置，或按箭头，移动选中的那一段。</div>
      </div>
      <div class="panel">
        <div class="dh">试称</div>
        <div class="three"><div v-for="(x, i) in data.tests" :key="i" :class="['op', { on: ti === i }]" :data-op="`test-${i}`" @click="ti = i">{{ x.w }} 克</div></div>
        <div class="ch"><svg viewBox="0 0 320 150" preserveAspectRatio="none">
          <path v-for="n in 6" :key="n" :d="`M${((n * 10) / 63) * 320} 0V150`" stroke="rgba(255,255,255,.14)" vector-effect="non-scaling-stroke" />
          <path :d="raw" fill="none" stroke="#7f8ba3" stroke-width="1.2" vector-effect="non-scaling-stroke" /><path :d="flt" fill="none" stroke="#ffd166" stroke-width="2.4" vector-effect="non-scaling-stroke" /></svg></div>
        <div class="lg"><span><i style="background: #7f8ba3"></i>原始读数</span><span><i style="background: #ffd166"></i>滤波后</span><span>竖线每 10 个读数一条</span></div>
        <div class="nums" data-op="tests"><div v-for="(g, i) in grams" :key="i"><span>{{ data.tests[i].w }} 克砝码</span><b>{{ g.toFixed(2) }}</b><em v-if="!hard" :class="{ bad: Math.abs(g - data.tests[i].w) > data.werr }">差 {{ (g - data.tests[i].w).toFixed(2) }}</em></div></div>
        <div class="dh">中值滤波</div>
        <div class="four"><div v-for="m in data.meds" :key="m" :class="['bt', { on: ans.med === m }]" :data-op="`med-${m}`" @click="set('med', m)">{{ m === 1 ? '不用' : `${m} 个` }}</div></div>
        <div class="dh">再平均最近几个 <b class="v" data-op="avg">{{ ans.avg }}</b></div>
        <div class="four"><div v-for="n in [-5, -1, 1, 5]" :key="n" class="bt" :data-op="`avg${n}`" @click="set('avg', clamp(ans.avg + n, data.avg))">{{ n > 0 ? '+' : '−' }}{{ Math.abs(n) }}</div></div>
        <div class="li">零件过秤时，取最后一刻的值当重量。</div>
      </div>
    </template>

    <template v-if="at === 'ruler'">
      <div class="panel">
        <div class="dh">选标准条的照片</div>
        <div class="li">标准条长 {{ data.bar }} 毫米。三张照片是同一根，拍法不一样。</div>
        <div v-for="x in data.plates" :key="x.id" :class="['op', { on: ans.plate === x.id }]" :data-op="x.id" @click="set('plate', x.id)">{{ x.text }}</div>
      </div>
      <div v-if="plate" class="panel">
        <div ref="barBox" class="bar" data-op="bar" @pointerdown.prevent="dragLine">
          <div :class="['rod', { tilt: plate.tilt }]" :style="{ left: `${(plate.x[0] / W) * 100}%`, width: `${((plate.x[1] - plate.x[0]) / W) * 100}%` }"><i v-for="n in data.bar / 5 - 1" :key="n" :style="{ left: `${(n / (data.bar / 5)) * 100}%` }"></i></div>
          <div v-for="i in [0, 1]" :key="i" :class="['ln', { cur: end === i }]" :data-op="`line-${i}`" :style="{ left: `${(ans.ln[i] / W) * 100}%` }"></div>
        </div>
        <div class="two"><div v-for="i in [0, 1]" :key="i" :class="['op', { on: end === i }]" :data-op="`end-${i}`" @click="end = i">{{ i ? '右线' : '左线' }}：{{ ans.ln[i] }}</div></div>
        <div class="four"><div v-for="n in [-2, -0.5, 0.5, 2]" :key="n" class="bt" :data-op="`ln${n}`" @click="moveLine(n)">{{ n < 0 ? '←' : '→' }} {{ Math.abs(n) }}</div></div>
        <div class="li" data-op="scale">两条线相距 {{ (ans.ln[1] - ans.ln[0]).toFixed(1) }} 像素，每像素 {{ scaleOf(data, ans).toFixed(3) }} 毫米。</div>
      </div>
    </template>

    <template v-if="at === 'see'">
      <div class="panel top">
        <div class="pair"><div><b>相机拍到的</b><PartPic :size="data.size" :px="px(cur.i)" /></div><div><b>机器认出的零件</b><PartPic :size="data.size" :mask="m(cur.i)" /></div></div>
        <div class="li">{{ note || (ans.light ? '亮黄是零件，暗黄是补上的孔，灰色是别的东西。' : '先选一种光线，才看得到照片。') }}</div>
        <div v-if="retry" class="bt" data-op="retry" @click="load">再试一次</div>
        <template v-if="hist"><div class="hs"><i v-for="(v, i) in hist" :key="i" :style="{ height: `${v * 100}%` }"></i><u :style="{ left: `${(ans.thr / 256) * 100}%` }"></u></div><div class="xs"><span>暗</span><span>照片里各种亮度有多少，竖线是门槛</span><span>亮</span></div></template>
      </div>
      <div class="panel">
        <div class="dh">光线</div>
        <div class="li">{{ data.name }}，{{ data.belt }}。</div>
        <div v-for="x in data.lights" :key="x[0]" :class="['op', { on: ans.light === x[0] }]" :data-op="`light-${x[0]}`" @click="set('light', x[0])"><div><b>{{ x[1] }}</b><span>{{ x[2] }}</span></div></div>
        <div class="dh">哪一边是零件</div>
        <div class="two"><div v-for="x in [[0, '亮的是零件'], [1, '暗的是零件']]" :key="x[0]" :class="['op', { on: ans.dark === x[0] }]" :data-op="`dark-${x[0]}`" @click="set('dark', x[0])">{{ x[1] }}</div></div>
        <div class="dh">亮度门槛 <b class="v" data-op="thr">{{ ans.thr }}</b></div>
        <div class="four"><div v-for="n in [-20, -4, 4, 20]" :key="n" class="bt" :data-op="`thr${n}`" @click="set('thr', clamp(ans.thr + n, data.thr))">{{ n > 0 ? '+' : '−' }}{{ Math.abs(n) }}</div></div>
        <div class="dh">缺口上限 <b class="v" data-op="notch">{{ ans.notch }}%</b></div>
        <div class="two"><div v-for="n in [-5, 5]" :key="n" class="bt" :data-op="`notch${n}`" @click="set('notch', clamp(ans.notch + n, data.notches))">{{ n > 0 ? '+' : '−' }}5</div></div>
        <div class="li">机器量边缘最凹的地方，深过半径的这个比例就判缺口。小毛边也会有一点读数。</div>
      </div>
      <div class="panel">
        <div class="dh">卡尺量过的试样<em v-if="!hard && ready" data-op="tally">{{ good }} / {{ data.samples.length }} 个对上</em></div>
        <div class="grid" data-op="samples">
          <div v-for="(x, i) in data.samples" :key="x.i" :class="['cl', { cur: si === i, bad: !hard && ready && !cmp[i].ok }]" :data-op="`smp-${i}`" @click="si = i">
            <PartPic :size="data.size" :px="px(x.i)" />
            <span>卡尺 {{ x.dia.toFixed(2) }}</span><span>机器 {{ txt(smp[i].dia, 2) }}</span><span>缺口 {{ x.cut }}%</span><span>机器 {{ txt(smp[i].notch, 0, '%') }}</span>
          </div>
        </div>
        <div class="li">点小图可以放到上面看。{{ hard ? '这一关不标出对错，自己逐个对。' : '红框是和卡尺对不上的。' }}</div>
      </div>
    </template>

    <template v-if="at === 'run'">
      <div class="panel">
        <div v-if="lack" class="note" data-op="lack">{{ lack }}</div>
        <div v-else class="bt big" data-op="run" @click="run">{{ shown && shown < data.batch.length ? '正在过零件…' : shown ? '再跑一次' : `放 ${data.batch.length} 个零件过去` }}</div>
        <div class="li" data-op="left">还能用卡尺复核 {{ data.hand - done.length }} 个。把次数留给贴近界限的零件。</div>
      </div>
      <template v-if="shown && !lack">
        <div v-if="pick >= 0" class="panel" data-op="one">
          <div class="dh">{{ pick + 1 }} 号零件</div>
          <div class="pair"><div><PartPic :size="data.size" :px="px(data.batch[pick].i)" /></div><div class="kv"><div>直径 {{ txt(out[pick].dia, 2, ' 毫米') }}</div><div>重量 {{ txt(out[pick].w, 2, ' 克') }}</div><div>缺口 {{ txt(out[pick].notch, 0, '%') }}</div><div>机器：{{ out[pick].why.length ? `不良（${out[pick].why.join('、')}）` : '良品' }}</div></div></div>
          <template v-if="got(pick)">
            <div class="li hi" data-op="caliper">卡尺 {{ got(pick).dia.toFixed(2) }} 毫米，天平 {{ got(pick).w.toFixed(2) }} 克，{{ got(pick).cut ? `缺口深 ${got(pick).cut}%` : '边缘完好' }}</div>
            <div class="two"><div v-for="x in [['ok', '判良品'], ['ng', '判不良']]" :key="x[0]" :class="['op', { on: ans.hand[pick] === x[0] }]" :data-op="`hand-${x[0]}`" @click="decide(x[0])">{{ x[1] }}</div></div>
          </template>
          <div v-else-if="done.length < data.hand" class="bt" data-op="measure" @click="hand">{{ busy ? '正在量…' : '用卡尺复核' }}</div>
          <div v-else class="li">复核次数用完了，只能按机器的结果。</div>
          <div v-if="err" class="note">{{ err }}</div>
        </div>
        <div class="panel">
          <div class="dh">这一批的结果<em>收下 {{ take.filter(Boolean).length }}，挑出 {{ take.filter((x) => !x).length }}</em></div>
          <div class="rows" data-op="batch">
            <div v-for="(r, n) in out.slice(0, shown)" :key="n" :class="['rw', { cur: pick === n, ng: !take[n] }]" :data-op="`part-${n}`" @click="pick = n; emit('fx', 'tap')">
              <div class="th"><PartPic :size="data.size" :px="px(data.batch[n].i)" /></div>
              <div class="tx"><b>{{ n + 1 }} 号</b><span>{{ txt(r.dia, 2, ' 毫米') }}，{{ txt(r.w, 2, ' 克') }}，缺口 {{ txt(r.notch, 0, '%') }}</span></div>
              <div class="vd">{{ take[n] ? '良品' : '不良' }}<em>{{ ans.hand[n] ? '人工' : r.why.join('、') }}</em></div>
            </div>
          </div>
          <div class="li">点一个零件，可以放大看，也可以用卡尺复核。</div>
        </div>
        <div class="panel"><div class="dh">以后怎么保证一直准</div><div v-for="x in data.keep" :key="x.id" :class="['op', { on: ans.keep === x.id }]" :data-op="x.id" @click="set('keep', x.id)">{{ x.text }}</div></div>
      </template>
    </template>

    <div class="panel"><div class="dh">客户要求 · {{ data.name }}</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">检测常识</div><div v-for="s in TIPS[all ? 1 : 0]" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import PartPic from './PartPic.vue'
import { call } from '../utils/session.js'
import { calib, compare, filterAt, full, histOf, judge, measureOf, pathOf, photoOf, rangeOf, scaleOf, toGram, weightOf } from '../utils/simGauge.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, acts: { type: Array, default: () => [] }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const SEE = ['先换光线，再调门槛：零件和皮带分不开时，怎么调门槛都不准', '门槛放在两堆亮度中间，光线稍有变化也不怕']
const TIPS = [SEE, ['偶尔跳一下的读数，用中值挡掉；来回晃的读数，平均的个数取晃动周期的整数倍', '平均的个数太多，会把零件还没放稳的读数也算进去', '标准条要和零件放在同一高度', ...SEE, '机器量的总有误差，离界限越近越靠不住']]
const NAMES = { scale: '① 称重', ruler: '② 标定', see: '③ 识别', run: '④ 跑一批' }
const all = computed(() => full(props.data))
const hard = computed(() => props.data.level === 3)
const names = computed(() => props.data.edit.map((k) => NAMES[k]))
const step = ref(0)
const at = computed(() => props.data.edit[step.value])
const W = props.data.size[0]
const which = ref(0)      // 正在移動哪一段讀數
const end = ref(0)        // 正在移動哪條線
const ti = ref(1)
const si = ref(0)
const pick = ref(-1)
const shown = ref(0)      // 已經過了幾個零件
const busy = ref(false)
const err = ref('')
const note = ref('')
const retry = ref(false)
const logBox = ref(null)
const barBox = ref(null)
const text = shallowRef({})  // 光線 → 整串照片
const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v))
const txt = (v, n, u = '') => (v === null ? '—' : `${v.toFixed(n)}${u}`)
let timer = 0
let alive = true

function go(i) { step.value = i; err.value = ''; emit('fx', 'tap') }
function set(k, v) { if (!props.locked) { props.ans[k] = v; emit('fx', 'tap') } }

// ---- 稱重 ----
const cal = computed(() => calib(props.data, props.ans))
const logPath = computed(() => pathOf(props.data.log, ...rangeOf(props.data.log), 420, 150))
const sig = computed(() => props.data.tests[ti.value].sig)
const span = computed(() => rangeOf(sig.value))
const raw = computed(() => pathOf(sig.value, ...span.value, 320, 150))
const flt = computed(() => pathOf(sig.value.map((_, i) => filterAt(sig.value, props.ans.med, props.ans.avg, i)), ...span.value, 320, 150))
const grams = computed(() => props.data.tests.map((x) => toGram(props.data, props.ans, filterAt(x.sig, props.ans.med, props.ans.avg, x.sig.length - 1))))
function putWin(v) { const w = [...props.ans.win]; w[which.value] = clamp(Math.round(v / 5) * 5, [0, 360]); if (!props.locked) props.ans.win = w }
function moveWin(n) { putWin(props.ans.win[which.value] + n); emit('fx', 'tap') }

/** 按住後跟著手指移動；fn 收到橫向位置 0～1。 */
let off = null
function follow(e, box, fn) {
  const r = box.getBoundingClientRect(), mv = (x) => fn(clamp((x.clientX - r.left) / r.width, [0, 1]))
  if (off) off()
  off = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', off); window.removeEventListener('pointercancel', off); off = null }
  window.addEventListener('pointermove', mv)
  window.addEventListener('pointerup', off)
  window.addEventListener('pointercancel', off)
  mv(e)
}
function drag(e) {
  const r = logBox.value.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * 420, i = props.ans.win.findIndex((s) => x >= s && x <= s + 60)
  if (i >= 0) which.value = i
  const d = i >= 0 ? x - props.ans.win[i] : 30
  follow(e, logBox.value, (v) => putWin(v * 420 - d))
}

// ---- 標定 ----
const plate = computed(() => props.data.plates.find((x) => x.id === props.ans.plate))
function putLine(v) {
  const l = [...props.ans.ln], i = end.value
  l[i] = clamp(Math.round(v * 2) / 2, i ? [l[0] + 5, W] : [0, l[1] - 5])
  if (!props.locked) props.ans.ln = l
}
function moveLine(n) { putLine(props.ans.ln[end.value] + n); emit('fx', 'tap') }
function dragLine(e) {
  const r = barBox.value.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W
  end.value = Math.abs(x - props.ans.ln[0]) < Math.abs(x - props.ans.ln[1]) ? 0 : 1
  follow(e, barBox.value, (v) => putLine(v * W))
}

// ---- 識別 ----
const ready = computed(() => !!text.value[props.ans.light])
async function load() {
  const li = props.ans.light
  retry.value = false
  note.value = ''
  if (!li || text.value[li]) return
  note.value = '照片加载中…'
  try {
    const r = await call('GET', `sim/gauge/${props.data.dev}/${li}.json`)
    if (alive) text.value = { ...text.value, [li]: r.px }
    if (props.ans.light === li) note.value = ''
  } catch (e) { if (props.ans.light === li) { note.value = e.message; retry.value = true } }
}
watch(() => props.ans.light, load, { immediate: true })
const pxAll = computed(() => {
  const t = text.value[props.ans.light], out = {}
  if (t) for (const x of [...props.data.samples, ...(props.data.batch || [])]) out[x.i] = photoOf(t, x.i, props.data.size)
  return out
})
const px = (i) => pxAll.value[i] || null
/** 只算當前步驟要用的照片，調門檻時才跟得上。 */
const mAll = computed(() => {
  const out = {}
  for (const x of at.value === 'see' ? props.data.samples : at.value === 'run' ? props.data.batch : []) if (px(x.i)) out[x.i] = measureOf(px(x.i), props.ans.dark, props.ans.thr, props.data.size)
  return out
})
const m = (i) => mAll.value[i] || null
const cur = computed(() => props.data.samples[si.value])
const hist = computed(() => (px(cur.value.i) ? histOf(px(cur.value.i)) : null))
const smp = computed(() => props.data.samples.map((x) => judge(props.data, props.ans, m(x.i))))
const cmp = computed(() => props.data.samples.map((x, i) => compare(props.data, props.ans, x, smp.value[i])))
const good = computed(() => cmp.value.filter((x) => x.ok).length)

// ---- 跑一批 ----
const lack = computed(() => (!props.ans.plate ? '先到“标定”选标准条的照片' : !props.ans.light ? '先到“识别”选光线' : ready.value ? '' : note.value || '照片加载中…'))
const out = computed(() => (at.value === 'run' ? props.data.batch.map((x) => judge(props.data, props.ans, m(x.i), x.sig)) : []))
const done = computed(() => [...new Set(props.acts.map((x) => x.part))])
const take = computed(() => out.value.map((r, n) => (props.ans.hand[n] ? props.ans.hand[n] === 'ok' : !r.why.length)).slice(0, shown.value))
const got = (n) => props.acts.find((x) => x.part === n)
function run() {
  clearInterval(timer)
  pick.value = -1
  shown.value = 0
  timer = setInterval(() => { shown.value++; emit('fx', 'tap'); if (shown.value >= props.data.batch.length) clearInterval(timer) }, 110)
}
async function hand() {
  if (busy.value || props.locked) return
  busy.value = true
  err.value = ''
  try { await props.measure({ part: pick.value }); emit('fx', 'tap') } catch (e) { err.value = e.message } finally { busy.value = false }
}
function decide(v) { set('hand', { ...props.ans.hand, [pick.value]: v }) }
if (props.acts.length && all.value) shown.value = props.data.batch.length // 刷新後接著看上次的結果
onBeforeUnmount(() => { alive = false; clearInterval(timer); if (off) off() })
</script>

<style scoped>
.gauge { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 6px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 13px; white-space: nowrap; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; min-width: 0; box-sizing: border-box; } .dh { font-weight: 700; font-size: 14px; } .dh .v { color: #ffd166; font-size: 18px; margin-left: 6px; } .dh em { font-style: normal; font-weight: 400; font-size: 13px; color: #cfd8ea; margin-left: 10px; } .li { line-height: 1.7; color: #cfd8ea; } .li.hi { color: #ffd166; font-size: 14px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .three { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; } .four { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); } .op b { display: block; } .op span { font-size: 13px; color: #cfd8ea; }
.bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.big { background: #38bdf8; color: #06121f; font-weight: 700; font-size: 15px; }
.ch { position: relative; height: 150px; border-radius: 8px; background: #0e1628; overflow: hidden; touch-action: pan-y; } .ch svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
.seg { position: absolute; top: 0; bottom: 0; box-sizing: border-box; border: 1px solid #ffd166; background: rgba(255,209,102,.16); cursor: grab; } .seg.s1 { border-color: #5adc96; background: rgba(90,220,150,.16); } .seg.cur { border-width: 3px; } .seg span { position: absolute; top: 3px; left: 3px; font-size: 12px; padding: 0 3px; border-radius: 3px; background: rgba(14,22,40,.85); white-space: nowrap; }
.lg { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; color: #cfd8ea; } .lg span { display: flex; align-items: center; } .lg i { width: 18px; height: 3px; margin-right: 6px; }
.nums { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; } .nums div { padding: 8px; border-radius: 10px; background: rgba(0,0,0,.25); min-width: 0; } .nums span { display: block; font-size: 12px; } .nums b { font-size: 18px; } .nums em { display: block; font-style: normal; font-size: 12px; color: #5adc96; } .nums em.bad { color: #ff9d9d; }
.bar { position: relative; aspect-ratio: 96 / 40; border-radius: 8px; background: #39415a; overflow: hidden; touch-action: pan-y; } .rod { position: absolute; top: 34%; height: 30%; background: #e9edf2; } .rod.tilt { clip-path: polygon(0 18%, 100% 0, 100% 100%, 0 82%); } .rod i { position: absolute; top: 0; height: 45%; border-left: 1px solid #1a1f26; } .ln { position: absolute; top: 0; bottom: 0; width: 1.5px; margin-left: -.75px; background: #ff7b7b; } .ln.cur { background: #ffd166; } .ln::after { content: ''; position: absolute; bottom: 4px; left: 50%; width: 16px; height: 16px; border-radius: 50%; background: inherit; transform: translateX(-50%); }
.panel.top { position: sticky; top: 48px; z-index: 3; background: #1c2438; box-shadow: 0 4px 16px rgba(0,0,0,.5); } .top .pair { max-width: 340px; width: 100%; align-self: center; } .top .hs { height: 32px; }
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .pair > div { min-width: 0; display: flex; flex-direction: column; gap: 6px; } .kv { font-size: 14px; line-height: 1.5; justify-content: center; }
.hs { position: relative; height: 48px; display: flex; align-items: flex-end; gap: 1px; background: #0e1628; border-radius: 6px; overflow: hidden; } .hs i { flex: 1; background: #8fd3ff; } .hs u { position: absolute; top: 0; bottom: 0; border-left: 2px solid #ffd166; } .xs { display: flex; justify-content: space-between; font-size: 12px; color: #cfd8ea; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); gap: 8px; } .cl { padding: 4px; border-radius: 8px; border: 2px solid transparent; background: rgba(0,0,0,.25); min-width: 0; cursor: pointer; } .cl.bad { border-color: #ff7b7b; } .cl.cur { outline: 2px solid #38bdf8; } .cl span { display: block; font-size: 12px; line-height: 18px; white-space: nowrap; } .cl span:nth-of-type(2n+1) { color: #cfd8ea; }
.note { padding: 10px 12px; border-radius: 10px; background: rgba(255,123,123,.2); color: #ffd0d0; font-size: 14px; line-height: 1.6; }
.rows { display: flex; flex-direction: column; gap: 6px; } .rw { display: grid; grid-template-columns: 58px minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 4px 10px 4px 4px; border-radius: 8px; border: 2px solid transparent; background: rgba(0,0,0,.25); cursor: pointer; } .rw.ng { background: rgba(255,123,123,.16); } .rw.cur { border-color: #38bdf8; } .tx b { display: block; font-size: 13px; } .tx span { font-size: 12px; line-height: 1.5; color: #cfd8ea; display: block; } .vd { text-align: right; font-size: 14px; font-weight: 700; } .vd em { display: block; font-style: normal; font-weight: 400; font-size: 12px; color: #cfd8ea; }
</style>
