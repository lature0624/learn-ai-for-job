<!-- M17-9③ SQL 取數（F0-2，2026-12-19）：看表結構 → 逐題寫查詢（可點按鈕插入）→ 運行看結果。查詢在服務端沙箱執行，作答中只給結果，不判對錯。 -->
<template>
  <div class="sq">
    <div class="panel">
      <div class="dh">四张表</div>
      <div class="pills"><div v-for="(x, i) in data.tables" :key="x.name" :class="['pill', { on: tab === i }]" :data-op="`tab-${x.name}`" @click="tab = i; emit('fx', 'tap')"><b>{{ x.name }}</b><span>{{ x.n }} 行</span></div></div>
      <div v-for="c in t.cols" :key="c[0]" class="li"><b class="mono">{{ c[0] }}</b>　{{ c[1] }}</div>
      <div class="li">前 {{ t.rows.length }} 行：</div>
      <div class="scroll"><table><thead><tr><th v-for="c in t.cols" :key="c[0]">{{ c[0] }}</th></tr></thead><tbody><tr v-for="(r, i) in t.rows" :key="i"><td v-for="(v, j) in r" :key="j" :class="{ nil: v === null }">{{ cellText(v) }}</td></tr></tbody></table></div>
      <div class="fold" data-op="law" @click="rules = !rules"><span class="dh">约定</span><span>{{ rules ? '收起' : '展开' }}</span></div>
      <template v-if="rules"><div v-for="s in data.law" :key="s" class="li">· {{ s }}</div></template>
      <div v-if="data.known" class="note" data-op="known">{{ data.known }}</div>
    </div>

    <div class="panel">
      <div class="pills"><div v-for="(x, i) in data.tasks" :key="i" :class="['pill', { on: cur === i }]" :data-op="`task-${i}`" @click="go(i)"><b>第 {{ i + 1 }} 题</b><span>{{ state(i) }}</span></div></div>
      <div class="dh">{{ q.name }}</div>
      <div class="ask">{{ q.text }}</div>
      <div class="li">按顺序输出 {{ q.cols.length }} 列：{{ q.cols.join('、') }}</div>
      <div v-if="q.tip" class="li">提示：{{ q.tip }}</div>
      <div v-if="q.draft" class="note">{{ q.draft === 'ai' ? '下面是 AI 写的查询，能运行，但数不对。找出哪里错了，改对它。' : '下面已经写好一半，能运行，但还不符合要求。接着改。' }}</div>
      <textarea v-model="ans.sql[cur]" class="ta" data-op="sql" :disabled="locked" :maxlength="2000" :cursor-spacing="20" placeholder="在这里写查询，如 SELECT COUNT(*) FROM orders" @input="mark" @blur="mark" />
      <div class="two"><div class="bt go" data-op="run" @click="run">{{ busy ? '运行中…' : '运行' }}</div><div class="bt" data-op="reset" @click="reset">{{ q.draft ? '恢复初稿' : '清空' }}</div></div>
      <div v-if="fail" class="warn">{{ fail }}</div>
      <template v-if="out">
        <div v-if="out.err" class="warn" data-op="err">{{ out.err }}</div>
        <template v-else>
          <div class="li" data-op="count">共 {{ out.n }} 行{{ out.n > out.rows.length ? `，只显示前 ${out.rows.length} 行` : '' }}。{{ stale ? '之后又改过，要重新运行。' : '' }}</div>
          <div :class="['scroll', { old: stale }]" data-op="out"><table><thead><tr><th v-for="(c, i) in out.cols" :key="i">{{ c }}</th></tr></thead><tbody><tr v-for="(r, i) in out.rows" :key="i"><td v-for="(v, j) in r" :key="j" :class="{ nil: v === null }">{{ cellText(v) }}</td></tr></tbody></table></div>
        </template>
      </template>
      <div class="fold" data-op="keys" @click="keys = !keys"><span class="dh">点一下插入</span><span>{{ keys ? '收起' : '展开' }}</span></div>
      <template v-if="keys">
        <div class="li">表和 {{ t.name }} 的列（在上面换表）</div>
        <div class="chips"><div v-for="x in data.tables" :key="x.name" class="chip tb" :data-op="`ins-${x.name}`" @click="put(x.name)">{{ x.name }}</div><div v-for="c in t.cols" :key="c[0]" class="chip" :data-op="`col-${c[0]}`" @click="put(c[0])">{{ c[0] }}</div></div>
        <div class="li">关键字和函数</div>
        <div class="chips"><div v-for="w in [...WORDS, ...FUNCS]" :key="w" class="chip" :data-op="`word-${w}`" @click="put(w)">{{ w }}</div></div>
        <div class="li">符号</div>
        <div class="chips"><div v-for="w in MARKS" :key="w" class="chip" :data-op="`mark-${w}`" @click="put(w)">{{ w }}</div><div class="chip" data-op="line" @click="put('\n')">换行</div></div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { FUNCS, MARKS, WORDS, cellText, insertAt } from '../utils/simSql.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, measure: { type: Function, default: null }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const tab = ref(Math.max(0, props.data.tables.findIndex((x) => x.name === 'orders')))
const cur = ref(0)
const rules = ref(true)
const keys = ref(props.data.level === 1)
const busy = ref(false)
const fail = ref('')
const outs = reactive({})            // 每題最近一次的結果和當時的查詢
const at = reactive({})              // 每題的光標位置
const t = computed(() => props.data.tables[tab.value])
const q = computed(() => props.data.tasks[cur.value])
const out = computed(() => outs[cur.value]?.r || null)
const stale = computed(() => !!out.value && outs[cur.value].sql !== props.ans.sql[cur.value])
const state = (i) => (!props.ans.sql[i].trim() ? '未写' : !outs[i] ? '未运行' : outs[i].sql !== props.ans.sql[i] ? '改过未运行' : outs[i].r.err ? '有报错' : '已运行')

function go(i) { cur.value = i; fail.value = ''; emit('fx', 'tap') }
function mark(e) { if (Number.isFinite(e?.detail?.cursor)) at[cur.value] = e.detail.cursor }
function put(w) {
  if (props.locked) return
  const r = insertAt(props.ans.sql[cur.value], at[cur.value], w)
  if (r.text.length > 2000) return
  props.ans.sql[cur.value] = r.text
  at[cur.value] = r.pos
  emit('fx', 'tap')
}
function reset() {
  if (props.locked) return
  props.ans.sql[cur.value] = props.data.init.sql[cur.value]
  delete at[cur.value]
  emit('fx', 'tap')
}
async function run() {
  if (busy.value || props.locked || !props.measure) return
  busy.value = true
  fail.value = ''
  const i = cur.value
  const now = JSON.parse(JSON.stringify(props.ans))
  try {
    outs[i] = { r: await props.measure({ op: 'run', part: i, ans: now }), sql: now.sql[i] }
    emit('fx', 'snap')
  } catch (e) { fail.value = `${e.message}，没有运行成，请再点一次。` } finally { busy.value = false }
}
</script>

<style scoped>
.sq { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; } .mono { font-family: ui-monospace, Menlo, Consolas, monospace; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); display: flex; flex-direction: column; gap: 8px; min-width: 0; } .dh { font-weight: 700; font-size: 14px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; overflow-wrap: anywhere; } .ask { font-size: 15px; line-height: 1.7; }
.note { padding: 8px 10px; border-radius: 8px; background: rgba(255,209,102,.16); font-size: 13px; line-height: 1.7; } .warn { padding: 8px 10px; border-radius: 8px; background: rgba(255,138,122,.18); font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; }
.fold { min-height: 44px; display: flex; align-items: center; justify-content: space-between; font-size: 13px; cursor: pointer; }
.pills { display: flex; flex-wrap: wrap; gap: 8px; } .pill { flex: 1; min-width: 72px; min-height: 48px; padding: 6px; box-sizing: border-box; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 12px; cursor: pointer; } .pill b { font-size: 14px; } .pill.on { background: #ffd166; color: #1a1f26; }
.scroll { overflow-x: auto; border-radius: 8px; background: #0b1220; } .scroll.old { opacity: .55; } table { border-collapse: collapse; font-size: 13px; min-width: 100%; } th, td { padding: 7px 10px; text-align: left; white-space: nowrap; border-bottom: 1px solid rgba(255,255,255,.1); } th { color: #9fb0cc; font-weight: 600; } td.nil { color: #8e9ab3; font-style: italic; }
.ta { width: 100%; height: 190px; padding: 10px; box-sizing: border-box; border-radius: 10px; background: #0b1220; color: #e8edf8; border: 1px solid rgba(255,255,255,.28); font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 16px; line-height: 1.5; }
.two { display: grid; grid-template-columns: 2fr 1fr; gap: 8px; } .bt { min-height: 44px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; border-radius: 10px; font-size: 14px; background: rgba(255,255,255,.16); cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; } .chip { min-height: 44px; min-width: 44px; padding: 4px 10px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; border-radius: 8px; background: rgba(255,255,255,.12); font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 13px; cursor: pointer; user-select: none; -webkit-user-select: none; } .chip.tb { background: rgba(56,189,248,.28); }
</style>
