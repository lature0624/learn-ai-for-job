<!-- M17-12b 端側 AI 部署（C1-2，2026-12-14）：① 讓攝像頭畫面和訓練時一致，左右對照看模型實際看到什麼；② 選模型、精度、校準照片；
     ③ 燒錄試跑（分數由後端給，預先用真的小網絡跑出來），調門檻和連續幀數。入門關沒有 ②；高手關不數漏報誤報，訓練資料缺項。 -->
<template>
  <div class="edge">
    <div class="tabs"><div v-for="(n, i) in names" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="at === 'in'">
      <div class="panel">
        <div class="pair">
          <div class="pv"><b>摄像头拍到的</b><div class="ph"><i :style="photo(data.dev, cur.i, data.cam.mount)"></i></div></div>
          <div class="ar">→</div>
          <div class="pv"><b>模型看到的</b><div class="sq" data-op="seen"><i v-if="ans.fit" class="px" :style="seen(data, cur.i, rel, ans.fit)"></i><span v-else>先选怎么裁切</span></div><em data-op="range">数值 {{ textOf(data.norms, ans.norm) }}</em></div>
        </div>
        <div class="two"><div class="bt" data-op="prev" @click="turn(-1)">上一张</div><div class="bt" data-op="next" @click="turn(1)">下一张</div></div>
        <template v-if="!data.hide.length">
          <div class="dh">按训练时的方法处理，应该是这样</div>
          <div class="strip"><div v-for="x in samples" :key="x.i" class="sq"><i class="px" :style="seen(data, x.i, { rot: 0, order: 0 }, trainFit)"></i></div></div>
        </template>
      </div>
      <div class="two col">
        <div class="panel"><div class="dh">训练资料</div><div v-for="x in data.card" :key="x[0]" class="li"><b>{{ x[0] }}</b> {{ x[1] }}</div></div>
        <div class="panel"><div class="dh">摄像头</div><div v-for="x in data.cam.text" :key="x" class="li">{{ x }}</div></div>
      </div>
      <div class="panel">
        <div class="dh">方向</div>
        <div class="two"><div v-for="x in [[0, '不转'], [1, '转 180 度']]" :key="x[0]" :class="['op', { on: ans.flip === x[0] }]" :data-op="`flip-${x[0]}`" @click="set('flip', x[0])">{{ x[1] }}</div></div>
        <div class="dh">颜色</div>
        <div class="two"><div v-for="x in [[0, '不变'], [1, '红蓝对调']]" :key="x[0]" :class="['op', { on: ans.swap === x[0] }]" :data-op="`swap-${x[0]}`" @click="set('swap', x[0])">{{ x[1] }}</div></div>
        <div class="dh">数值范围</div>
        <div v-for="x in data.norms" :key="x[0]" :class="['op', { on: ans.norm === x[0] }]" :data-op="`norm-${x[0]}`" @click="set('norm', x[0])"><div><b>{{ x[1] }}</b><span>{{ x[2] }}</span></div></div>
        <div class="dh">裁切</div>
        <div v-for="x in data.fits" :key="x[0]" :class="['op', { on: ans.fit === x[0] }]" :data-op="`fit-${x[0]}`" @click="set('fit', x[0])"><div><b>{{ x[1] }}</b><span>{{ x[2] }}</span></div></div>
      </div>
      <div v-if="data.hide.length" class="li sm">训练资料里没写的项目，只能试：到“试跑”里换着设定比一比。</div>
    </template>

    <template v-if="at === 'net'">
      <div class="panel">
        <div class="dh">模型</div>
        <div v-for="x in data.models" :key="x[0]" :class="['op', { on: ans.model === x[0] }]" :data-op="`model-${x[0]}`" @click="set('model', x[0])"><div><b>{{ x[1] }}模型</b><span>{{ data.nets[x[0]].w }} 个权重，每帧算 {{ (data.nets[x[0]].mac / 10000).toFixed(1) }} 万次</span></div></div>
        <div class="dh">权重怎么存</div>
        <div v-for="x in [['f32', '32 位小数', '训练出来的样子，每个数 4 字节'], ['i8', '8 位整数', '量化：每个数 1 字节，算得也快']]" :key="x[0]" :class="['op', { on: ans.prec === x[0] }]" :data-op="`prec-${x[0]}`" @click="set('prec', x[0])"><div><b>{{ x[1] }}</b><span>{{ x[2] }}</span></div></div>
      </div>
      <div v-if="k" class="panel" data-op="cost">
        <div class="dh">占用</div>
        <div v-for="x in meters" :key="x.name" class="mt"><span>{{ x.name }}</span><div class="bar"><i :class="{ bad: x.v > x.max }" :style="{ width: `${Math.min(100, (x.v / x.max) * 100)}%` }"></i></div><b>{{ x.v.toFixed(1) }} / {{ x.max }} KB</b></div>
        <div class="li">每帧要算 {{ k.ms.toFixed(0) }} 毫秒，摄像头每 {{ data.chip.gap }} 毫秒来一帧。</div>
      </div>
      <div v-if="ans.prec === 'i8'" class="panel">
        <div class="dh">校准用哪些照片</div>
        <div class="li">量化前要先跑一批照片，量出每一层数值的范围。范围不对，画面里的细节就会丢掉。</div>
        <div v-for="x in data.calib" :key="x.id" :class="['op', { on: ans.calib === x.id }]" :data-op="x.id" @click="set('calib', x.id)">{{ x.text }}</div>
      </div>
    </template>

    <template v-if="at === 'run'">
      <div class="panel">
        <div :class="['bt', 'big']" data-op="burn" @click="burn">{{ busy ? '正在烧录…' : fresh ? '再跑一次' : '烧录并试跑' }}</div>
        <div v-if="msg" class="note" data-op="note">{{ msg }}</div>
        <div v-if="!fresh && !msg && !busy" class="li">{{ res ? '设定改过了，要重新烧录才看得到新结果。' : `会放 ${data.clips.length} 段录好的片子给摄像头看，每段 6 帧。` }}</div>
        <template v-if="fresh">
          <div v-if="!hard" class="nums" data-op="tally"><div><span>漏报</span><b>{{ sum.miss }}</b><em>白天 {{ sum.day[0] }}，夜里 {{ sum.night[0] }}</em></div><div><span>误报</span><b>{{ sum.fa }}</b><em>白天 {{ sum.day[1] }}，夜里 {{ sum.night[1] }}</em></div></div>
          <div v-else class="li">这一关不帮你数。有框的是报警了的，自己对照画面数漏报和误报。</div>
          <div v-if="full(data)" class="li" data-op="resp">从出现到报警，最慢 {{ respond(k, cfg.hold).toFixed(0) }} 毫秒。<template v-if="ans.queue === 'queue'">{{ lagOf(data, k) > 0 ? `排队越来越长，开机 1 分钟后落后 ${lagOf(data, k).toFixed(0)} 秒。` : '没有积压。' }}</template><template v-if="ans.queue === 'batch'">攒 10 帧要多等 {{ data.chip.gap * 10 }} 毫秒，还要 10 倍内存存画面。</template></div>
        </template>
      </div>
      <div class="panel">
        <div class="dh">报警门槛 <b class="v" data-op="thr">{{ ans.thr }}%</b></div>
        <div class="li">模型给每一帧打分，越像“{{ data.on }}”分数越高。到了门槛才算。</div>
        <div class="four"><div v-for="n in [-20, -5, 5, 20]" :key="n" class="bt" :data-op="`thr${n}`" @click="set('thr', clamp(ans.thr + n, data.thr))">{{ n > 0 ? '+' : '−' }}{{ Math.abs(n) }}</div></div>
        <template v-if="full(data)">
          <div class="dh">连续几帧到了门槛才报警</div>
          <div class="five"><div v-for="n in data.holds[1]" :key="n" :class="['bt', { on: ans.hold === n }]" :data-op="`hold-${n}`" @click="set('hold', n)">{{ n }}</div></div>
          <div class="dh">来不及处理的帧</div>
          <div v-for="x in data.queue" :key="x.id" :class="['op', { on: ans.queue === x.id }]" :data-op="`q-${x.id}`" @click="set('queue', x.id)">{{ x.text }}</div>
        </template>
        <div v-else class="li">这一关固定为连续 2 帧到了门槛才报警。</div>
      </div>
      <div v-if="fresh" class="panel">
        <div v-if="!hard" class="two"><div v-for="x in [[false, '全部片子'], [true, '只看错的']]" :key="x[1]" :class="['op', { on: only === x[0] }]" :data-op="x[0] ? 'only' : 'all'" @click="only = x[0]">{{ x[1] }}</div></div>
        <div v-if="zoom >= 0" class="ph zm" data-op="zoom" @click="zoom = -1"><i :style="photo(data.dev, zoom)"></i></div>
        <div class="li">点小图可以放大看。</div>
        <div class="grid" data-op="clips">
          <div v-for="x in shown" :key="x.i" :class="['cl', { hit: x.hit, cur: zoom === x.i }]" @click="zoom = zoom === x.i ? -1 : x.i">
            <div class="ph"><i :style="photo(data.dev, x.i)"></i></div>
            <div class="bs"><i v-for="(v, j) in x.s" :key="j" :class="{ up: v >= ans.thr }" :style="{ height: `${Math.max(4, v)}%` }"></i><u :style="{ bottom: `${ans.thr}%` }"></u></div>
            <span>{{ x.hit ? '报警' : '没报' }}<em v-if="!hard && !x.ok">{{ x.on ? '漏报' : '误报' }}</em></span>
          </div>
        </div>
        <div v-if="!shown.length" class="li">没有认错的片子。</div>
        <div class="li">小图是每段的第 1 帧，下面 6 根柱子是 6 帧的分数，横线是门槛。</div>
      </div>
      <div v-if="tries.length" class="panel"><div class="dh">试过的设定</div><div v-for="t in tries" :key="t.n" class="try" :data-op="`try-${t.n}`"><b>{{ t.a }}</b><span>{{ t.b }}</span></div></div>
    </template>

    <div class="panel"><div class="dh">客户要求 · {{ data.name }}</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">部署常识</div><div v-for="s in TIPS" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { call } from '../utils/session.js'
import { alarmsOf, bootError, cfgOf, cost, full, keyOf, lagOf, photo, relOf, respond, seen, tally } from '../utils/simEdge.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const TIPS = ['模型只认得训练时见过的样子：方向、颜色、数值、比例有一样不同，分数就不可信', '电脑上认得准、板子上认不准，先查输入，再查量化', '门槛调高，误报少、漏报多；调低则相反', '只闪一帧的多半是反光，要求连续几帧能挡掉，但反应会变慢']
const steps = computed(() => (full(props.data) ? ['in', 'net', 'run'] : ['in', 'run']))
const names = computed(() => (full(props.data) ? ['① 对画面', '② 选模型', '③ 试跑'] : ['① 对画面', '② 试跑']))
const hard = computed(() => props.data.level === 3)
const step = ref(0)
const at = computed(() => steps.value[step.value])
const pos = ref(0)
const only = ref(false)
const zoom = ref(-1)       // 放大看的片段
const busy = ref(false)
const msg = ref('')
const res = ref(null)       // { key, scores }：燒錄時的設定和分數
const tries = ref([])
const order = computed(() => [...props.data.clips].sort((a, b) => b.on - a.on || a.night - b.night))
const cur = computed(() => order.value[pos.value])
const samples = computed(() => [0, 1, 2, 3].map((i) => order.value[Math.floor((i * order.value.length) / 4)]))
const trainFit = computed(() => (props.data.fits.find((x) => x[1] === props.data.card[3][1]) || props.data.fits[0])[0])
const rel = computed(() => relOf(props.data, props.ans))
const cfg = computed(() => cfgOf(props.data, props.ans))
const k = computed(() => (cfg.value.model ? cost(props.data, cfg.value.model, cfg.value.prec) : null))
const meters = computed(() => [{ name: 'Flash', v: k.value.flash, max: props.data.chip.flash }, { name: '内存', v: k.value.ram, max: props.data.chip.ram }])
const fresh = computed(() => !!res.value && !busy.value && res.value.key === keyOf(props.data, props.ans))
const list = computed(() => (fresh.value ? alarmsOf(props.data, props.ans, res.value.scores) : []))
const sum = computed(() => tally(list.value))
const shown = computed(() => (only.value && !hard.value ? list.value.filter((x) => !x.ok) : list.value))
const textOf = (t, id) => (t.find((x) => x[0] === id) || ['', ''])[1]
const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v))
let timer = 0
let seq = 0
let alive = true

function go(i) { step.value = i; msg.value = ''; emit('fx', 'tap') }
function turn(n) { const m = order.value.length; pos.value = (pos.value + n + m) % m; emit('fx', 'tap') }
function set(key, v) { if (!props.locked && !busy.value) { props.ans[key] = v; msg.value = ''; emit('fx', 'tap') } }
async function burn() {
  if (busy.value) return
  msg.value = bootError(props.data, props.ans)
  if (msg.value) { res.value = null; emit('fx', 'warn'); return }
  const key = keyOf(props.data, props.ans), c = cfg.value
  busy.value = true
  emit('fx', 'tap')
  try {
    const [scores] = await Promise.all([call('GET', `sim/edge/${props.data.dev}/${key}.json`), new Promise((r) => { timer = setTimeout(r, 700) })])
    if (!alive) return
    res.value = { key, scores }
    const s = tally(alarmsOf(props.data, props.ans, scores))
    const a = [c.flip ? '转 180 度' : '不转', c.swap ? '红蓝对调' : '颜色不变', textOf(props.data.norms, c.norm), textOf(props.data.fits, c.fit), ...(full(props.data) ? [`${textOf(props.data.models, c.model)}模型`, c.prec === 'i8' ? '8 位' : '32 位'] : [])].join('，')
    tries.value = [{ n: ++seq, a, b: hard.value ? `门槛 ${c.thr}%，连续 ${c.hold} 帧` : `门槛 ${c.thr}%，连续 ${c.hold} 帧：漏报 ${s.miss}，误报 ${s.fa}` }, ...tries.value].slice(0, 6)
  } catch (e) { msg.value = e.message } finally { busy.value = false }
}
onBeforeUnmount(() => { alive = false; clearTimeout(timer) })
</script>

<style scoped>
.edge { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; white-space: nowrap; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; min-width: 0; box-sizing: border-box; } .dh { font-weight: 700; font-size: 14px; } .dh .v { color: #ffd166; font-size: 18px; margin-left: 6px; } .li { line-height: 1.7; color: #cfd8ea; } .li.sm { font-size: 13px; } .li b { color: #fff; margin-right: 4px; }
.pair { display: grid; grid-template-columns: minmax(0, 4fr) auto minmax(0, 3fr); align-items: center; gap: 8px; width: 100%; max-width: 314px; align-self: center; } .pv { display: flex; flex-direction: column; align-items: center; gap: 6px; font-size: 13px; min-width: 0; } .pv .ph, .pv .sq { width: 100%; } .pv em { font-style: normal; font-size: 12px; color: #cfd8ea; } .ar { font-size: 18px; color: #ffd166; }
.ph, .sq { position: relative; overflow: hidden; border-radius: 6px; background: #05080f; } .ph { aspect-ratio: 4 / 3; } .sq { aspect-ratio: 1; display: flex; align-items: center; justify-content: center; font-size: 12px; color: #cfd8ea; } .ph i, .sq i { position: absolute; inset: 0; background-repeat: no-repeat; } .px { image-rendering: pixelated; }
.strip { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; max-width: 360px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .four { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; } .five { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); } .op b { display: block; } .op span { font-size: 13px; color: #cfd8ea; }
.bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.big { background: #38bdf8; color: #06121f; font-weight: 700; font-size: 15px; }
.note { padding: 10px 12px; border-radius: 10px; background: rgba(255,123,123,.2); color: #ffd0d0; font-size: 14px; line-height: 1.6; }
.mt { display: flex; align-items: center; gap: 8px; } .mt span { flex: none; width: 40px; } .mt b { flex: none; min-width: 92px; text-align: right; font-variant-numeric: tabular-nums; } .bar { flex: 1; height: 10px; border-radius: 5px; background: rgba(255,255,255,.14); overflow: hidden; } .bar i { display: block; height: 100%; background: #5adc96; } .bar i.bad { background: #ff7b7b; }
.nums { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .nums div { padding: 8px 12px; border-radius: 10px; background: rgba(0,0,0,.25); } .nums span { font-size: 13px; } .nums b { margin-left: 8px; font-size: 22px; } .nums em { display: block; font-style: normal; font-size: 12px; color: #cfd8ea; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; } .cl { padding: 4px; border-radius: 8px; border: 2px solid transparent; background: rgba(0,0,0,.25); min-width: 0; } .cl.hit { border-color: #ffd166; } .cl { cursor: pointer; } .cl.cur { outline: 2px solid #38bdf8; } .zm { position: sticky; top: 52px; z-index: 2; width: 100%; max-width: 320px; align-self: center; box-shadow: 0 4px 16px rgba(0,0,0,.6); } .cl span { display: flex; flex-wrap: wrap; justify-content: space-between; font-size: 12px; line-height: 18px; } .cl em { font-style: normal; color: #ff9d9d; font-weight: 700; }
.bs { position: relative; height: 34px; margin: 4px 0 2px; display: flex; align-items: flex-end; gap: 2px; } .bs i { flex: 1; background: #7f8ba3; border-radius: 1px; } .bs i.up { background: #ffd166; } .bs u { position: absolute; left: 0; right: 0; border-top: 1px dashed #fff; }
.try { padding: 8px 0; border-top: 1px solid rgba(255,255,255,.12); line-height: 1.6; } .try b { display: block; font-weight: 400; } .try span { color: #cfd8ea; }
</style>
