<!-- M17-12b AI 固件把關（C1-1，2026-12-14）：① 逐行看 AI 寫的代碼，有 ✎ 的行可以換寫法；② 接信號發生器試運行，看波形和串口記錄，和 AI 初稿對照；
     ③ 挑幾條上板必測的用例。作答中只給波形和記錄，不判對錯。入門關沒有 ③；高手關沒有串口記錄。 -->
<template>
  <div :class="['aifw', { first: step === 0 }]">
    <div class="say"><b>AI</b><span>{{ data.name }}的固件写好了，逻辑都检查过，测试也全部通过，可以直接烧录。</span></div>
    <div class="tabs"><div v-for="(n, i) in names" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="step === 0">
      <div class="code">
        <template v-for="x in view" :key="x.n">
          <div :class="['ln', { can: x.slot >= 0, ch: x.changed, on: open === x.slot && x.slot >= 0 }]" :data-op="x.slot >= 0 ? `line-${x.slot}` : null" @click="tap(x)">
            <span class="no">{{ x.n }}</span><span class="tx" :style="{ paddingLeft: `${x.pad * 6}px` }">{{ x.text || ' ' }}</span><span class="ed">{{ x.slot < 0 ? '' : x.changed ? '已改' : '✎' }}</span>
          </div>
          <div v-if="open === x.slot && x.slot >= 0" class="opts">
            <div v-for="(o, j) in data.slots[x.slot].opts" :key="j" :class="['op', { on: ans.sel[x.slot] === j }]" :data-op="`opt-${x.slot}-${j}`" @click="pick(x.slot, j)"><span>{{ o.trim() }}</span><em v-if="data.slots[x.slot].now === j">AI 写的</em></div>
          </div>
        </template>
      </div>
      <div class="li sm">点有 ✎ 的行，可以换成别的写法。{{ data.count ? `这份代码有 ${data.count} 行不对。` : '不对的不止一行。' }}有的写法不同、效果一样，不用改。现在改了 {{ changedN(data, ans.sel) }} 行。</div>
    </template>

    <template v-if="step === 1">
      <div class="panel">
        <div class="dh">选一个用例运行</div>
        <div class="li">测试台用信号发生器代替传感器，跑的就是你现在这份代码。对不对，要自己和客户需求比。</div>
        <div v-for="c in data.tests" :key="c.id" :class="['op', 'ts', { on: res && res.c.id === c.id }]" :data-op="`run-${c.id}`" @click="start(c)"><div><b>{{ c.name }}</b><span>{{ c.desc }}</span></div><em>{{ uptime(c.t0) }}</em></div>
      </div>
      <div v-if="res" ref="out" class="panel" data-op="result">
        <div class="dh">{{ res.c.name }}</div>
        <div class="now"><span class="tm">第 {{ (k / 10).toFixed(1) }} 秒</span><span v-for="x in stateAt(data, res, k)" :key="x.name" :class="['chip', { on: x.on }]">{{ x.name }} {{ x.text }}</span></div>
        <AifwTrace :d="data" :r="res" :k="k" @seek="seek" />
        <div class="four"><div v-for="x in [[-50, '−5 秒'], [-5, '−0.5 秒'], [5, '+0.5 秒'], [50, '+5 秒']]" :key="x[0]" class="bt" :data-op="`seek${x[0]}`" @click="seek(k + x[0])">{{ x[1] }}</div></div>
      </div>
      <div v-if="res && data.log" class="panel">
        <div class="dh">串口记录</div>
        <div class="log" data-op="log"><div v-for="x in log.rows" :key="x.t"><b>{{ x.t }} 秒</b>{{ x.text }}</div><div v-if="log.more > 0">……后面还变化了 {{ log.more }} 次</div></div>
      </div>
      <div v-if="!data.log" class="li sm">这一关串口坏了，没有记录，只能看波形。</div>
    </template>

    <div v-if="step === 2" class="panel">
      <div class="dh">上板用例</div>
      <div class="li">改好的固件还要在真板上测。时间有限，最多选 {{ data.pick }} 条。选出来的用例要能把你找到的每一处错都测出来：如果以后有人把其中任何一行改回去，测试会不通过。</div>
      <div v-for="c in data.tests" :key="c.id" :class="['op', 'ts', { on: ans.tests.includes(c.id) }]" :data-op="`test-${c.id}`" @click="toggle(c.id)"><div><b>{{ c.name }}</b><span>{{ c.desc }}</span></div><em>{{ ans.tests.includes(c.id) ? '已选' : uptime(c.t0) }}</em></div>
      <div class="li">已选 {{ ans.tests.length }} / {{ data.pick }}</div>
    </div>

    <div class="panel need"><div class="dh">客户需求 · {{ data.name }}</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel need"><div class="dh">接线和器件资料</div><div v-for="s in data.facts" :key="s" class="li">· {{ s }}</div></div>
    <div class="panel"><div class="dh">看代码的常识</div><div v-for="s in TIPS" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import AifwTrace from './AifwTrace.vue'
import { changedN, codeView, logOf, stateAt, trial, uptime } from '../utils/simAifw.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const TIPS = ['loop() 会一遍又一遍地跑，大约每 0.1 秒一次；变量会记住上一次的值', 'millis() 是开机到现在的毫秒数，1 秒是 1000；大约 49.7 天数满后从 0 重新开始', '两个整数相除，小数会直接去掉：3 / 4 得 0',
  'uint16_t 只能存 0 到 65535；int16_t 能存负数；unsigned long 能存到大约 43 亿', '&& 是“并且”，|| 是“或者”，! 是“不是”，条件 ? 甲 : 乙 是“成立用甲，不成立用乙”']
const names = computed(() => ['① 看代码', '② 试运行', ...(props.data.pick ? ['③ 上板用例'] : [])])
const step = ref(0)
const open = ref(-1)
const res = ref(null)
const k = ref(0)
const out = ref(null)
const view = computed(() => codeView(props.data, props.ans.sel))
const log = computed(() => logOf(props.data, res.value))
let raf = 0

function go(i) { cancelAnimationFrame(raf); step.value = i; res.value = null; open.value = -1; emit('fx', 'tap') }
function tap(x) { if (x.slot >= 0) { open.value = open.value === x.slot ? -1 : x.slot; emit('fx', 'tap') } }
function pick(i, j) { if (!props.locked) { props.ans.sel[i] = j; emit('fx', 'tap') } }
function toggle(id) {
  if (props.locked) return
  const t = props.ans.tests, i = t.indexOf(id)
  if (i >= 0) t.splice(i, 1)
  else if (t.length < props.data.pick) t.push(id)
  else { emit('fx', 'warn'); return }
  emit('fx', 'tap')
}
function seek(v) { cancelAnimationFrame(raf); k.value = Math.min(res.value.n - 1, Math.max(0, v)) }
function start(c) {
  cancelAnimationFrame(raf)
  res.value = trial(props.data, props.ans.sel, c)
  k.value = 0
  emit('fx', 'tap')
  nextTick(() => out.value && out.value.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  const t0 = performance.now(), n = res.value.n
  const loop = (now) => { k.value = Math.max(0, Math.min(n - 1, Math.floor((now - t0) / 3000 * n))); if (k.value < n - 1) raf = requestAnimationFrame(loop) }   // 3 秒播完
  raf = requestAnimationFrame(loop)
}
onBeforeUnmount(() => cancelAnimationFrame(raf))
</script>

<style scoped>
.aifw { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.first .say, .first .tabs { order: -2; } .first .need { order: -1; }
.say { display: flex; gap: 10px; align-items: flex-start; font-size: 14px; line-height: 1.6; } .say b { flex: none; width: 36px; height: 36px; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: #7c5cff; color: #fff; font-size: 13px; } .say span { padding: 8px 12px; border-radius: 4px 14px 14px 14px; background: rgba(255,255,255,.12); }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; white-space: nowrap; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.code { padding: 8px 0; border-radius: 12px; background: #0d1424; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 13px; line-height: 1.5; }
.ln { display: flex; align-items: flex-start; padding: 2px 8px 2px 0; } .no { flex: none; width: 30px; padding-right: 8px; box-sizing: border-box; text-align: right; color: #7f8ba3; font-size: 12px; line-height: 20px; } .tx { flex: 1; min-width: 0; white-space: pre-wrap; overflow-wrap: anywhere; } .ed { flex: none; margin-left: 6px; font-size: 12px; line-height: 20px; color: #ffd166; }
.ln.can { min-height: 44px; box-sizing: border-box; align-items: center; background: rgba(255,255,255,.07); border-bottom: 1px solid #0d1424; cursor: pointer; } .ln.on { background: rgba(255,209,102,.2); } .ln.ch .tx { color: #7ee7ad; } .ln.ch .ed { color: #7ee7ad; }
.opts { display: flex; flex-direction: column; gap: 6px; padding: 8px 8px 10px 30px; } .opts .op { justify-content: space-between; gap: 8px; font-size: 13px; overflow-wrap: anywhere; } .opts span { min-width: 0; } .op em { flex: none; font-style: normal; font-size: 12px; color: #b9c6de; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; scroll-margin-top: 60px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; } .li.sm { font-size: 13px; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); }
.ts { justify-content: space-between; gap: 10px; } .ts b { display: block; } .ts span { font-size: 13px; color: #cfd8ea; }
.now { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; } .tm { min-width: 84px; font-size: 14px; font-weight: 700; font-variant-numeric: tabular-nums; } .chip { padding: 3px 10px; border-radius: 8px; background: rgba(255,255,255,.12); font-variant-numeric: tabular-nums; } .chip.on { background: #38bdf8; color: #06121f; font-weight: 700; }
.four { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; } .bt { min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 13px; cursor: pointer; white-space: nowrap; user-select: none; -webkit-user-select: none; }
.log { padding: 8px 10px; border-radius: 8px; background: #05080f; font-size: 13px; line-height: 1.7; color: #b8f0cf; } .log b { margin-right: 8px; color: #fff; font-variant-numeric: tabular-nums; }
</style>
