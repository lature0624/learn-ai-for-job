<!-- M17-12b AI 鏡頭驗收（B1-4，2026-12-13）：播放、慢放、逐幀看短鏡頭，在時間軸上標出瑕疵和類型，再截取能用的一段或判重做。
     一張大圖裝 48 幀，切換背景位置播放，逐幀不會跳格。作答中不提示對錯；地址是加密編號，由服務端合成。 -->
<template>
  <div class="shot">
    <div v-if="data.shots.length > 1" class="tabs">
      <div v-for="(m, i) in data.shots" :key="i" :class="['tab', { on: i === n }]" :data-op="`shot-${i}`" @click="go(i)">镜头 {{ i + 1 }}<span v-if="shotState(ans.shots[i])" class="st">{{ shotState(ans.shots[i]) }}</span></div>
    </div>
    <div class="brief"><b>{{ cur.name }}</b>　{{ cur.brief }}。成片要用 <b class="y">{{ sec(cur.need, data.fps) }} 秒</b></div>

    <div class="mon">
      <div class="pic" :style="ready ? frameStyle(src, data, t) : {}">
        <div v-if="!ready" class="load" @click="fail && load()">{{ fail ? '镜头没加载出来，点这里重试' : '镜头加载中…' }}</div>
        <div v-else class="tc">{{ sec(t, data.fps) }} 秒 · 第 {{ t + 1 }} 帧</div>
      </div>
      <div ref="bar" class="bar" @pointerdown.prevent="down">
        <div class="rail"></div>
        <div v-if="row.use === 'cut'" class="cut" :style="span(row.in, row.out + 1, data.frames)"></div>
        <div v-for="(m, i) in row.marks" :key="i" :class="['pin', { on: m.t === t }]" :style="{ left: mid(m.t) }">{{ i + 1 }}</div>
        <div class="head" :style="{ left: mid(t) }"></div>
      </div>
    </div>
    <div class="ctl">
      <div class="bt" data-op="prev" @click="step(-1)">‹ 上一帧</div>
      <div class="bt play" data-op="play" @click="playing ? stop() : play(0, data.frames - 1)">{{ playing ? '暂停' : '播放' }}</div>
      <div :class="['bt', { on: slow }]" data-op="slow" @click="slow = !slow; $emit('fx', 'tap')">慢放</div>
      <div class="bt" data-op="next" @click="step(1)">下一帧 ›</div>
    </div>

    <div class="panel">
      <div class="dh">{{ here ? '这一帧的标记，点类型可以改' : '停在有瑕疵的一帧，选类型标记' }}</div>
      <div class="cats"><div v-for="c in data.cats" :key="c.code" :class="['cat', { on: here && here.cat === c.code }]" :data-op="`cat-${c.code}`" @click="mark(c.code)"><b>{{ c.name }}</b><span>{{ c.tip }}</span></div></div>
      <div v-if="row.marks.length" class="ms"><div v-for="(m, i) in row.marks" :key="i" :class="['m', { on: m.t === t }]"><div class="mt" :data-op="`m-${i}`" @click="seek(m.t)">{{ i + 1 }}　{{ sec(m.t, data.fps) }} 秒　{{ catName[m.cat] }}</div><div class="x" :data-op="`del-${i}`" @click="del(i)">删除</div></div></div>
      <div v-else class="li">同一处瑕疵标一次就够，标在出现的任意一帧。每个镜头最多标 {{ data.marks_max }} 处。</div>
    </div>

    <div class="panel">
      <div class="dh">这个镜头怎么处理？</div>
      <div class="two"><div :class="['bt', { on: row.use === 'cut' }]" data-op="cut" @click="use('cut')">截取一段用</div><div :class="['bt', { on: row.use === 'redo' }]" data-op="redo" @click="use('redo')">没有一段够用，重做</div></div>
      <template v-if="row.use === 'cut'">
        <div class="two"><div class="bt" data-op="in" @click="edge('in')">起点设在这一帧</div><div class="bt" data-op="out" @click="edge('out')">终点设在这一帧</div></div>
        <div class="two mid"><div class="li">第 {{ row.in + 1 }} 至 {{ row.out + 1 }} 帧，共 <b :class="{ bad: cutLen(row) < cur.need }">{{ sec(cutLen(row), data.fps) }} 秒</b>，需要 {{ sec(cur.need, data.fps) }} 秒</div><div class="bt sm" data-op="view" @click="play(row.in, row.out)">看这一段</div></div>
      </template>
    </div>

    <div v-if="cur.facts.length" class="panel"><div class="dh">核对清单</div><div v-for="f in cur.facts" :key="f" class="li">· {{ f }}</div></div>
    <div class="panel"><div class="dh">验收要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">看片提示</div><div v-for="s in data.tips" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { cutLen, frameAt, frameStyle, putMark, sec, setEdge, shotState, span } from '../utils/simShot.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const n = ref(0)
const t = ref(0)
const playing = ref(false)
const slow = ref(false)
const ready = ref(false)
const fail = ref(false)
const bar = ref(null)
const src = ref('')
const cur = computed(() => props.data.shots[n.value])
const row = computed(() => props.ans.shots[n.value])
const here = computed(() => row.value.marks.find((m) => m.t === t.value) || null)
const catName = computed(() => Object.fromEntries(props.data.cats.map((c) => [c.code, c.name])))
const mid = (f) => `${(f + 0.5) / props.data.frames * 100}%`
let timer = null
let tries = 0
let end = 0

/** 先下載整張大圖再播放，避免播到一半才出畫面。 */
function load() {
  ready.value = false
  fail.value = false
  const url = cur.value.src + (tries ? `?r=${tries}` : '')
  const im = new Image()
  im.onload = () => { if (url.startsWith(cur.value.src)) { src.value = url; ready.value = true } }
  im.onerror = () => { if (url.startsWith(cur.value.src)) { tries += 1; fail.value = true } }
  im.src = url
}
function stop() { playing.value = false; clearTimeout(timer) }
function tick() {
  timer = setTimeout(() => {
    if (t.value >= end) return stop()
    t.value += 1
    tick()
  }, (slow.value ? 4 : 1) * 1000 / props.data.fps)
}
/** 從 a 播到 b；停在中間時接著播。 */
function play(a, b) {
  if (!ready.value) return
  stop()
  if (t.value < a || t.value >= b || a > 0) t.value = a
  end = b
  playing.value = true
  tick()
  emit('fx', 'tap')
}
function seek(f) { stop(); t.value = f }
function step(d) { seek(Math.min(props.data.frames - 1, Math.max(0, t.value + d))) }
function go(i) { stop(); n.value = i; t.value = 0; emit('fx', 'tap') }
function mark(cat) {
  if (props.locked || !ready.value) return
  stop()
  if (!putMark(row.value.marks, t.value, cat, props.data.marks_max)) { uni.showToast({ title: `每个镜头最多标 ${props.data.marks_max} 处`, icon: 'none' }); return }
  emit('fx', 'snap')
}
function del(i) { if (props.locked) return; row.value.marks.splice(i, 1); emit('fx', 'tap') }
function use(v) { if (props.locked) return; row.value.use = v; emit('fx', 'snap') }
function edge(k) { if (props.locked) return; stop(); setEdge(row.value, k, t.value); emit('fx', 'snap') }

function move(ev) { t.value = frameAt(ev.clientX, bar.value.getBoundingClientRect(), props.data.frames) }
function up() { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up) }
function down(ev) {
  stop()
  move(ev)
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
watch(() => cur.value.src, () => { tries = 0; load() }, { immediate: true })
onBeforeUnmount(() => { stop(); up() })
</script>

<style scoped>
.shot { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .st { font-size: 12px; line-height: 14px; }
.brief { font-size: 14px; line-height: 1.6; } .y { color: #ffd166; }
.mon { border-radius: 12px; overflow: hidden; background: #05070d; }
.pic { position: relative; width: 100%; aspect-ratio: 16 / 9; background-color: #17203a; background-repeat: no-repeat; }
.load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 14px; color: #cfd8ea; }
.tc { position: absolute; left: 8px; top: 8px; padding: 2px 8px; border-radius: 6px; background: rgba(10,16,32,.72); font-size: 12px; font-variant-numeric: tabular-nums; }
.bar { position: relative; height: 52px; margin: 0 14px; touch-action: none; cursor: pointer; user-select: none; -webkit-user-select: none; }
.rail { position: absolute; left: 0; right: 0; top: 32px; height: 8px; border-radius: 4px; background: #33405f; }
.cut { position: absolute; top: 32px; height: 8px; border-radius: 4px; background: #3fbf7f; }
.pin { position: absolute; top: 4px; width: 22px; height: 22px; margin-left: -11px; border-radius: 50%; background: #c2264b; color: #fff; font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; } .pin.on { background: #ffd166; color: #1a1f26; }
.head { position: absolute; top: 24px; width: 4px; height: 24px; margin-left: -2px; border-radius: 2px; background: #fff; }
.ctl, .two { display: flex; gap: 8px; } .two.mid { align-items: center; } .two.mid .li { flex: 1; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; text-align: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.play { background: #7c5cf0; font-weight: 700; } .bt.sm { flex: none; padding: 0 14px; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; } .li b { color: #7fe0ae; } .li b.bad { color: #ffb199; }
.cats { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .cat { min-height: 60px; padding: 8px 10px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.14); display: flex; flex-direction: column; gap: 2px; cursor: pointer; } .cat b { font-size: 14px; } .cat span { font-size: 12px; line-height: 1.4; color: #cfd8ea; } .cat.on { background: #ffd166; color: #1a1f26; } .cat.on span { color: #4a3814; }
.ms { display: flex; flex-direction: column; gap: 6px; } .m { display: flex; align-items: stretch; border-radius: 10px; background: rgba(0,0,0,.28); } .m.on { outline: 2px solid #ffd166; } .mt { flex: 1; min-height: 44px; display: flex; align-items: center; padding: 0 12px; cursor: pointer; } .x { min-width: 60px; display: flex; align-items: center; justify-content: center; color: #ffb199; cursor: pointer; }
</style>
