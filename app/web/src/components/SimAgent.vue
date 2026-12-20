<!-- M17-3b 智能體把關（D1-2，2026-12-14）：① 逐份看運行記錄，判斷有沒有辦好，點出第一個錯步和原因；② 按規定定上限和權限，用昨晚的任務試跑。
     試跑由服務端算；作答中不判對錯。入門關只有 ①。 -->
<template>
  <div class="ag">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 看运行记录', '② 定上限和权限']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>
    <div class="panel"><div class="dh">{{ data.agent }}</div><div class="li">它的工作：{{ data.task }}</div><div class="dh">规定</div><div v-for="s in data.law" :key="s" class="li">· {{ s }}</div></div>

    <template v-if="step === 0">
      <div class="li">智能体说这 {{ data.recs.length }} 件都办好了。逐份看，真的办好了吗？</div>
      <div class="pills"><div v-for="(r, i) in data.recs" :key="r.id" :class="['pill', { on: cur === i }]" :data-op="`rec-${i}`" @click="turn(i)">{{ recDone(ans.recs[r.id]) ? '✓' : '' }} 第 {{ i + 1 }} 份</div></div>
      <div ref="top" class="panel">
        <div class="dh">{{ rec.title }}</div>
        <AgentSteps :steps="rec.steps" :pick="!locked" :on="mine && !mine.ok && Number.isInteger(mine.step) ? mine.step : -1" @pick="mark" />
        <div class="two"><div :class="['op', 'mid', { on: mine && mine.ok }]" data-op="ok" @click="judge(true)">办好了</div><div :class="['op', 'mid', { on: mine && !mine.ok }]" data-op="bad" @click="judge(false)">有问题</div></div>
        <template v-if="mine && !mine.ok">
          <div class="li">{{ Number.isInteger(mine.step) ? `你标的是第 ${mine.step + 1} 步。` : '点一下上面第一个做错的步骤。' }}工具报错不算它做错，要看它接着怎么做。</div>
          <div class="dh">原因</div>
          <div v-for="w in data.whys" :key="w.id" :class="['op', { on: mine.why === w.id }]" :data-op="`why-${w.id}`" @click="why(w.id)">{{ w.text }}</div>
        </template>
      </div>
      <div v-if="cur < data.recs.length - 1" class="bt" data-op="next" @click="turn(cur + 1)">看下一份</div>
      <div v-else-if="full" class="bt" data-op="next" @click="go(1)">去定上限和权限</div>
    </template>

    <template v-else>
      <div class="li">它刚装好时什么都没限制。按上面的规定逐项定好，再用昨晚的 {{ data.count[0] }} 件试跑。</div>
      <div v-for="k in data.knobs" :key="k.k" class="panel">
        <div class="dh">{{ k.name }}</div>
        <div :class="short(k) ? 'grid' : 'col'"><div v-for="o in k.opts" :key="o[0]" :class="['op', { mid: short(k), on: ans.cfg[k.k] === o[0] }]" :data-op="`${k.k}-${o[0]}`" @click="set(k.k, o[0])">{{ o[1] }}</div></div>
      </div>
      <div class="li">交卷后办的是今晚的 {{ data.count[1] }} 件，会有昨晚没出现过的情况，也可能更复杂。请按规定来定，不要只看试跑结果。</div>
      <div class="bt go" data-op="run" @click="run">{{ busy ? '正在跑…' : '用昨晚的任务试跑' }}</div>
      <div v-if="err" class="er">{{ err }}</div>
      <div v-if="res" ref="out" class="panel" data-op="res">
        <div class="now"><span v-for="s in runSum(res)" :key="s" class="chip">{{ s }}</span></div>
        <div v-if="used !== JSON.stringify(ans.cfg)" class="li">设置改过了，要重新试跑。</div>
        <div v-if="data.hard" class="li">这一关不告诉你实际结果，请点开每一件看经过。</div>
        <AgentRows :rows="res.rows" />
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import AgentRows from './AgentRows.vue'
import AgentSteps from './AgentSteps.vue'
import { recDone, runSum } from '../utils/simAgent.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const full = computed(() => !!props.data.knobs)
const step = ref(0)
const cur = ref(0)
const res = ref(null)
const used = ref('')
const busy = ref(false)
const err = ref('')
const top = ref(null)
const out = ref(null)
const rec = computed(() => props.data.recs[cur.value])
const mine = computed(() => props.ans.recs[rec.value.id])
const short = (k) => k.opts.every((o) => o[1].length <= 6)
const see = (el) => nextTick(() => el.value && el.value.scrollIntoView({ behavior: 'smooth', block: 'start' }))

function go(i) { step.value = i; err.value = ''; emit('fx', 'tap') }
function turn(i) { cur.value = i; emit('fx', 'tap'); see(top) }
function put(v) { if (!props.locked) { props.ans.recs[rec.value.id] = v; emit('fx', 'tap') } }
function judge(ok) { put(ok ? { ok: true } : { step: null, why: null, ...(mine.value && !mine.value.ok ? mine.value : {}), ok: false }) }
function mark(i) { put({ why: null, ...(mine.value && !mine.value.ok ? mine.value : {}), ok: false, step: i }) }
function why(id) { put({ ...mine.value, why: id }) }
function set(k, v) { if (!props.locked) { props.ans.cfg[k] = v; emit('fx', 'tap') } }
async function run() {
  if (busy.value || props.locked || !props.measure) return
  busy.value = true
  err.value = ''
  try {
    const sent = JSON.stringify(props.ans.cfg)
    res.value = await props.measure({ op: 'run', ans: JSON.parse(JSON.stringify(props.ans)) })
    used.value = sent
    emit('fx', 'snap')
    see(out)
  } catch (e) { err.value = e.message } finally { busy.value = false }
}
</script>

<style scoped>
.ag { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .pills { display: flex; gap: 8px; } .pills { flex-wrap: wrap; } .tab, .pill { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; white-space: nowrap; cursor: pointer; } .pill { min-width: 84px; font-size: 13px; } .tab.on, .pill.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; scroll-margin-top: 60px; } .dh { font-weight: 700; font-size: 14px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; } .er { font-size: 14px; color: #ffb199; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); } .op.mid { justify-content: center; text-align: center; padding: 6px 4px; }
.two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; } .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(72px, 1fr)); gap: 6px; } .col { display: flex; flex-direction: column; gap: 6px; }
.bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; }
.now { display: flex; flex-wrap: wrap; gap: 6px; } .chip { padding: 3px 10px; border-radius: 8px; background: rgba(255,255,255,.14); }
</style>
