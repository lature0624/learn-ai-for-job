<!-- M17-12b AI 圖質檢（A1-3，2026-12-13）：點圖出放大鏡，選失真類型即標記；可切到實物參考圖對照；沒問題的圖選「可以交付」。
     作答中不提示標得對不對。圖片地址是加密編號，由服務端合成。 -->
<template>
  <div class="qc">
    <div v-if="data.images.length > 1" class="tabs">
      <div v-for="(m, i) in data.images" :key="i" :class="['tab', { on: i === n }]" :data-op="`img-${i}`" @click="go(i)">图 {{ i + 1 }}<span v-if="imgState(ans.images[i])" class="st">{{ imgState(ans.images[i]) }}</span></div>
    </div>

    <div class="wrap">
      <div ref="box" :class="['stage', { sq: real }]" @click="tap" @pointermove="hover" @pointerleave="over = null">
        <img v-if="!bad[src]" :key="src" class="pic" :src="src" :alt="real ? '实物参考图' : `${cur.name}产品图`" draggable="false" @error="bad[src] = true" />
        <div v-else class="load" @click.stop="retry">图片没加载出来，点这里重试</div>
        <template v-if="!real">
          <div v-for="(m, i) in row.marks" :key="i" :class="['pin', { on: i === sel }]" :style="{ left: m.x * 100 + '%', top: m.y * 100 + '%' }">{{ i + 1 }}</div>
          <div v-if="spot" class="cross" :style="{ left: spot.x * 100 + '%', top: spot.y * 100 + '%' }"></div>
          <div v-if="eye" class="lens" :style="{ ...lens(eye), backgroundImage: `url(${src})` }"></div>
        </template>
        <div v-else class="cap">实物：{{ cur.name }}</div>
      </div>
    </div>
    <div class="bar">
      <div :class="['bt', { on: real }]" data-op="ref" @click="real = !real; $emit('fx', 'tap')">{{ real ? '回到 AI 图' : '对照实物' }}</div>
      <div :class="['bt', { on: row.ok, off: row.marks.length }]" data-op="ok" @click="pass">{{ row.ok ? '✓ 可以交付' : '没问题，可以交付' }}</div>
    </div>

    <div class="panel">
      <template v-if="spot || sel >= 0">
        <div class="dh">{{ sel >= 0 ? `第 ${sel + 1} 个标记是什么问题？` : '这里是什么问题？' }}</div>
        <div class="cats"><div v-for="c in data.cats" :key="c.code" :class="['cat', { on: sel >= 0 && row.marks[sel].cat === c.code }]" :data-op="`cat-${c.code}`" @click="mark(c.code)"><b>{{ c.name }}</b><span>{{ c.tip }}</span></div></div>
        <div v-if="sel >= 0" class="bt del" data-op="del" @click="del">删除这个标记</div>
      </template>
      <div v-else class="li">点图片上可疑的地方，会出现放大镜，再选问题类型。每张图最多标 {{ data.marks_max }} 处。</div>
    </div>

    <div v-if="cur.facts.length" class="panel"><div class="dh">{{ cur.name }}的核对清单</div><div v-for="f in cur.facts" :key="f" class="li">· {{ f }}</div></div>
    <div class="panel"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">看图提示</div><div v-for="s in data.tips" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { imgState, lens, nearMark, toPoint } from '../utils/simQc.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const box = ref(null)
const n = ref(0)
const real = ref(false)
const spot = ref(null) // 剛點的位置，還沒選類型
const sel = ref(-1) // 選中的已有標記
const over = ref(null) // 鼠標懸停位置（只用於放大鏡）
const bad = reactive({})
const tries = reactive({})
const cur = computed(() => props.data.images[n.value])
const row = computed(() => props.ans.images[n.value])
const raw = computed(() => (real.value ? cur.value.ref : cur.value.src))
const src = computed(() => (tries[raw.value] ? `${raw.value}?r=${tries[raw.value]}` : raw.value))
const eye = computed(() => over.value || spot.value || (sel.value >= 0 ? row.value.marks[sel.value] : null))

function clear() { spot.value = null; sel.value = -1; over.value = null }
function go(i) { n.value = i; real.value = false; clear(); emit('fx', 'tap') }
function retry() { tries[raw.value] = (tries[raw.value] || 0) + 1 }
function tap(ev) {
  if (props.locked || real.value) return
  const p = toPoint(ev.clientX, ev.clientY, box.value.getBoundingClientRect())
  over.value = null
  const i = nearMark(row.value.marks, p)
  if (i < 0 && row.value.marks.length >= props.data.marks_max) { uni.showToast({ title: `每张图最多标 ${props.data.marks_max} 处`, icon: 'none' }); return }
  sel.value = i
  spot.value = i < 0 ? p : null
  emit('fx', 'tap')
}
function hover(ev) {
  if (ev.pointerType !== 'mouse' || real.value) return
  over.value = toPoint(ev.clientX, ev.clientY, box.value.getBoundingClientRect())
}
function mark(cat) {
  if (props.locked) return
  if (sel.value >= 0) row.value.marks[sel.value].cat = cat
  else row.value.marks.push({ ...spot.value, cat })
  row.value.ok = false
  clear()
  emit('fx', 'snap')
}
function del() { if (props.locked) return; row.value.marks.splice(sel.value, 1); clear(); emit('fx', 'tap') }
function pass() {
  if (props.locked) return
  if (row.value.marks.length) { uni.showToast({ title: '这张图有标记，先删掉标记', icon: 'none' }); return }
  row.value.ok = !row.value.ok
  clear()
  emit('fx', 'snap')
}
</script>

<style scoped>
.qc { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs { display: flex; gap: 8px; } .tab { flex: 1; min-height: 44px; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 14px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .st { font-size: 12px; line-height: 14px; }
.wrap { display: flex; justify-content: center; }
.stage { position: relative; width: min(100%, 49vh); min-width: 264px; aspect-ratio: 3 / 4; border-radius: 12px; overflow: hidden; background: #17203a; cursor: crosshair; user-select: none; -webkit-user-select: none; }
.pic { display: block; width: 100%; height: 100%; object-fit: cover; pointer-events: none; } .sq .pic { object-fit: contain; background: #d9d9d9; } .sq { cursor: default; }
.load { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 14px; color: #cfd8ea; }
.cap { position: absolute; left: 10px; top: 10px; padding: 3px 10px; border-radius: 8px; background: rgba(10,16,32,.78); font-size: 13px; }
.pin { position: absolute; width: 26px; height: 26px; margin: -13px 0 0 -13px; box-sizing: border-box; border-radius: 50%; border: 2px solid #fff; background: #c2264b; color: #fff; font-size: 13px; font-weight: 700; display: flex; align-items: center; justify-content: center; pointer-events: none; } .pin.on { background: #ffd166; color: #1a1f26; border-color: #1a1f26; }
.cross { position: absolute; width: 30px; height: 30px; margin: -15px 0 0 -15px; box-sizing: border-box; border-radius: 50%; border: 2px solid #ffd166; box-shadow: 0 0 0 2px rgba(10,16,32,.7); pointer-events: none; }
.lens { position: absolute; border-radius: 50%; box-sizing: border-box; border: 3px solid #fff; box-shadow: 0 4px 16px rgba(0,0,0,.5); background-repeat: no-repeat; background-color: #17203a; pointer-events: none; background-origin: border-box; background-clip: border-box; }
.bar { display: flex; gap: 8px; } .bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.off { opacity: .5; } .bt.del { flex: none; background: transparent; border: 1px solid #ffb199; color: #ffb199; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 6px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; }
.cats { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .cat { min-height: 60px; padding: 8px 10px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.14); display: flex; flex-direction: column; gap: 2px; cursor: pointer; } .cat b { font-size: 14px; } .cat span { font-size: 12px; line-height: 1.4; color: #cfd8ea; } .cat.on { background: #ffd166; color: #1a1f26; } .cat.on span { color: #4a3814; }
</style>
