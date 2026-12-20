<!-- M17-11③ AI 頁面驗收（G1-3，2026-12-20）：換狀態看頁面 → 點一處 → 對照需求改設定，頁面即時變。作答中不判對錯。 -->
<template>
  <div class="aiui">
    <div class="panel">
      <div class="dh">需求</div>
      <div v-for="(s, i) in data.brief" :key="i" class="li">{{ i + 1 }}. {{ s }}</div>
      <div v-if="data.told" class="note">{{ data.told }}</div>
    </div>

    <div class="panel">
      <div class="row"><div v-for="k in viewsOf(data.parts)" :key="k" :class="['bt', { on: view === k }]" :data-op="`view-${k}`" @click="look(k)">{{ VIEWS[k] }}</div></div>
      <div class="phone" data-op="phone">
        <div class="bar">{{ data.app }} · {{ data.title }}</div>
        <div v-for="i in shown(data.parts, view)" :key="i" :class="['pick', { on: cur === i }]" :data-op="`part-${i}`" @click="open(i)"><AiuiPart :p="data.parts[i]" :a="ans.parts[i]" :long="view === 'long'" /></div>
      </div>
    </div>

    <div class="panel">
      <div class="two"><div class="dh">{{ p.name }}{{ changed(a, data.init.parts[cur]) ? ' · 已改' : '' }}</div><div class="bt sm" data-op="reset" @click="reset">恢复原样</div></div>
      <div class="paper"><AiuiPart :p="p" :a="a" :long="view === 'long'" /></div>
      <template v-for="(vs, k) in p.opts" :key="k">
        <div class="li">{{ ctlName(p, k) }}</div>
        <div :class="['row', { col: k === 'msg' || k === 'act' }]"><div v-for="(v, j) in vs" :key="j" :class="['bt', { on: a[k] === v }]" :data-op="`${k}-${j}`" @click="set(k, v)">{{ optText(k, v) }}</div></div>
      </template>
      <div v-if="cur < data.parts.length - 1" class="bt go" data-op="next" @click="next">看下一处</div>
    </div>

    <div v-if="data.law.length" class="panel"><div class="dh">设计规则</div><div v-for="(s, i) in data.law" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import AiuiPart from './AiuiPart.vue'
import { VIEWS, ctlName, optText, shown, viewsOf } from '../utils/simAiui.js'
import { changed } from '../utils/simUi.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const cur = ref(shown(props.data.parts, 'normal')[0])
const view = ref('normal')
const p = computed(() => props.data.parts[cur.value])
const a = computed(() => props.ans.parts[cur.value])

function open(i) { cur.value = i; emit('fx', 'tap') }
function look(k) { view.value = k; const s = shown(props.data.parts, k); if (!s.includes(cur.value)) cur.value = s[0]; emit('fx', 'tap') }
function next() { view.value = props.data.parts[cur.value + 1].view; open(cur.value + 1) }
function set(k, v) { if (!props.locked) { a.value[k] = v; emit('fx', 'snap') } }
function reset() { if (!props.locked) { props.ans.parts[cur.value] = { ...props.data.init.parts[cur.value] }; emit('fx', 'tap') } }
</script>

<style scoped>
.aiui { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); display: flex; flex-direction: column; gap: 8px; min-width: 0; } .dh { font-weight: 700; font-size: 15px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; overflow-wrap: anywhere; }
.note { padding: 8px 10px; border-radius: 8px; background: rgba(255,209,102,.16); font-size: 13px; line-height: 1.7; }
.phone { width: 100%; max-width: 320px; margin: 4px auto; padding: 0 6px 12px; box-sizing: border-box; border-radius: 20px; border: 6px solid #05080f; background: #ffffff; overflow: hidden; } .bar { padding: 8px 0; text-align: center; font-size: 13px; color: #222222; border-bottom: 1px solid rgba(0,0,0,.12); margin-bottom: 6px; }
.pick { padding: 6px; border-radius: 10px; border: 2px solid transparent; cursor: pointer; min-height: 32px; box-sizing: border-box; } .pick.on { border-color: #7b3ff2; }
.paper { padding: 10px; border-radius: 10px; min-width: 0; background: #ffffff; }
.two { display: flex; align-items: center; justify-content: space-between; gap: 8px; } .row { display: flex; flex-wrap: wrap; gap: 8px; } .row .bt { flex: 1; } .row.col { flex-direction: column; } .row.col .bt { flex: none; }
.bt { min-height: 44px; min-width: 56px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; text-align: center; border-radius: 10px; font-size: 14px; line-height: 1.4; background: rgba(255,255,255,.14); cursor: pointer; user-select: none; -webkit-user-select: none; overflow-wrap: anywhere; } .bt.on { background: #ffd166; color: #1a1f26; } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; }
</style>
