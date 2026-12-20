<!-- M17-11③ 界面把關（G0-4，2026-12-20）：手機界面上點一處 → 換檢查方式看問題 → 改設定，界面即時變。作答中不判對錯。 -->
<template>
  <div class="ui">
    <div class="panel">
      <div v-if="data.told" class="note">{{ data.told }}</div>
      <div class="row"><div v-for="(n, k) in VIEWS" :key="k" :class="['bt', { on: view === k }]" :data-op="`view-${k}`" @click="look(k)">{{ n }}</div></div>
      <div :class="['phone', { gray: view === 'gray' }]" :style="{ background: data.page }" data-op="phone">
        <div class="bar">{{ data.app }}</div>
        <div v-for="(q, i) in data.parts" :key="q.kind" :class="['pick', { on: cur === i }]" :data-op="`part-${i}`" @click="open(i)"><UiPart :p="q" :a="ans.parts[i]" :view="view" /></div>
      </div>
    </div>

    <div class="panel">
      <div class="two"><div class="dh">{{ p.name }}{{ changed(a, data.init.parts[cur]) ? ' · 已改' : '' }}</div><div class="bt sm" data-op="reset" @click="reset">恢复原样</div></div>
      <div class="paper" :style="{ background: data.page }" data-op="paper"><UiPart :p="p" :a="a" :view="view" :class="{ gray: view === 'gray' }" /></div>
      <div v-for="r in readings(p, a, data.page)" :key="r.name" class="li">{{ r.name }}的对比度 <b data-op="ratio">{{ r.text }}</b></div>
      <template v-for="(vs, k) in p.opts" :key="k">
        <div class="li">{{ CTL[k] }}</div>
        <div :class="['row', { col: k === 'name' || k === 'err' }]">
          <div v-for="(v, j) in vs" :key="j" :class="['bt', { on: a[k] === v, clr: isClr(k) }]" :data-op="`${k}-${j}`" @click="set(k, v)"><i v-if="isClr(k)" class="sw" :style="{ background: v }" />{{ optText(k, v) }}</div>
        </div>
      </template>
      <div v-if="cur < data.parts.length - 1" class="bt go" data-op="next" @click="open(cur + 1)">看下一处</div>
    </div>

    <div v-if="data.law.length" class="panel"><div class="dh">客户的要求</div><div v-for="(s, i) in data.law" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import UiPart from './UiPart.vue'
import { CTL, VIEWS, changed, optText, readings } from '../utils/simUi.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const cur = ref(0)
const view = ref('normal')
const isClr = (k) => k === 'fg' || k === 'line'
const p = computed(() => props.data.parts[cur.value])
const a = computed(() => props.ans.parts[cur.value])

function open(i) { cur.value = i; emit('fx', 'tap') }
function look(k) { view.value = k; emit('fx', 'tap') }
function set(k, v) { if (!props.locked) { a.value[k] = v; emit('fx', 'snap') } }
function reset() { if (!props.locked) { props.ans.parts[cur.value] = { ...props.data.init.parts[cur.value] }; emit('fx', 'tap') } }
</script>

<style scoped>
.ui { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); display: flex; flex-direction: column; gap: 8px; min-width: 0; } .dh { font-weight: 700; font-size: 15px; } .li { font-size: 13px; line-height: 1.7; color: #cfd8ea; overflow-wrap: anywhere; } .li b { color: #ffd166; font-size: 16px; }
.note { padding: 8px 10px; border-radius: 8px; background: rgba(255,209,102,.16); font-size: 13px; line-height: 1.7; }
.phone { width: 100%; max-width: 320px; margin: 4px auto; padding: 0 6px 12px; box-sizing: border-box; border-radius: 20px; border: 6px solid #05080f; overflow: hidden; } .gray { filter: grayscale(1); } .bar { padding: 8px 0; text-align: center; font-size: 13px; color: #222222; border-bottom: 1px solid rgba(0,0,0,.12); margin-bottom: 6px; }
.pick { padding: 5px 6px; border-radius: 10px; border: 2px solid transparent; cursor: pointer; } .pick.on { border-color: #7b3ff2; }
.paper { padding: 10px; border-radius: 10px; min-width: 0; }
.two { display: flex; align-items: center; justify-content: space-between; gap: 8px; } .row { display: flex; flex-wrap: wrap; gap: 8px; } .row .bt { flex: 1; } .row.col { flex-direction: column; } .row.col .bt { flex: none; }
.bt { min-height: 44px; min-width: 56px; padding: 6px 10px; box-sizing: border-box; display: flex; align-items: center; justify-content: center; gap: 6px; text-align: center; border-radius: 10px; font-size: 14px; line-height: 1.4; background: rgba(255,255,255,.14); cursor: pointer; user-select: none; -webkit-user-select: none; overflow-wrap: anywhere; } .bt.clr { flex: 1 0 96px; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; } .bt.go { background: #38bdf8; color: #06121f; font-weight: 700; }
.sw { width: 20px; height: 20px; border-radius: 50%; border: 1px solid rgba(128,128,128,.8); flex-shrink: 0; }
</style>
