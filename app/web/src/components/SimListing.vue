<!-- M17-12b 電商主圖（A0-3，2026-12-14）：① 主圖：選賣點、拖動產品和文字、配色，旁邊實時看搜索列表裡的縮略圖；② 白底圖；③ 詳情頁前三屏和導出。
     作答中不提示對錯；高手關沒有遮擋預覽和字號換算。 -->
<template>
  <div class="listing">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 主图', '② 白底图', '③ 详情页']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>

    <template v-if="step < 2">
      <div class="wrap"><div ref="stage" class="stage" :style="{ height: w + 'px' }" @pointerdown.prevent="down">
        <ListingArt :d="data" :a="ans" :w="w" :white="step === 1" :cover="cover && !hard" />
        <div v-if="box" class="sel" :style="{ left: box.x + '%', top: box.y + '%', width: box.w + '%', height: box.h + '%' }"></div>
      </div></div>
    </template>

    <template v-if="step === 0">
      <div class="see">
        <div class="th" :style="{ width: data.rule.thumb + 'px', height: data.rule.thumb + 'px' }"><div class="mini" :style="{ transform: `scale(${data.rule.thumb / 400})` }"><ListingArt :d="data" :a="ans" :w="400" :cover="!hard" /></div></div>
        <div class="sw"><div class="dh">搜索列表里的样子</div><div class="li">宽 {{ data.rule.thumb }} 像素，买家第一眼看到的就是它。</div><div v-if="!hard" :class="['bt', { on: cover }]" data-op="cover" @click="cover = !cover">{{ cover ? '隐藏' : '显示' }}平台遮挡</div></div>
      </div>
      <div class="panel">
        <div class="row"><div v-for="(n, k) in parts" :key="k" :class="['bt', { on: sel === k }]" :data-op="`sel-${k}`" @click="pick(k)">{{ n }}</div></div>
        <template v-if="sel !== 'prod'">
          <div class="li">{{ sel === 't1' ? '主卖点' : '副卖点' }}写哪一条：</div>
          <div class="opts"><div v-for="x in data.lines" :key="x.id" :class="['op', { on: ans[key] === x.id }]" :data-op="`${key}-${x.id}`" @click="setLine(x.id)">{{ x.text.replace('|', '') }}</div></div>
        </template>
        <div class="line"><span class="n">大小 <b>{{ sel === 'prod' ? `${Math.round(ans.prod.s)}%` : ans[sel].size }}</b></span><div class="bt" data-op="size-" @click="size(-1)">缩小</div><div class="bt" data-op="size+" @click="size(1)">放大</div></div>
        <div v-if="sel !== 'prod' && !hard" class="li">缩略图里字高 {{ (ans[sel].size * data.rule.thumb / 100).toFixed(1) }} 像素</div>
        <div class="line"><span class="n">微调</span><div v-for="v in NUDGE" :key="v[2]" class="bt" :data-op="`n${v[2]}`" @click="nudge(v)">{{ v[2] }}</div></div>
        <div v-if="sel !== 'prod'" class="line"><span class="n">排列</span><div v-for="n in [1, 2]" :key="n" :class="['bt', { on: ans[sel].rows === n }]" :data-op="`rows-${n}`" @click="rows(n)">{{ n === 1 ? '排成一行' : '排成两行' }}</div></div>
        <template v-if="full">
          <div class="line"><span class="n">底色</span><div v-for="(b, i) in data.bgs" :key="i" :class="['co', { on: ans.bg === i }]" :data-op="`bg-${i}`" :style="{ background: `linear-gradient(180deg, ${b[0]}, ${b[1]})` }" @click="set(ans, 'bg', i)"></div></div>
          <div class="line"><span class="n">文字颜色</span><div v-for="(c, i) in data.inks" :key="c" :class="['co', { on: ans.ink === i }]" :data-op="`ink-${i}`" :style="{ background: c }" @click="set(ans, 'ink', i)"></div></div>
        </template>
      </div>
      <div class="panel"><div class="dh">买家搜索热度（近 30 天）</div><div v-for="h in data.heat" :key="h[0]" class="bar"><span>{{ h[0] }}</span><i><em :style="{ width: (h[1] / top) * 100 + '%' }"></em></i><b>{{ h[1] }}</b></div></div>
    </template>

    <template v-else-if="step === 1">
      <div class="panel">
        <div class="line"><span class="n">大小 <b>{{ Math.round(ans.white.s) }}%</b></span><div class="bt" data-op="size-" @click="size(-1)">缩小</div><div class="bt" data-op="size+" @click="size(1)">放大</div></div>
        <div class="line"><span class="n">微调</span><div v-for="v in NUDGE" :key="v[2]" class="bt" :data-op="`n${v[2]}`" @click="nudge(v)">{{ v[2] }}</div></div>
        <div class="line"><span class="n">底色</span><div v-for="(c, i) in data.whites" :key="c" :class="['bt', { on: ans.white.bg === i }]" :data-op="`wbg-${i}`" @click="set(ans.white, 'bg', i)">{{ c }}</div></div>
        <div v-for="(n, k) in data.extras" :key="k" class="line"><span class="n">{{ n }}</span><div v-for="v in [true, false]" :key="`${v}`" :class="['bt', { on: ans.white[k] === v }]" :data-op="`${k}-${+v}`" @click="set(ans.white, k, v)">{{ v ? '保留' : '去掉' }}</div></div>
      </div>
    </template>

    <template v-else>
      <div class="panel"><div class="dh">买家咨询（近 30 天）</div><div v-for="q in data.asks" :key="q[0]" class="ask"><span>{{ q[0] }}</span><b>{{ q[1] }} 次</b></div></div>
      <div class="panel">
        <div class="dh">详情页前三屏</div><div class="li">按顺序点选三条，再点一次取消。</div>
        <div class="slots"><div v-for="i in 3" :key="i" :class="['slot', { on: ans.page[i - 1] }]"><b>第 {{ i }} 屏</b><span>{{ cardText(ans.page[i - 1]) || '未选' }}</span></div></div>
        <div v-for="c in data.cards" :key="c.id" :class="['op', 'wide', { on: ans.page.includes(c.id) }]" :data-op="`card-${c.id}`" @click="card(c.id)"><i v-if="ans.page.includes(c.id)">{{ ans.page.indexOf(c.id) + 1 }}</i>{{ c.text }}</div>
      </div>
      <div class="panel"><div class="dh">导出哪个文件</div><div v-for="(o, i) in data.outs" :key="i" :class="['op', 'wide', { on: ans.out === i }]" :data-op="`out-${i}`" @click="set(ans, 'out', i)">{{ o[0] }} × {{ o[1] }} 像素 · {{ o[2] }} · {{ o[3] }} MB</div></div>
    </template>

    <div class="panel"><div class="dh">产品资料：{{ data.name }}</div><div v-for="f in data.facts" :key="f[0]" class="fact"><span>{{ f[0] }}</span><b>{{ f[1] }}</b></div></div>
    <div class="panel"><div class="dh">上架规范</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import ListingArt from './ListingArt.vue'
import { boxesOf, hitAt, keepIn, moveTo, prodBox, r2, scaleProd, togglePage } from '../utils/simListing.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const NUDGE = [[-0.5, 0, '←'], [0.5, 0, '→'], [0, -0.5, '↑'], [0, 0.5, '↓']]
const step = ref(0)
const sel = ref('t1')
const cover = ref(true)
const stage = ref(null)
const w = ref(320)
const full = computed(() => props.data.edit.includes('page'))
const hard = computed(() => props.data.level === 3)
const parts = computed(() => ({ prod: '产品', t1: '主卖点', ...(full.value ? { t2: '副卖点' } : {}) }))
const key = computed(() => (sel.value === 't1' ? 'line' : 'sub'))
const top = computed(() => Math.max(...props.data.heat.map((h) => h[1])))
const box = computed(() => (step.value === 1 ? null : boxesOf(props.data, props.ans)[sel.value]))
let off = null
let ro = null

const cardText = (id) => (props.data.cards.find((c) => c.id === id) || {}).text
function go(i) { step.value = i; emit('fx', 'tap') }
function pick(k) { sel.value = k; emit('fx', 'tap') }
function set(o, k, v) { if (props.locked) return; o[k] = v; emit('fx', 'snap') }
function setLine(id) { set(props.ans, key.value, props.ans[key.value] === id ? '' : id); inside() }
function rows(n) { set(props.ans[sel.value], 'rows', n); inside() }
/** 文字變長變大後不讓它跑出畫面。 */
function inside() { if (!props.locked && box.value) keepIn(props.ans[sel.value], box.value) }
function card(id) {
  if (props.locked) return
  if (togglePage(props.ans.page, id)) emit('fx', 'snap')
  else uni.showToast({ title: '最多三屏，先取消一条', icon: 'none' })
}
/** 當前操作的元素和外框；文案還沒選時外框為空。 */
function cur() { return step.value === 1 ? [props.ans.white, prodBox(props.data.ar, props.ans.white)] : [props.ans[sel.value], box.value] }
function size(d) {
  if (props.locked) return
  const e = cur()[0]
  if (step.value === 1 || sel.value === 'prod') scaleProd(props.data.ar, e, e.s + d, props.data.scale)
  else e.size = r2(Math.min(props.data.size[1], Math.max(props.data.size[0], e.size + d / 2)))
  if (step.value === 0 && sel.value !== 'prod') inside()
  emit('fx', 'tap')
}
function nudge(v) { const [e, b] = cur(); if (props.locked || !b) return; moveTo(e, b, e.x + v[0], e.y + v[1]); emit('fx', 'tap') }
function down(ev) {
  const r = stage.value.getBoundingClientRect(), k = 100 / r.width
  if (step.value === 0) {
    const hit = hitAt(boxesOf(props.data, props.ans), (ev.clientX - r.left) * k, (ev.clientY - r.top) * k)
    if (!hit) return
    sel.value = hit
  }
  const [e, b] = cur()
  if (props.locked) return
  emit('fx', 'tap')
  const from = { x: e.x, y: e.y }
  if (off) off()
  const move = (m) => moveTo(e, b, from.x + (m.clientX - ev.clientX) * k, from.y + (m.clientY - ev.clientY) * k)
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null }
  off = up
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function fit() { if (stage.value) w.value = stage.value.clientWidth || w.value }
onMounted(() => { fit(); window.addEventListener('resize', fit); if (typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(fit); ro.observe(stage.value.parentElement) } })
onBeforeUnmount(() => { if (off) off(); if (ro) ro.disconnect(); window.removeEventListener('resize', fit) })
</script>

<style scoped>
.listing { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .row, .line { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.wrap { display: flex; justify-content: center; position: sticky; top: var(--window-top, 0px); z-index: 5; background: #0b1224; border-radius: 8px; }
.stage { position: relative; width: min(100%, 440px, 48vh); min-width: 250px; border-radius: 8px; overflow: hidden; touch-action: none; cursor: grab; box-shadow: 0 14px 34px rgba(0,0,0,.5); }
.sel { position: absolute; box-sizing: border-box; outline: 2px dashed #38bdf8; outline-offset: 1px; pointer-events: none; }
.see { display: flex; gap: 12px; align-items: center; padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); }
.th { position: relative; flex-shrink: 0; overflow: hidden; border-radius: 4px; } .mini { position: absolute; left: 0; top: 0; width: 400px; height: 400px; transform-origin: 0 0; }
.sw { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; font-size: 13px; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 13px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .sw .bt { flex: none; }
.line .n { width: 72px; flex-shrink: 0; font-size: 13px; } .n b { color: #ffd166; }
.opts { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.op { min-height: 44px; display: flex; align-items: center; justify-content: center; text-align: center; padding: 6px 8px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.1); border: 2px solid transparent; font-size: 13px; line-height: 1.5; cursor: pointer; } .op.on { border-color: #ffd166; background: rgba(255,209,102,.18); font-weight: 700; } .op.wide { justify-content: flex-start; text-align: left; padding: 8px 12px; }
.op i { flex-shrink: 0; width: 22px; height: 22px; margin-right: 8px; border-radius: 50%; background: #ffd166; color: #1a1f26; font-style: normal; font-weight: 700; display: flex; align-items: center; justify-content: center; }
.co { flex: 1; height: 44px; border-radius: 10px; box-sizing: border-box; border: 2px solid rgba(255,255,255,.35); cursor: pointer; } .co.on { border-color: #fff; box-shadow: 0 0 0 3px #ffd166; }
.bar { display: flex; align-items: center; gap: 8px; } .bar span { width: 112px; flex-shrink: 0; white-space: nowrap; } .bar i { flex: 1; height: 10px; border-radius: 5px; background: rgba(255,255,255,.12); overflow: hidden; } .bar em { display: block; height: 100%; background: #38bdf8; border-radius: 5px; } .bar b { width: 46px; text-align: right; }
.ask, .fact { display: flex; gap: 12px; line-height: 1.7; } .ask { justify-content: space-between; } .ask b { white-space: nowrap; color: #ffd166; } .fact span { width: 52px; flex-shrink: 0; color: #9fb0cc; } .fact b { font-weight: 500; }
.slots { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; } .slot { min-height: 76px; padding: 8px; box-sizing: border-box; border-radius: 10px; border: 1px dashed rgba(255,255,255,.35); font-size: 12px; line-height: 1.5; display: flex; flex-direction: column; gap: 4px; color: #cfd8ea; } .slot.on { border: 1px solid #ffd166; color: #fff; }
@media (max-width: 350px) { .line .n { width: 62px; font-size: 12px; } .bt { font-size: 12px; } .row, .line { gap: 6px; } .bar span { width: 104px; font-size: 12px; } .see { gap: 10px; padding: 10px; } }
</style>
