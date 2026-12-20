<!-- M17-12b 腳本與分鏡（B0-3，2026-12-14）：① 按評論選開頭、賣點和結尾；② 六格分鏡：挑畫面、拖取景框、定秒數；③ 試播：草圖配台詞連播。
     作答中不提示對錯；入門關只寫腳本，畫面已配好；高手關取景時看不到平台遮擋、景別和說話秒數。 -->
<template>
  <div class="story">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 脚本', '② 分镜', '③ 试播']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="step === 0">
      <div class="panel"><div class="dh">客户：{{ data.name }}</div><div class="li">卖给{{ data.who }}。看完视频，希望观众{{ data.goal }}。</div></div>
      <div class="panel"><div class="dh">同类产品的评论区</div><div v-for="q in data.asks" :key="q[0]" class="ask"><span>{{ q[0] }}</span><b>{{ q[1] }} 人问</b></div></div>
      <div class="panel"><div class="dh">产品资料</div><div v-for="f in data.facts" :key="f[0]" class="fact"><span>{{ f[0] }}</span><b>{{ f[1] }}</b></div></div>
      <div class="panel"><div class="dh">第 1 格 · 开头说哪一句</div><div v-for="x in data.hooks" :key="x.id" :class="['op', { on: ans.hook === x.id }]" :data-op="`hook-${x.id}`" @click="one('hook', x.id)">{{ x.text }}</div></div>
      <div class="panel"><div class="dh">第 2 格 · 亮出产品（客户已定）</div><div class="li">{{ data.reveal }}</div></div>
      <div class="panel"><div class="dh">第 3～5 格 · 三个卖点</div><div class="li">按先后顺序点选三句，再点一次取消。</div><div v-for="x in data.points" :key="x.id" :class="['op', { on: ans.points.includes(x.id) }]" :data-op="`pt-${x.id}`" @click="point(x.id)"><i v-if="ans.points.includes(x.id)">{{ ans.points.indexOf(x.id) + 1 }}</i>{{ x.text }}</div></div>
      <div class="panel"><div class="dh">第 6 格 · 结尾说哪一句</div><div v-for="x in data.ctas" :key="x.id" :class="['op', { on: ans.cta === x.id }]" :data-op="`cta-${x.id}`" @click="one('cta', x.id)">{{ x.text }}</div></div>
    </template>

    <template v-if="step === 1">
      <div class="grid"><div v-for="(c, i) in cells" :key="i" :class="['cell', { on: at === i }]" :data-op="`cell-${i}`" @click="pickCell(i)"><StoryFrame :pic="picOf[c.pic]" :cell="c" /><span>{{ data.names[i] }}</span><em>{{ c.sec }} 秒</em></div></div>
      <div class="panel">
        <div class="dh">第 {{ at + 1 }} 格 · {{ data.names[at] }}</div>
        <div class="say">{{ lines[at] ? `“${lines[at]}”` : '这一格还没有台词，先回“① 脚本”选。' }}</div>
        <template v-if="picOf[cell.pic]">
          <div class="view">
            <div ref="stage" class="stage" data-op="stage" @pointerdown.prevent="down">
              <img :src="`/static/sim/story/${picOf[cell.pic].img}.svg`" alt="" />
              <div class="win" data-op="win" :style="win"><template v-if="!hard"><u :style="{ left: 0, right: 0, top: 0, height: `${data.rule.top}%` }"></u><u :style="{ left: 0, right: 0, bottom: 0, height: `${data.rule.bottom}%` }"></u><u :style="{ right: 0, top: `${data.rule.top}%`, bottom: `${data.rule.bottom}%`, width: `${data.rule.right}%` }"></u></template></div>
            </div>
          </div>
          <div class="li">拖动取景框选位置{{ hard ? '。平台会挡住的地方要到试播里看' : '，框里发暗的地方会被平台挡住' }}。<b v-if="!hard">现在是{{ shotName(cell.h, picOf[cell.pic].ph) }}</b></div>
          <div class="line"><div class="bt" data-op="in" @click="zoom(1 / 1.08)">推近</div><div class="bt" data-op="out" @click="zoom(1.08)">拉远</div><div v-for="v in NUDGE" :key="v[2]" class="bt sm" :data-op="`n${v[2]}`" @click="nudge(v)">{{ v[2] }}</div></div>
        </template>
        <div class="line"><span class="n">时长 <b data-op="sec">{{ cell.sec }}</b> 秒</span><div class="bt" data-op="sec-" @click="sec(-0.5)">减 0.5</div><div class="bt" data-op="sec+" @click="sec(0.5)">加 0.5</div></div>
        <div v-if="!hard && lines[at]" class="li">这句有 {{ charCount(lines[at]) }} 个字，说完约 {{ needSec(lines[at], data.rate).toFixed(1) }} 秒。</div>
        <div class="dh">拍什么画面</div>
        <div v-for="x in data.pics" :key="x.id" :class="['op', { on: cell.pic === x.id }]" :data-op="`pic-${x.id}`" @click="setPic(x.id)"><img class="mini" :src="`/static/sim/story/${x.img}.svg`" alt="" /><span>{{ x.text }}<small v-if="x.see">主体：{{ x.see }}</small><small v-if="usedAt(x.id)">已用在第 {{ usedAt(x.id) }} 格</small></span></div>
      </div>
      <div class="panel"><div class="dh">拍摄条件</div><div v-for="f in data.have" :key="f[0]" class="fact"><span>{{ f[0] }}</span><b>{{ f[1] }}</b></div></div>
    </template>

    <div v-if="step === 2 || !full" class="panel play">
      <div class="dh">试播</div>
      <div class="phone"><StoryFrame :pic="picOf[cells[now.i].pic]" :cell="cells[now.i]" :ui="data.rule" :sub="playing || now.t > 0 ? spoken(lines[now.i], data.rate, now.t) : lines[now.i]" /></div>
      <div class="track"><div v-for="(c, i) in cells" :key="i" :class="{ on: now.i === i }" :style="{ flex: c.sec }" :data-op="`seek-${i}`" @click="seek(i)">{{ i + 1 }}</div></div>
      <div class="line"><div class="bt big" data-op="play" @click="toggle">{{ playing ? '停止' : '播放' }}</div><span class="tc" data-op="tc">{{ pos.toFixed(1) }} / {{ total.toFixed(1) }} 秒</span></div>
      <div class="li">台词按正常语速逐字出现；时间不够，后面的字就来不及说。没有配音。</div>
    </div>

    <div class="panel"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import StoryFrame from './StoryFrame.vue'
import { togglePage } from '../utils/simListing.js'
import { AR, cellAt, cellsOf, charCount, clampFrame, linesOf, needSec, resetFrame, shotName, spoken, totalOf, zoomFrame } from '../utils/simStory.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const NUDGE = [[-1, 0, '←'], [1, 0, '→'], [0, -1, '↑'], [0, 1, '↓']]
const step = ref(0)
const at = ref(0)
const pos = ref(0)
const playing = ref(false)
const stage = ref(null)
const full = computed(() => props.data.edit.includes('shot'))
const hard = computed(() => props.data.level === 3)
const picOf = computed(() => Object.fromEntries(props.data.pics.map((x) => [x.id, x])))
const lines = computed(() => linesOf(props.data, props.ans))
const cells = computed(() => cellsOf(props.data, props.ans))
const cell = computed(() => props.ans.cells[at.value])
const total = computed(() => totalOf(cells.value))
const now = computed(() => cellAt(cells.value, pos.value) || { i: cells.value.length - 1, t: cells.value[cells.value.length - 1].sec })
const win = computed(() => { const c = cell.value, [w, h] = props.data.size; return { left: `${(c.x / w) * 100}%`, top: `${(c.y / h) * 100}%`, width: `${((c.h * AR) / w) * 100}%`, height: `${(c.h / h) * 100}%` } })
let off = null
let raf = 0

const usedAt = (id) => props.ans.cells.map((c, i) => (c.pic === id && i !== at.value ? i + 1 : 0)).filter(Boolean).join('、')
function go(i) { stop(); step.value = i; emit('fx', 'tap') }
function pickCell(i) { at.value = i; emit('fx', 'tap') }
function one(k, id) { if (props.locked) return; stop(); props.ans[k] = props.ans[k] === id ? '' : id; emit('fx', 'snap') }
function point(id) {
  if (props.locked) return
  stop()
  if (togglePage(props.ans.points, id)) emit('fx', 'snap')
  else uni.showToast({ title: '最多三个卖点，先取消一句', icon: 'none' })
}
function setPic(id) {
  if (props.locked || cell.value.pic === id) return
  cell.value.pic = id
  resetFrame(cell.value, props.data.size, props.data.frame)
  emit('fx', 'snap')
}
function zoom(k) { if (props.locked) return; zoomFrame(cell.value, k, props.data.size, props.data.frame); emit('fx', 'tap') }
function nudge(v) { if (props.locked) return; cell.value.x += v[0]; cell.value.y += v[1]; clampFrame(cell.value, props.data.size, props.data.frame); emit('fx', 'tap') }
function sec(d) { if (props.locked) return; cell.value.sec = Math.min(props.data.sec[1], Math.max(props.data.sec[0], cell.value.sec + d)); emit('fx', 'tap') }
function down(ev) {
  if (props.locked) return
  const k = props.data.size[0] / stage.value.getBoundingClientRect().width, c = cell.value, from = { x: c.x, y: c.y }
  if (off) off()
  emit('fx', 'tap')
  const move = (m) => { c.x = from.x + (m.clientX - ev.clientX) * k; c.y = from.y + (m.clientY - ev.clientY) * k; clampFrame(c, props.data.size, props.data.frame) }
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null }
  off = up
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function stop() { playing.value = false; if (raf) cancelAnimationFrame(raf); raf = 0 }
function seek(i) { stop(); pos.value = totalOf(cells.value.slice(0, i)); emit('fx', 'tap') }
function toggle() {
  if (playing.value) return stop()
  if (pos.value >= total.value) pos.value = 0
  playing.value = true
  const t0 = performance.now() - pos.value * 1000
  const tick = (t) => {
    pos.value = Math.min(total.value, Math.max(0, (t - t0) / 1000))
    if (pos.value >= total.value) return stop()
    raf = requestAnimationFrame(tick)
  }
  raf = requestAnimationFrame(tick)
}
onBeforeUnmount(() => { if (off) off(); stop() })
</script>

<style scoped>
.story { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .line { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; font-size: 13px; } .li b { color: #ffd166; }
.ask { display: flex; justify-content: space-between; gap: 12px; align-items: center; } .ask span { padding: 7px 11px; border-radius: 4px 12px 12px 12px; background: rgba(255,255,255,.12); line-height: 1.5; } .ask b { white-space: nowrap; color: #ffd166; }
.fact { display: flex; gap: 12px; line-height: 1.7; } .fact span { width: 60px; flex-shrink: 0; color: #9fb0cc; } .fact b { font-weight: 500; }
.op { min-height: 44px; display: flex; align-items: center; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 14px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); font-weight: 700; }
.op i { flex-shrink: 0; width: 22px; height: 22px; margin-right: 8px; border-radius: 50%; background: #ffd166; color: #1a1f26; font-style: normal; font-weight: 700; display: flex; align-items: center; justify-content: center; } .op small { display: block; font-size: 12px; font-weight: 400; color: #b9c6de; } .mini { width: 70px; flex-shrink: 0; margin-right: 10px; border-radius: 4px; display: block; }
.grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 6px; } .cell { padding: 3px; border-radius: 8px; border: 2px solid transparent; background: rgba(255,255,255,.08); text-align: center; cursor: pointer; } .cell.on { border-color: #ffd166; } .cell span, .cell em { display: block; font-style: normal; font-size: 12px; line-height: 1.5; } .cell span { white-space: nowrap; } .cell em { color: #ffd166; } .cell :deep(.no) { font-size: 12px; }
.say { font-size: 16px; font-weight: 700; line-height: 1.6; }
.view { display: flex; justify-content: center; } .stage { position: relative; width: 100%; max-width: 460px; border-radius: 8px; overflow: hidden; touch-action: none; cursor: grab; } .stage img { display: block; width: 100%; pointer-events: none; }
.win { position: absolute; box-sizing: border-box; box-shadow: 0 0 0 2000px rgba(8,12,24,.62); outline: 3px solid #ffd166; outline-offset: -1px; } .win u { position: absolute; background: rgba(16,20,32,.38); }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 13px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.sm { flex: none; width: 40px; } .bt.big { background: #ffd166; color: #1a1f26; font-weight: 700; font-size: 15px; }
.line .n { width: 96px; flex-shrink: 0; font-size: 14px; } .n b { color: #ffd166; font-size: 16px; } .tc { width: 120px; text-align: center; font-size: 14px; }
.phone { width: min(62%, 230px); margin: 0 auto; border-radius: 16px; padding: 7px; background: #05070d; box-shadow: 0 12px 30px rgba(0,0,0,.5); }
.track { display: flex; gap: 3px; } .track div { min-height: 44px; min-width: 0; display: flex; align-items: center; justify-content: center; border-radius: 6px; background: rgba(255,255,255,.16); font-size: 13px; cursor: pointer; } .track .on { background: #38bdf8; color: #06121f; font-weight: 700; }
@media (max-width: 350px) { .grid { grid-template-columns: repeat(3, 1fr); } .line { gap: 5px; } .bt { font-size: 12px; } .bt.sm { width: 34px; } .line .n { width: 84px; font-size: 13px; } }
</style>
