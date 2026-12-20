<!-- M17-12b AI 初稿修圖（A1-2，2026-12-14）：① 在圖上拖出一個框，選修法；點一下放大檢查，可對照實物和原圖；② 調貼上去的實物照片；③ 拖動品牌標誌和「AI 生成」標識。
     修改效果由服務端照實合成：修法不對會留下瑕疵或新問題，頁面不另外提示對錯。 -->
<template>
  <div class="retouch">
    <div v-if="full" class="tabs"><div v-for="(n, i) in ['① 修瑕疵', '② 调颜色', '③ 放品牌']" :key="n" :class="['tab', { on: step === i }]" :data-op="`step-${i}`" @click="go(i)">{{ n }}</div></div>
    <div class="view">
      <div ref="stage" class="stage" data-op="stage" @pointerdown.prevent="down">
        <RetouchArt v-if="look === 'mine'" :src="shown" :a="ans" :copies="data.copies" :brand="full && step === 2 ? data.brand : ''" :inks="data.inks" :el="data.el" :sel="sel" @grab="grab">
          <template v-if="step === 0"><div v-for="(o, i) in ans.ops" :key="i" class="rc" :style="rectStyle(o.box)"><b>{{ i + 1 }}</b></div></template>
          <div v-if="pend" class="rc new" :style="rectStyle(pend)"></div>
          <div v-if="eye" class="lens" :style="{ ...lens(eye), backgroundImage: `url(${shown})` }"></div>
        </RetouchArt>
        <img v-else :class="['alt', look]" :src="look === 'ref' ? data.ref : data.src" :alt="look === 'ref' ? '实物照片' : '修改前'" draggable="false" />
        <div v-if="look !== 'mine'" class="cap">{{ look === 'ref' ? `实物：${data.name}` : '修改前' }}</div>
        <div v-if="busy" class="cap r">{{ fail ? '没加载出来，点“重试”' : '处理中…' }}</div>
      </div>
      <div class="line w"><div :class="['bt', { on: look === 'ref' }]" data-op="ref" @click="peek('ref')">对照实物</div><div :class="['bt', { on: look === 'old' }]" data-op="old" @click="peek('old')">看修改前</div><div v-if="fail" class="bt" @click="load(true)">重试</div></div>
    </div>

    <template v-if="step === 0">
      <div v-if="pend" class="panel">
        <div class="dh">{{ typing ? '打上哪一行字？' : '这里怎么修？' }}</div>
        <template v-if="typing"><div v-for="(c, i) in data.copies" :key="c" class="op" :data-op="`copy-${i}`" @click="apply('text', i)">{{ c }}</div></template>
        <template v-else><div v-for="x in data.tools" :key="x[0]" class="op" :data-op="`tool-${x[0]}`" @click="pickTool(x[0])"><b>{{ x[1] }}</b><span>{{ x[2] }}</span></div></template>
        <div class="bt ghost" data-op="cancel" @click="typing ? (typing = false) : (pend = null)">{{ typing ? '返回' : '取消这个框' }}</div>
      </div>
      <div v-else class="panel">
        <div class="dh">修改记录 · 已改画面的 {{ spent(ans.ops).toFixed(0) }}%</div>
        <div v-if="!ans.ops.length" class="li">在图上按住拖动，框住有问题的地方，再选修法。点一下图片可以放大检查。</div>
        <div v-for="(o, i) in ans.ops" :key="i" class="rec"><span>{{ i + 1 }}. {{ data.tools.find((x) => x[0] === o.tool)[1] }}{{ o.tool === 'text' ? `：${data.copies[o.copy]}` : '' }}</span><div class="bt sm" :data-op="`del-${i}`" @click="del(i)">撤销</div></div>
      </div>
    </template>
    <div v-if="step === 1" class="panel">
      <div class="dh">贴上去的实物照片</div>
      <div class="li">{{ ans.ops.some((o) => o.tool === 'photo') ? '棚拍的光和这张图不一样。调到看不出接缝，点一下图片可以放大检查。' : '还没有贴实物照片，先回到第 ① 步。' }}</div>
      <div v-for="c in [['temp', '冷暖', '冷一点', '暖一点'], ['expo', '明暗', '暗一点', '亮一点']]" :key="c[0]" class="line"><span class="n">{{ c[1] }} <b>{{ ans[c[0]] > 0 ? '+' : '' }}{{ ans[c[0]] }}</b></span><div class="bt" :data-op="`${c[0]}-`" @click="bump(c[0], -1)">{{ c[2] }}</div><div class="bt" :data-op="`${c[0]}+`" @click="bump(c[0], 1)">{{ c[3] }}</div></div>
    </div>
    <div v-if="step === 2" class="panel">
      <div class="line"><div v-for="k in [['logo', '品牌标志'], ['tag', '“AI 生成”标识']]" :key="k[0]" :class="['bt', { on: sel === k[0] }]" :data-op="`el-${k[0]}`" @click="sel = k[0]; $emit('fx', 'tap')">{{ k[1] }}</div></div>
      <div class="li">按住图上的{{ sel === 'logo' ? '标志' : '标识' }}拖动。现在字高 {{ cur.s }}%，宽 {{ elSize(data.el, sel, cur.s)[0].toFixed(0) }}%（占画面宽）。</div>
      <div class="line"><span class="n">大小</span><div class="bt" data-op="size-" @click="size(-0.5)">缩小</div><div class="bt" data-op="size+" @click="size(0.5)">放大</div></div>
      <div class="line"><span class="n">微调</span><div v-for="v in [[-1, 0, '←'], [1, 0, '→'], [0, -1, '↑'], [0, 1, '↓']]" :key="v[2]" class="bt" :data-op="`n${v[2]}`" @click="nudge(v)">{{ v[2] }}</div></div>
      <div class="line"><span class="n">颜色</span><div v-for="(c, i) in data.inks" :key="c" :class="['co', { on: cur.ink === i }]" :data-op="`ink-${i}`" :style="{ background: c }" @click="ink(i)"></div></div>
    </div>

    <div v-if="data.facts.length" class="panel"><div class="dh">核对清单</div><div v-for="f in data.facts" :key="f" class="li">· {{ f }}</div></div>
    <div class="panel"><div class="dh">客户要求</div><div v-for="(s, i) in data.spec" :key="i" class="li">{{ i + 1 }}. {{ s }}</div></div>
    <div class="panel"><div class="dh">提示</div><div v-for="s in data.tips" :key="s" class="li">· {{ s }}</div></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import RetouchArt from './RetouchArt.vue'
import { loadImg } from '../utils/simMatte.js'
import { lens, toPoint } from '../utils/simQc.js'
import { boxState, elSize, moveTo, query, rectStyle, spent, toBox } from '../utils/simRetouch.js'

const props = defineProps({ data: { type: Object, required: true }, ans: { type: Object, required: true }, locked: { type: Boolean, default: false } })
const emit = defineEmits(['fx'])
const step = ref(0)
const stage = ref(null)
const look = ref('mine')
const pend = ref(null) // 剛框好、還沒選修法
const typing = ref(false)
const eye = ref(null)
const sel = ref('logo')
const busy = ref(false)
const fail = ref(false)
const url = computed(() => props.data.src + query(props.ans))
const shown = ref(url.value)
const full = computed(() => props.data.edit.length > 1)
const cur = computed(() => props.ans[sel.value])
let off = null
let tries = 0

/** 換圖前先下載好，避免閃白；只認最後一次。 */
async function load(again = false) {
  const u = url.value
  busy.value = true
  fail.value = false
  try {
    const im = await loadImg(u, again ? ++tries : 0)
    if (u === url.value) { shown.value = im.src; busy.value = false }
  } catch { if (u === url.value) fail.value = true }
}
watch(url, () => load())
load()

function track(move, end) {
  if (off) off()
  const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); off = null; if (end) end() }
  off = up
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
function go(i) { step.value = i; pend.value = null; typing.value = false; eye.value = null; look.value = 'mine'; emit('fx', 'tap') }
function peek(k) { look.value = look.value === k ? 'mine' : k; eye.value = null; emit('fx', 'tap') }
function down(ev) {
  if (look.value !== 'mine') return
  const at = (e) => toPoint(e.clientX, e.clientY, stage.value.getBoundingClientRect())
  const p = at(ev), had = eye.value
  let b = null
  eye.value = null
  const draw = step.value === 0 && !props.locked
  if (draw) { pend.value = null; typing.value = false }
  track((e) => { if (draw) { b = toBox(p, at(e)); pend.value = b } }, () => {
    const s = b ? boxState(b, props.data.op_area) : 'small'
    if (!s) { emit('fx', 'tap'); return }
    pend.value = null
    if (s === 'big') uni.showToast({ title: `一次最多改画面的 ${props.data.op_area * 100}%，框小一点`, icon: 'none' })
    else if (!had && step.value < 2) eye.value = p
  })
}
function pickTool(k) {
  if (k === 'text') { typing.value = true; emit('fx', 'tap') } else apply(k, null)
}
function apply(tool, copy) {
  if (props.locked || !pend.value) return
  if (props.ans.ops.length >= props.data.ops_max) { uni.showToast({ title: `最多改 ${props.data.ops_max} 处，先撤销用不上的`, icon: 'none' }); return }
  props.ans.ops.push({ tool, box: pend.value, copy })
  pend.value = null
  typing.value = false
  emit('fx', 'snap')
}
function del(i) { if (props.locked) return; props.ans.ops.splice(i, 1); eye.value = null; emit('fx', 'tap') }
function bump(k, d) { const v = props.ans[k] + d, [a, b] = props.data.range; if (props.locked || v < a || v > b) return; props.ans[k] = v; emit('fx', 'tap') }
function grab(ev, k) {
  sel.value = k
  if (props.locked) return
  const e = props.ans[k], x = e.x, y = e.y, u = stage.value.clientWidth / 100
  track((m) => moveTo(props.data.el, k, e, x + (m.clientX - ev.clientX) / u, y + (m.clientY - ev.clientY) / u), () => emit('fx', 'snap'))
}
function nudge(v) { if (props.locked) return; moveTo(props.data.el, sel.value, cur.value, cur.value.x + v[0], cur.value.y + v[1]); emit('fx', 'tap') }
function size(d) {
  const s = cur.value.s + d, [a, b] = props.data.sizes
  if (props.locked || s < a || s > b) return
  cur.value.s = s
  moveTo(props.data.el, sel.value, cur.value, cur.value.x, cur.value.y)
  emit('fx', 'tap')
}
function ink(i) { if (props.locked) return; cur.value.ink = i; emit('fx', 'snap') }
onBeforeUnmount(() => { if (off) off() })
</script>

<style scoped>
.retouch { display: flex; flex-direction: column; gap: 12px; color: #e8edf8; }
.tabs, .line { display: flex; gap: 8px; align-items: center; }
.tab { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.12); font-size: 15px; cursor: pointer; white-space: nowrap; } .tab.on { background: #ffd166; color: #1a1f26; font-weight: 700; }
.view { display: flex; flex-direction: column; align-items: center; gap: 8px; }
.stage { position: relative; width: min(100%, 49vh); min-width: 264px; aspect-ratio: 3 / 4; border-radius: 12px; overflow: hidden; background: #17203a; cursor: crosshair; touch-action: none; user-select: none; -webkit-user-select: none; } .line.w { width: min(100%, 49vh); min-width: 264px; }
.alt { display: block; width: 100%; height: 100%; object-fit: contain; background: #d9d9d9; pointer-events: none; } .alt.old { object-fit: cover; }
.cap { position: absolute; left: 10px; top: 10px; padding: 3px 10px; border-radius: 8px; background: rgba(10,16,32,.78); font-size: 13px; pointer-events: none; } .cap.r { left: auto; right: 10px; }
.rc { position: absolute; box-sizing: border-box; border: 1.5px dashed #fff; box-shadow: 0 0 0 1px rgba(10,16,32,.55); pointer-events: none; } .rc b { position: absolute; left: -1px; top: -19px; min-width: 18px; height: 18px; padding: 0 3px; box-sizing: border-box; border-radius: 4px; background: #1a1f26; color: #fff; font-size: 12px; line-height: 18px; text-align: center; } .rc.new { border: 2px solid #ffd166; background: rgba(255,209,102,.16); }
.lens { position: absolute; border-radius: 50%; box-sizing: border-box; border: 3px solid #fff; box-shadow: 0 4px 16px rgba(0,0,0,.5); background-repeat: no-repeat; background-color: #17203a; pointer-events: none; background-origin: border-box; background-clip: border-box; }
.panel { padding: 12px; border-radius: 12px; background: rgba(255,255,255,.08); font-size: 13px; display: flex; flex-direction: column; gap: 8px; } .dh { font-weight: 700; font-size: 14px; } .li { line-height: 1.7; color: #cfd8ea; }
.op { min-height: 48px; padding: 8px 12px; box-sizing: border-box; border-radius: 10px; background: rgba(255,255,255,.14); display: flex; flex-direction: column; justify-content: center; gap: 2px; font-size: 14px; line-height: 1.5; cursor: pointer; } .op span { font-size: 12px; color: #cfd8ea; }
.rec { display: flex; align-items: center; gap: 8px; } .rec span { flex: 1; min-width: 0; font-size: 14px; line-height: 1.5; }
.bt { flex: 1; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 10px; background: rgba(255,255,255,.16); font-size: 14px; cursor: pointer; user-select: none; -webkit-user-select: none; white-space: nowrap; } .bt.on { background: #ffd166; color: #1a1f26; font-weight: 700; } .bt.sm { flex: none; width: 64px; } .bt.ghost { flex: none; background: transparent; border: 1px solid rgba(255,255,255,.35); }
.line .n { width: 64px; flex-shrink: 0; } .n b { color: #ffd166; }
.co { flex: 1; height: 44px; border-radius: 10px; box-sizing: border-box; border: 2px solid rgba(255,255,255,.35); cursor: pointer; } .co.on { border-color: #fff; box-shadow: 0 0 0 3px #ffd166; }
@media (max-width: 350px) { .tab { font-size: 14px; } .bt { font-size: 13px; } }
</style>
