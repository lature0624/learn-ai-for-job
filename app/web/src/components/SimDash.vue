<!-- M17-9③ 看板把關（F0-4，2026-12-19）：看板上點一張卡片 → 對照源數據 → 改圖表類型、縱軸、單位、標題、數字，圖即時重畫。作答中不判對錯。 -->
<template>
  <div class="db">
    <div class="panel">
      <div class="dh">AI 做的看板</div>
      <div v-if="data.told" class="note">{{ data.told }}</div>
      <div class="grid">
        <div v-for="(c, i) in data.cards" :key="c.kind" :class="['card', { on: cur === i }]" :data-op="`card-${i}`" @click="open(i)">
          <div class="cn">{{ c.name }}</div>
          <DashChart :card="c" :a="ans.cards[i]" mini />
          <div class="st">{{ changed(ans.cards[i], data.init.cards[i]) ? '已改' : seen[i] ? '看过' : '未看' }}</div>
        </div>
      </div>
    </div>

    <div class="panel">
      <div class="dh">{{ c.name }}</div>
      <div class="li">要回答的问题：{{ c.ask }}</div>
      <div class="paper" data-op="paper"><DashChart :card="c" :a="a" /></div>
      <div class="li"><b>源数据：{{ c.table.name }}</b><br />{{ c.table.note }}</div>
      <div class="scroll"><table><thead><tr><th v-for="x in c.table.cols" :key="x">{{ x }}</th></tr></thead><tbody><tr v-for="r in c.table.rows" :key="r[0]"><td v-for="(v, j) in r" :key="j">{{ v }}</td></tr></tbody></table></div>
    </div>

    <div class="panel">
      <div class="two"><div class="dh">改这张卡片</div><div class="bt sm" data-op="reset" @click="reset">恢复初稿</div></div>
      <div v-if="c.kpi" class="line"><span>数字（保留 1 位小数）</span><input class="in" type="digit" :value="shown('val', a.val)" :disabled="locked" data-op="val" :maxlength="9" @input="type('val', $event)" @blur="delete txt[`${cur}-val`]" /><span>{{ c.unit }}</span></div>
      <template v-else>
        <template v-if="has('title')"><div class="li">标题</div><div class="col"><div v-for="(s, i) in c.titles" :key="i" :class="['bt l', { on: a.title === i }]" :data-op="`title-${i}`" @click="set('title', i)">{{ s }}</div></div></template>
        <div class="li">图表类型</div>
        <div class="row"><div v-for="(n, k) in TYPE_NAME" :key="k" :class="['bt', { on: a.type === k }]" :data-op="`type-${k}`" @click="set('type', k)">{{ n }}</div></div>
        <template v-if="a.type !== 'pie'"><div class="li">纵轴</div><div class="row"><div :class="['bt', { on: a.zero }]" data-op="zero-1" @click="set('zero', true)">从 0 开始</div><div :class="['bt', { on: !a.zero }]" data-op="zero-0" @click="set('zero', false)">从接近最小值开始</div></div></template>
        <template v-if="has('tail')"><div class="li">{{ c.part }}</div><div class="row"><div v-for="(n, k) in TAIL_NAME" :key="k" :class="['bt', { on: a.tail === k }]" :data-op="`tail-${k}`" @click="set('tail', k)">{{ n }}</div></div></template>
        <div class="li">单位</div>
        <div class="row"><div v-for="u in c.units" :key="u" :class="['bt', { on: a.unit === u }]" :data-op="`unit-${u}`" @click="set('unit', u)">{{ u }}</div></div>
        <div class="li">图上的数字（1 万 = 10000；按源数据四舍五入到 1 位小数）</div>
        <div class="nums"><div v-for="(n, i) in c.labels" :key="n" class="line"><span>{{ n }}</span><input class="in" type="digit" :value="shown(i, a.vals[i])" :disabled="locked" :data-op="`v-${i}`" :maxlength="9" @input="type(i, $event)" @blur="delete txt[`${cur}-${i}`]" /></div></div>
      </template>
      <div v-if="cur < data.cards.length - 1" class="bt go" data-op="next" @click="open(cur + 1)">看下一张</div>
    </div>

    <div v-if="data.law.length" class="panel"><div class="dh">看板规范</div><div v-for="(s, i) in data.law" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import DashChart from './DashChart.vue'
import { TAIL_NAME, TYPE_NAME, changed, readNum } from '../utils/simDash.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const cur = ref(0)
const seen = reactive({ 0: true })
const txt = reactive({})               // 正在輸入的原文，避免「12.」被改寫
const c = computed(() => props.data.cards[cur.value])
const a = computed(() => props.ans.cards[cur.value])
const has = (k) => c.value.ctl.includes(k)
const shown = (k, v) => txt[`${cur.value}-${k}`] ?? (v === null ? '' : String(v))

function open(i) { cur.value = i; seen[i] = true; emit('fx', 'tap') }
function set(k, v) { if (!props.locked) { a.value[k] = v; emit('fx', 'snap') } }
function type(k, ev) {
  if (props.locked) return
  const s = ev.detail?.value ?? ev.target.value
  txt[`${cur.value}-${k}`] = s
  if (k === 'val') a.value.val = readNum(s)
  else a.value.vals[k] = readNum(s)
}
function reset() {
  if (props.locked) return
  for (const k of Object.keys(txt)) if (k.startsWith(`${cur.value}-`)) delete txt[k]
  props.ans.cards[cur.value] = JSON.parse(JSON.stringify(props.data.init.cards[cur.value]))
  emit('fx', 'tap')
}
</script>

<style scoped>
.db { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); display: flex; flex-direction: column; gap: 8px; min-width: 0; } .dh { font-weight: 700; font-size: 14px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; overflow-wrap: anywhere; }
.note { padding: 8px 10px; border-radius: 8px; background: rgba(255,209,102,.16); font-size: 13px; line-height: 1.7; }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; } .card { padding: 8px 10px; border-radius: 10px; background: #fff; color: #191919; cursor: pointer; border: 3px solid transparent; min-width: 0; } .card.on { border-color: #ffd166; } .cn { font-size: 13px; font-weight: 700; } .st { font-size: 12px; color: #666; text-align: right; }
.paper { padding: 12px; border-radius: 10px; background: #fff; min-width: 0; }
.scroll { overflow-x: auto; border-radius: 8px; background: #0b1220; } table { border-collapse: collapse; font-size: 13px; min-width: 100%; } th, td { padding: 7px 10px; text-align: left; white-space: nowrap; border-bottom: 1px solid rgba(255,255,255,.1); } th { color: #9fb0cc; font-weight: 600; }
.two { display: flex; align-items: center; justify-content: space-between; gap: 8px; } .row { display: flex; flex-wrap: wrap; gap: 8px; } .row .bt { flex: 1; } .col { display: flex; flex-direction: column; gap: 8px; }
.bt { min-height: 44px; min-width: 56px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; text-align: center; border-radius: 10px; font-size: 14px; line-height: 1.5; background: rgba(255,255,255,.14); cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.l { justify-content: flex-start; text-align: left; } .bt.on { background: #ffd166; color: #1a1f26; } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; }
.nums { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; } .line { display: flex; align-items: center; gap: 8px; font-size: 13px; } .line span:first-child { flex: 1; } .in { width: 84px; height: 44px; padding: 0 8px; box-sizing: border-box; border-radius: 8px; background: #0b1220; color: #e8edf8; border: 1px solid rgba(255,255,255,.28); font-size: 16px; }
</style>
