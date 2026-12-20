<!-- M17-3b 接口排障（D0-3，2026-12-14）：① 點請求裡的一行換寫法，發送後看返回碼和回執；② 定超時、重試、防重複和各種錯誤的處理，用昨晚的訂單試跑；
     ③ 給 AI 開工具權限、選校驗規則並用樣本試。結果都由服務端算；作答中只給返回內容，不判對錯。入門關只有 ①。 -->
<template>
  <div class="api">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 调通请求', '② 出错处理', '③ 交给 AI']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="step === 0">
      <div class="panel"><div class="dh">要办的订单</div><div v-for="s in data.order" :key="s" class="li">{{ s }}</div></div>
      <div class="panel"><div class="dh">接口文档 · {{ data.api }}</div><div v-for="s in data.doc" :key="s" class="li brk">· {{ s }}</div></div>
      <div class="code">
        <template v-for="(x, i) in lines" :key="i">
          <div :class="['ln', { can: x.k, on: x.k && open === x.k, ch: x.k && ans.req[x.k] !== data.init.req[x.k] }]" :data-op="x.k ? `line-${x.k}` : null" @click="x.k && tap(x.k)"><span class="tx">{{ x.text }}</span><span v-if="x.k" class="ed">{{ ans.req[x.k] !== data.init.req[x.k] ? '已改' : '✎' }}</span></div>
          <div v-if="x.k && open === x.k" class="opts"><div v-for="o in part(x.k).opts" :key="o.id" :class="['op', 'mono', { on: ans.req[x.k] === o.id }]" :data-op="`opt-${x.k}-${o.id}`" @click="set(ans.req, x.k, o.id)">{{ o.text }}</div></div>
        </template>
      </div>
      <div class="li">点一行可以换写法。</div>
      <div class="bt go" data-op="send" @click="run('send')">{{ busy ? '正在发送…' : '发送请求' }}</div>
      <div v-if="err" class="er">{{ err }}</div>
      <div v-if="resp" class="panel" data-op="resp">
        <div class="now"><span :class="['chip', resp.status < 300 ? 'good' : 'warn']">{{ resp.status }} {{ resp.text }}</span><span v-if="stale.send" class="li">请求改过了，要重新发送</span></div>
        <div v-for="b in resp.body" :key="b[0]" class="kv"><span>{{ b[0] === 'error' ? '错误' : b[0] }}</span><b>{{ b[1] }}</b></div>
      </div>
      <div v-if="past.length > 1" class="li">发送记录：{{ past.join(' → ') }}</div>
    </template>

    <template v-if="step === 1">
      <div class="panel"><div class="dh">接口文档 · 出错说明</div><div v-for="s in data.ops" :key="s" class="li">· {{ s }}</div></div>
      <div class="panel">
        <div class="dh">一个请求最多等多久</div>
        <div class="five"><div v-for="t in data.timeouts" :key="t" :class="['op', 'mid', { on: ans.pol.timeout === t }]" :data-op="`timeout-${t}`" @click="set(ans.pol, 'timeout', t)">{{ t }} 秒</div></div>
        <div class="dh">遇到这些情况怎么办</div>
        <div v-for="c in data.opt.codes" :key="c[0]" class="col"><span>{{ c[1] }}</span><div class="three"><div v-for="o in data.opt.does" :key="o[0]" :class="['op', 'mid', { on: ans.pol.on[c[0]] === o[0] }]" :data-op="`on-${c[0]}-${o[0]}`" @click="set(ans.pol.on, c[0], o[0])">{{ o[1] }}</div></div></div>
      </div>
      <div class="panel">
        <div class="dh">重试</div>
        <div class="line"><span>最多重试</span><div class="bt sm" data-op="tries-" @click="nudge(-1)">−</div><b class="num" data-op="tries">{{ ans.pol.tries }} 次</b><div class="bt sm" data-op="tries+" @click="nudge(1)">＋</div></div>
        <div v-for="o in data.opt.wait" :key="o[0]" :class="['op', { on: ans.pol.wait === o[0] }]" :data-op="`wait-${o[0]}`" @click="set(ans.pol, 'wait', o[0])">{{ o[1] }}</div>
        <div :class="['op', { on: ans.pol.after }]" data-op="after" @click="set(ans.pol, 'after', !ans.pol.after)">{{ ans.pol.after ? '☑' : '☐' }} 有 Retry-After 时，按它写的秒数等</div>
        <div class="dh">防重复编号（Idempotency-Key）</div>
        <div v-for="o in data.opt.idem" :key="o[0]" :class="['op', { on: ans.pol.idem === o[0] }]" :data-op="`idem-${o[0]}`" @click="set(ans.pol, 'idem', o[0])">{{ o[1] }}</div>
        <div class="dh">重试次数用完还没成功</div>
        <div v-for="o in data.opt.end" :key="o[0]" :class="['op', { on: ans.pol.end === o[0] }]" :data-op="`end-${o[0]}`" @click="set(ans.pol, 'end', o[0])">{{ o[1] }}</div>
      </div>
      <div class="li">试跑用的是昨晚的 {{ data.orders }} 单。交卷后要跑今晚的，对方可能维护得更久、回复得更慢，请按文档写的上限来定。全部要在 {{ data.limit }} 秒内跑完。</div>
      <div class="bt go" data-op="night" @click="run('night')">{{ busy ? '正在跑…' : '用昨晚的订单试跑' }}</div>
      <div v-if="err" class="er">{{ err }}</div>
      <div v-if="nite" ref="out" class="panel" data-op="nite">
        <div class="now"><span v-for="s in nightSum(nite)" :key="s" class="chip">{{ s }}</span></div>
        <div v-if="stale.night" class="li">设置改过了，要重新试跑。</div>
        <div v-for="x in nite.rows" :key="x[0]" class="rw"><i>{{ x[0] }}</i><div><b>{{ trail(x[1]) }}</b><span>{{ END[x[2]] }} · 对方实际办了 {{ x[3] }} 次</span></div></div>
      </div>
    </template>

    <template v-if="step === 2">
      <div class="panel"><div class="dh">{{ data.job[0] }}</div><div class="li">{{ data.job[1] }}</div></div>
      <div class="panel">
        <div class="dh">开哪些工具给它</div>
        <div v-for="x in data.tools" :key="x.id" class="col"><span><b>{{ x.name }}</b>：{{ x.desc }}</span><div class="three"><div v-for="o in data.opt.use" :key="o[0]" :class="['op', 'mid', { on: ans.tools[x.id] === o[0] }]" :data-op="`tool-${x.id}-${o[0]}`" @click="set(ans.tools, x.id, o[0])">{{ o[1] }}</div></div></div>
      </div>
      <div class="panel">
        <div class="dh">AI 的输出要过哪些检查</div>
        <div class="li">另一个 AI 从客人留言里抄出订单号、数量和日期，交给程序下单。选好检查规则，不合格的就拦下，转人工。今天是 2026-12-14。</div>
        <div v-for="r in data.rules" :key="r.id" :class="['op', { on: ans.rules.includes(r.id) }]" :data-op="`rule-${r.id}`" @click="toggle(r.id)">{{ ans.rules.includes(r.id) ? '☑' : '☐' }} {{ r.name }}</div>
      </div>
      <div class="bt go" data-op="rules" @click="run('rules')">{{ busy ? '正在检查…' : '用这 8 条输出试一试' }}</div>
      <div v-if="err" class="er">{{ err }}</div>
      <div ref="out" class="panel">
        <div class="dh">AI 的 8 条输出</div>
        <div v-if="stops && stale.rules" class="li">规则改过了，要重新试。</div>
        <div v-for="(x, i) in data.batch" :key="i" class="rw"><i>{{ i + 1 }}</i><div><b class="mono">{{ outText(x.out) }}</b><span>系统里{{ x.known ? '有' : '没有' }}这个订单号 · 把握分 {{ x.sure }}{{ 'bad' in x ? (x.bad ? ' · 人工看过：有错' : ' · 人工看过：没错') : '' }}</span><em v-if="stops" :class="{ st: stops[i] }" :data-op="`stop-${i}`">{{ stops[i] ? `拦下：${ruleName(stops[i])}` : '放行' }}</em></div></div>
      </div>
      <div class="li">交卷后会换一批输出来检查。</div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { END, nightSum, outText, requestLines, trail } from '../utils/simApi.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const full = computed(() => !!props.data.ops)
const step = ref(0)
const open = ref('')
const resp = ref(null)
const past = ref([])
const nite = ref(null)
const stops = ref(null)
const busy = ref(false)
const err = ref('')
const out = ref(null)
const used = ref({})        // 各次結果對應的作答，用來提示「改過了要重跑」
const KEY = { send: 'req', night: 'pol', rules: 'rules' }
const stale = computed(() => Object.fromEntries(Object.entries(KEY).map(([op, k]) => [op, used.value[op] !== undefined && used.value[op] !== JSON.stringify(props.ans[k])])))
const lines = computed(() => requestLines(props.data, props.ans.req))
const part = (k) => props.data.parts.find((p) => p.k === k)
const ruleName = (id) => props.data.rules.find((r) => r.id === id).name

function go(i) { step.value = i; err.value = ''; emit('fx', 'tap') }
function tap(k) { open.value = open.value === k ? '' : k; emit('fx', 'tap') }
function set(o, k, v) { if (!props.locked) { o[k] = v; emit('fx', 'tap') } }
function nudge(d) { set(props.ans.pol, 'tries', Math.min(props.data.tries, Math.max(0, props.ans.pol.tries + d))) }
function toggle(id) { set(props.ans, 'rules', props.ans.rules.includes(id) ? props.ans.rules.filter((x) => x !== id) : [...props.ans.rules, id]) }
async function run(op) {
  if (busy.value || props.locked || !props.measure) return
  busy.value = true
  err.value = ''
  try {
    const sent = JSON.stringify(props.ans[KEY[op]])
    const r = await props.measure({ op, ans: JSON.parse(JSON.stringify(props.ans)) })
    used.value = { ...used.value, [op]: sent }
    if (op === 'send') { resp.value = r; past.value = [...past.value, r.status].slice(-8); emit('fx', r.status < 300 ? 'snap' : 'warn') } else {
      if (op === 'night') nite.value = r
      else stops.value = r.stops
      emit('fx', 'tap')
      nextTick(() => out.value && out.value.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    }
  } catch (e) { err.value = e.message } finally { busy.value = false }
}
</script>

<style scoped>
.api { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; white-space: nowrap; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; scroll-margin-top: 60px; } .dh { font-weight: 700; font-size: 14px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; } .brk { overflow-wrap: anywhere; } .er { font-size: 14px; color: #ffb199; }
.code { padding: 8px 0; border-radius: 12px; background: #0d1424; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 13px; line-height: 1.5; } .mono { font-family: ui-monospace, Menlo, Consolas, monospace; overflow-wrap: anywhere; }
.ln { display: flex; align-items: center; padding: 2px 10px; } .tx { flex: 1; min-width: 0; white-space: pre-wrap; overflow-wrap: anywhere; } .ed { flex: none; margin-left: 8px; font-size: 12px; color: #ffd166; } .ln.can { min-height: 44px; box-sizing: border-box; background: rgba(255,255,255,.07); border-bottom: 1px solid #0d1424; cursor: pointer; } .ln.on { background: rgba(255,209,102,.2); } .ln.ch .tx, .ln.ch .ed { color: #7ee7ad; }
.opts { display: flex; flex-direction: column; gap: 6px; padding: 8px 10px 10px 20px; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); } .op.mono { font-size: 13px; } .op.mid { justify-content: center; text-align: center; padding: 6px 4px; font-size: 13px; line-height: 1.35; }
.three { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; } .five { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; } .col { display: flex; flex-direction: column; gap: 6px; padding-top: 4px; } .col span { line-height: 1.6; }
.bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; } .bt.sm { width: 48px; font-size: 18px; } .line { display: flex; align-items: center; gap: 10px; } .num { min-width: 48px; text-align: center; font-variant-numeric: tabular-nums; }
.now { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; } .chip { padding: 3px 10px; border-radius: 8px; background: rgba(255,255,255,.14); } .chip.good { background: #5adc96; color: #06121f; font-weight: 700; } .chip.warn { background: #ffb199; color: #3a1108; font-weight: 700; }
.kv { display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 8px; line-height: 1.6; } .kv span { color: #cfd8ea; } .kv b { font-weight: 600; overflow-wrap: anywhere; }
.rw { display: grid; grid-template-columns: 24px minmax(0, 1fr); gap: 8px; padding: 8px 0; border-top: 1px solid rgba(255,255,255,.12); line-height: 1.5; } .rw i { font-style: normal; color: #cfd8ea; font-variant-numeric: tabular-nums; } .rw b { display: block; font-weight: 600; } .rw span { display: block; color: #cfd8ea; } .rw em { font-style: normal; color: #7ee7ad; } .rw em.st { color: #ffd166; }
</style>
