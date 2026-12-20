<!-- M17-12b 數據復盤（B0-5，2026-12-14）：① 拖留存曲線找掉點，對照畫面和台詞選原因、改法；② 用兩列相除算比率，定平時水平，找偏低的一步並估算影響；
     ③ 選原因、證據、改法和驗證辦法。作答中不提示對錯；入門關只有 ①；高手關沒有平時曲線、不給算式和佔比，還要剔除不能比的視頻。 -->
<template>
  <div class="recap">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 留存', '② 数据', '③ 改法']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="step === 0">
      <div class="panel">
        <div class="dh">留存曲线：每一秒还剩多少观众</div>
        <RecapCurve :curve="data.curve" :usual="data.usual || null" :t="t" :marks="marks" @seek="seek" />
        <div v-if="hard" class="li">平时：{{ data.usual_at.map((x) => `${x[0]} 秒剩 ${x[1]}%`).join('，') }}</div>
        <div class="now">
          <div class="phone"><StoryFrame :pic="seg" :cell="seg.cell" /></div>
          <div class="info">
            <b data-op="t">第 {{ t.toFixed(1) }} 秒</b>
            <span>这条还剩 {{ keepAt(data.curve, t).toFixed(0) }}%</span><span v-if="!hard">平时还剩 {{ keepAt(data.usual, t).toFixed(0) }}%</span>
            <p>“{{ seg.text }}”</p>
          </div>
        </div>
        <div class="line"><div class="bt sm" data-op="t-" @click="nudge(-0.5)">←</div><div class="bt" data-op="play" @click="toggle">{{ playing ? '停止' : '播放' }}</div><div class="bt sm" data-op="t+" @click="nudge(0.5)">→</div></div>
        <div class="segs"><div v-for="(s, i) in data.segs" :key="i" :class="['sg', { on: at === i }]" :data-op="`seg-${i}`" @click="seek(segStart(data.segs, i))"><i>{{ segStart(data.segs, i) }} 秒</i><span>{{ s.text }}</span></div></div>
      </div>
      <div class="panel">
        <div v-if="ans.drops.length > 1" class="line"><div v-for="(x, i) in ans.drops" :key="i" :class="['bt', { on: cur === i }]" :data-op="`drop-${i}`" @click="pickDrop(i)">掉点 {{ i + 1 }}{{ x.t === null ? '' : ` · ${x.t} 秒` }}</div></div>
        <div v-else class="dh">掉点{{ drop.t === null ? '' : ` · 第 ${drop.t} 秒` }}</div>
        <div class="bt big" data-op="mark" @click="mark">把第 {{ t.toFixed(1) }} 秒标为掉点{{ ans.drops.length > 1 ? ` ${cur + 1}` : '' }}</div>
        <div class="dh">观众为什么离开</div><div v-for="x in data.causes" :key="x.id" :class="['op', { on: drop.cause === x.id }]" :data-op="x.id" @click="set(drop, 'cause', x.id)">{{ x.text }}</div>
        <div class="dh">怎么改</div><div v-for="x in data.fixes" :key="x.id" :class="['op', { on: drop.fix === x.id }]" :data-op="x.id" @click="set(drop, 'fix', x.id)">{{ x.text }}</div>
      </div>
    </template>

    <template v-if="step === 1">
      <div class="panel">
        <div class="dh">和之前的视频比</div>
        <div class="li">先点分子一列，再点分母一列，右边算出比率。{{ hard ? '点一行可以剔除，不参与比较。' : '' }}</div>
        <div class="tb">
          <div class="tr th"><span>视频</span><span v-for="c in data.cols" :key="c[0]" :class="['col', { on: num === c[0] || den === c[0] }]" :data-op="`col-${c[0]}`" @click="pickCol(c[0])">{{ c[1] }}<em>{{ num === c[0] ? '分子' : den === c[0] ? '分母' : '' }}</em></span><span>比率</span></div>
          <div v-for="r in [data.me, ...data.rows]" :key="r.id" :class="['tr', { me: r.id === 'me', cut: ans.skip.includes(r.id) }]" :data-op="`row-${r.id}`" @click="skip(r.id)">
            <span>{{ r.id === 'me' ? '这条' : r.name.replace('第 ', '').replace(' 条', ' 号') }}</span><span v-for="c in data.cols" :key="c[0]">{{ big(r[c[0]]) }}</span><span class="rt">{{ ready ? pct(rateOf(r, num, den)) : '—' }}</span>
            <small v-if="r.note">{{ r.note }}{{ ans.skip.includes(r.id) ? ' · 已剔除' : '' }}</small><small v-else-if="ans.skip.includes(r.id)">已剔除</small>
          </div>
        </div>
      </div>
      <div class="panel">
        <div class="dh">平时水平用哪个数</div>
        <div class="two"><div v-for="b in data.bases" :key="b[0]" :class="['op', { on: ans.base === b[0] }]" :data-op="`base-${b[0]}`" @click="set(ans, 'base', b[0])">{{ b[1] }}</div></div>
        <div v-if="ready" class="sum" data-op="sum">{{ colName(num) }} ÷ {{ colName(den) }}：这条 <b>{{ pct(mine) }}</b><template v-if="ans.base">，平时 <b>{{ pct(usual) }}</b><template v-if="!hard && usual">，是平时的 <b>{{ Math.round((mine / usual) * 100) }}%</b></template></template></div>
      </div>
      <div class="panel">
        <div class="dh">哪一步偏低</div>
        <div v-for="s in data.steps" :key="s.id" class="stp"><div class="sn"><b>{{ s.name }}</b><em v-if="s.n">{{ colName(s.n) }} ÷ {{ colName(s.d) }}</em></div><div v-for="v in [['ok', '正常'], ['low', '偏低']]" :key="v[0]" :class="['bt', 'sel', { on: ans.steps[s.id] === v[0] }]" :data-op="`${s.id}-${v[0]}`" @click="set(ans.steps, s.id, v[0])">{{ v[1] }}</div></div>
      </div>
      <div class="panel">
        <div class="dh">估算影响</div>
        <div class="li">偏低的那一步回到平时水平，其他不变，这条大约能多出几单？</div>
        <div class="line"><span>多出</span><input class="in" type="number" :value="ans.gain === null ? '' : String(ans.gain)" :disabled="locked" data-op="gain" :maxlength="6" @input="gain" /><span>单</span></div>
      </div>
    </template>

    <template v-if="step === 2">
      <div v-for="g in [['why', '这一步为什么偏低'], ['proof', '哪条信息能证明'], ['cure', '怎么改']]" :key="g[0]" class="panel"><div class="dh">{{ g[1] }}</div><div v-for="x in data[g[0]]" :key="x.id" :class="['op', { on: ans[g[0]] === x.id }]" :data-op="x.id" @click="set(ans, g[0], x.id)">{{ x.text }}</div></div>
      <div class="panel"><div class="dh">改完怎么验证</div><template v-for="p in data.plan" :key="p.id"><div class="li">{{ p.name }}</div><div :class="{ two: p.id === 'metric' }"><div v-for="x in p.opts" :key="x.id" :class="['op', { on: ans.plan[p.id] === x.id }]" :data-op="x.id" @click="set(ans.plan, p.id, x.id)">{{ x.text }}</div></div></template></div>
    </template>

    <div class="panel"><div class="dh">复盘要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import RecapCurve from './RecapCurve.vue'
import StoryFrame from './StoryFrame.vue'
import { baseOf, big, clampT, keepAt, pct, rateOf, segAt, segStart } from '../utils/simRecap.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const step = ref(0)
const t = ref(0)
const cur = ref(0)
const playing = ref(false)
const num = ref('')
const den = ref('')
const full = computed(() => props.data.edit.includes('steps'))
const hard = computed(() => props.data.level === 3)
const at = computed(() => segAt(props.data.segs, t.value))
const seg = computed(() => props.data.segs[at.value])
const drop = computed(() => props.ans.drops[cur.value])
const marks = computed(() => props.ans.drops.map((d, i) => ({ t: d.t, n: i + 1 })).filter((d) => d.t !== null))
const ready = computed(() => !!(num.value && den.value))
const mine = computed(() => rateOf(props.data.me, num.value, den.value))
const usual = computed(() => baseOf(props.ans.base, props.data.rows.filter((r) => !props.ans.skip.includes(r.id)).map((r) => rateOf(r, num.value, den.value))))
const colName = (k) => props.data.cols.find((c) => c[0] === k)[1]
let raf = 0

function stop() { playing.value = false; if (raf) cancelAnimationFrame(raf); raf = 0; t.value = clampT(t.value, props.data.total) }
function go(i) { stop(); step.value = i; emit('fx', 'tap') }
function seek(v) { stop(); t.value = v }
function nudge(d) { stop(); t.value = clampT(t.value + d, props.data.total); emit('fx', 'tap') }
function toggle() {
  if (playing.value) return stop()
  if (t.value >= props.data.total) t.value = 0
  playing.value = true
  const t0 = performance.now() - t.value * 1000
  const tick = (n) => {
    t.value = Math.min(props.data.total, Math.max(0, (n - t0) / 1000))
    if (t.value >= props.data.total) return stop()
    raf = requestAnimationFrame(tick)
  }
  raf = requestAnimationFrame(tick)
}
function pickDrop(i) { cur.value = i; if (drop.value.t !== null) seek(drop.value.t); emit('fx', 'tap') }
function mark() { if (props.locked) return; stop(); drop.value.t = t.value; emit('fx', 'snap') }
function set(o, k, v) { if (props.locked) return; o[k] = o[k] === v ? '' : v; emit('fx', 'snap') }
function pickCol(k) {
  if (!num.value || den.value) { num.value = k; den.value = '' } else if (k !== num.value) den.value = k
  emit('fx', 'tap')
}
function skip(id) {
  if (!hard.value || props.locked || id === 'me') return
  const s = props.ans.skip, i = s.indexOf(id)
  if (i >= 0) s.splice(i, 1)
  else if (s.length < props.data.rows.length - 1) s.push(id)
  emit('fx', 'tap')
}
function gain(e) { if (props.locked) return; const v = e.detail ? e.detail.value : e.target.value, n = Number(v); props.ans.gain = v === '' || !Number.isFinite(n) || n < 0 ? null : Math.min(1e6, n) }
onBeforeUnmount(stop)
</script>

<style scoped>
.recap { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .line { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; }
.now { display: flex; gap: 12px; } .phone { width: 96px; flex-shrink: 0; } .info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; line-height: 1.6; } .info b { font-size: 18px; color: #ffd166; } .info p { margin: 4px 0 0; font-size: 15px; font-weight: 700; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.sm { flex: none; width: 56px; } .bt.big { flex: none; background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 15px; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.sel { flex: none; width: 60px; }
.segs { display: flex; flex-direction: column; gap: 4px; } .sg { min-height: 44px; display: flex; align-items: center; gap: 10px; padding: 4px 10px; box-sizing: border-box; border-radius: 8px; background: rgba(255,255,255,.06); line-height: 1.5; cursor: pointer; } .sg i { width: 40px; flex-shrink: 0; font-style: normal; font-size: 12px; color: #9fb0cc; } .sg.on { background: rgba(56,189,248,.28); }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); font-weight: 700; } .op + .op { margin-top: 0; } .panel > div:not(.two) > .op + .op { margin-top: 8px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.tb { font-size: 12px; } .tr { display: grid; grid-template-columns: 1fr 1.3fr 1.2fr 1.1fr 1fr 1.1fr; align-items: center; padding: 7px 0; border-top: 1px solid rgba(255,255,255,.1); text-align: right; } .tr > span:first-child { text-align: left; white-space: nowrap; } .tr small { grid-column: 1 / 7; text-align: left; font-size: 12px; color: #ffb454; }
.tr.me { background: rgba(56,189,248,.18); font-weight: 700; } .tr.cut span { opacity: .4; text-decoration: line-through; } .rt { color: #ffd166; } .th { border: 0; align-items: stretch; } .th > span { display: flex; align-items: center; justify-content: flex-end; } .th > span:first-child { justify-content: flex-start; } .th .col { min-height: 44px; margin: 0 1px; border-radius: 8px; flex-direction: column; align-items: center; justify-content: center; background: rgba(255,255,255,.14); cursor: pointer; white-space: nowrap; } .col.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .col em { font-style: normal; font-size: 12px; line-height: 1.1; }
.sum { font-size: 14px; line-height: 1.7; } .sum b { color: #ffd166; }
.stp { display: flex; gap: 8px; align-items: center; } .sn { flex: 1; min-width: 0; } .sn b { display: block; font-size: 14px; } .sn em { font-style: normal; font-size: 12px; color: #b9c6de; }
.in { width: 110px; height: 44px; padding: 0 12px; box-sizing: border-box; border-radius: 10px; background: #fff; color: #1a1f26; font-size: 16px; }
</style>
