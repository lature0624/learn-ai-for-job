<!-- M17-12b AI 腳本把關（B1-1，2026-12-14）：① 按客戶的話逐項寫清給 AI 的要求（初稿會跟著變）；② 逐格審 AI 初稿：點台詞或畫面，選理由、換一句，再調秒數。
     作答中不提示對錯；入門關只審台詞；高手關不顯示每句要說多久。 -->
<template>
  <div class="draft">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 给 AI 提要求', '② 审初稿']" :key="n" :class="['tab', { on: step === i, off: i === 1 && !ready }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <div class="panel">
      <div class="dh fold" data-op="info" @click="open = !open"><span>{{ full ? '客户说的、评论和产品资料' : '评论和产品资料' }}</span><em>{{ open ? '收起' : '展开' }}</em></div>
      <template v-if="open">
        <div v-if="data.brief" class="say">{{ data.brief }}</div>
        <div class="sh">买家评论（被问到的次数）</div>
        <div v-for="a in data.asks" :key="a[0]" class="kv"><span>{{ a[0] }}</span><b>{{ a[1] }} 次</b></div>
        <div class="sh">产品资料</div>
        <div v-for="f in data.facts" :key="f[0]" class="kv"><span>{{ f[0] }}</span><b>{{ f[1] }}</b></div>
      </template>
    </div>

    <template v-if="step === 0">
      <div v-for="s in data.slots" :key="s.id" class="panel">
        <div class="dh">{{ s.name }}</div>
        <div v-for="o in s.opts" :key="o.id" :class="['op', { on: ans.ask[s.id] === o.id }]" :data-op="o.id" @click="setAsk(s.id, o.id)">{{ o.text }}</div>
      </div>
      <div :class="['go', { dim: !ready }]" data-op="write" @click="write">{{ ready ? '让 AI 写初稿' : `还有 ${left} 项没写` }}</div>
    </template>

    <template v-else>
      <div class="ai"><b>AI</b><span>初稿写好了。资料和时长我都核对过，可以直接使用。</span></div>
      <div v-for="(n, i) in data.names" :key="`${n}${stamp}`" class="panel cell" :style="{ animationDelay: `${i * 0.12}s` }">
        <div class="top"><b>{{ n }}</b><div v-if="full" class="sec"><div class="st" :data-op="`sec-${i}-`" @click="nudge(i, -0.5)">−</div><span :data-op="`sec-${i}`">{{ sec[i].toFixed(1) }} 秒</span><div class="st" :data-op="`sec-${i}+`" @click="nudge(i, 0.5)">＋</div></div></div>
        <div class="row">
          <div class="th"><StoryFrame :pic="item(`p${i}`)" :cell="item(`p${i}`).cell" /></div>
          <div class="txs">
            <div v-for="p in full ? [`l${i}`, `p${i}`] : [`l${i}`]" :key="p" :class="['tx', { cur: cur === p, ed: isNew(p) }]" :data-op="`part-${p}`" @click="pick(p)">
              <i>{{ p[0] === 'l' ? '台词' : '画面' }}{{ isNew(p) ? ' · 已改' : '' }}</i>
              <s v-if="isNew(p)">{{ itemOf(data, p, parts[p]).text }}</s>
              <span>{{ item(p).text }}</span>
            </div>
            <div v-if="!full" class="pt">画面：{{ item(`p${i}`).text }}</div>
          </div>
        </div>
        <div v-if="full && !hard" class="li">这句大约要说 {{ needSec(item(`l${i}`).text, data.rate).toFixed(1) }} 秒</div>
        <div v-if="cur && cur[1] === String(i)" class="fix">
          <div class="sh">哪里有问题</div>
          <div class="chips"><div v-for="w in data.why[cur[0] === 'p' ? 'pic' : 'line']" :key="w[0]" :class="['chip', { on: why[cur] === w[0] }]" :data-op="`why-${w[0]}`" @click="setWhy(w[0])">{{ w[1] }}</div></div>
          <div class="sh">换成</div>
          <div v-for="x in data.pool[cur].filter((y) => y.id !== parts[cur])" :key="x.id" :class="['op', { on: nowOf(ans, parts, cur) === x.id }]" :data-op="x.id" @click="setTo(x.id)">
            <div v-if="x.img" class="mini"><StoryFrame :pic="x" :cell="x.cell" /></div><span>{{ x.text }}</span>
          </div>
          <div class="two"><div class="bt" data-op="keep" @click="keep">保留原稿</div><div class="bt" data-op="done" @click="cur = ''">收起</div></div>
        </div>
      </div>
      <div v-if="full" class="panel total" data-op="total">一共 <b>{{ sumSec(sec) }} 秒</b>，客户要 {{ data.low }}～{{ data.cap }} 秒</div>
    </template>

    <div class="panel"><div class="dh">要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import StoryFrame from './StoryFrame.vue'
import { asked, changed, draftOf, itemOf, needSec, nowOf, stepSec, sumSec } from '../utils/simDraft.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const full = computed(() => props.data.slots.length > 0)
const hard = computed(() => props.data.level === 3)
const ready = computed(() => asked(props.data, props.ans.ask))
const left = computed(() => props.data.slots.filter((s) => !props.ans.ask[s.id]).length)
const step = ref(full.value && !Object.keys(props.ans.edits).length ? 0 : 1)
const open = ref(true)
const cur = ref('')
const stamp = ref(0)
const why = reactive(Object.fromEntries(Object.entries(props.ans.edits).map(([p, e]) => [p, e.why])))
const made = computed(() => draftOf(props.data, props.ans.ask))
const parts = computed(() => made.value.parts)
const sec = computed(() => props.ans.sec || made.value.sec)
const isNew = (p) => changed(props.ans, parts.value, p)
const item = (p) => itemOf(props.data, p, nowOf(props.ans, parts.value, p))

function go(i) { if (i === 1 && !ready.value) return; step.value = i; cur.value = ''; emit('fx', 'tap') }
function setAsk(k, id) {
  if (props.locked || props.ans.ask[k] === id) return
  props.ans.ask[k] = id
  if (k === 'time') props.ans.sec = null     // 時長要求變了，AI 會重排秒數
  emit('fx', 'snap')
}
function write() { if (!ready.value) return; stamp.value++; step.value = 1; emit('fx', 'ok'); if (typeof window !== 'undefined') window.scrollTo(0, 0) }
function pick(p) { if (props.locked) return; cur.value = cur.value === p ? '' : p; emit('fx', 'tap') }
function setWhy(w) { if (props.locked) return; why[cur.value] = why[cur.value] === w ? '' : w; if (props.ans.edits[cur.value]) props.ans.edits[cur.value].why = why[cur.value]; emit('fx', 'tap') }
function setTo(id) { if (props.locked) return; props.ans.edits[cur.value] = { to: id, why: why[cur.value] || '' }; emit('fx', 'snap') }
function keep() { if (props.locked) return; delete props.ans.edits[cur.value]; why[cur.value] = ''; emit('fx', 'tap') }
function nudge(i, d) { if (props.locked) return; const s = [...sec.value]; s[i] = stepSec(s[i], d, props.data.sec_range); props.ans.sec = s; emit('fx', 'tap') }
</script>

<style scoped>
.draft { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .tab.off { opacity: .5; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; }
.fold { display: flex; justify-content: space-between; align-items: center; min-height: 32px; cursor: pointer; } .fold em { font-style: normal; font-weight: 400; font-size: 13px; color: #ffd166; }
.say { padding: 10px 12px; border-radius: 4px 12px 12px 12px; background: #e8edf8; color: #1a1f26; font-size: 14px; line-height: 1.7; } .sh { font-size: 13px; font-weight: 700; color: #ffd166; margin-top: 4px; }
.kv { display: flex; justify-content: space-between; gap: 12px; line-height: 1.6; } .kv b { text-align: right; font-weight: 600; } .kv span { flex-shrink: 0; max-width: 70%; }
.op { min-height: 44px; display: flex; align-items: center; gap: 10px; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); font-weight: 700; } .mini { width: 40px; flex-shrink: 0; }
.go { min-height: 48px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 16px; cursor: pointer; } .go.dim { opacity: .5; }
.ai { display: flex; gap: 10px; align-items: center; font-size: 14px; line-height: 1.6; } .ai b { width: 36px; height: 36px; flex-shrink: 0; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: #38bdf8; color: #0a1020; } .ai span { padding: 8px 12px; border-radius: 4px 12px 12px 12px; background: rgba(56,189,248,.2); }
.cell { animation: in .35s both; } @keyframes in { from { opacity: 0; transform: translateY(8px); } } @media (prefers-reduced-motion: reduce) { .cell { animation: none; } }
.top { display: flex; justify-content: space-between; align-items: center; min-height: 32px; } .top > b { font-size: 15px; } .sec { display: flex; align-items: center; gap: 6px; font-size: 14px; } .sec span { min-width: 54px; text-align: center; } .st { width: 44px; height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 18px; cursor: pointer; user-select: none; -webkit-user-select: none; }
.row { display: flex; gap: 10px; } .th { width: 66px; flex-shrink: 0; } .txs { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.tx { min-height: 44px; padding: 6px 10px; box-sizing: border-box; border-radius: 8px; background: rgba(255,255,255,.08); border: 2px solid transparent; display: flex; flex-direction: column; gap: 2px; font-size: 14px; line-height: 1.5; cursor: pointer; } .tx i { font-style: normal; font-size: 12px; color: #9fb0cc; } .tx s { font-size: 13px; color: #b9c6de; } .tx.ed i { color: #7ee2a8; } .tx.cur { border-color: #ffd166; } .pt { font-size: 13px; line-height: 1.6; color: #cfd8ea; }
.fix { display: flex; flex-direction: column; gap: 8px; padding-top: 8px; border-top: 1px solid rgba(255,255,255,.15); } .chips { display: flex; flex-wrap: wrap; gap: 8px; } .chip { min-height: 44px; display: flex; align-items: center; padding: 4px 12px; box-sizing: border-box; border-radius: 22px; background: rgba(255,255,255,.14); font-size: 13px; line-height: 1.4; cursor: pointer; } .chip.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; }
.total { display: block; font-size: 15px; } .total b { color: #ffd166; }
</style>
